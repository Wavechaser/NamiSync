import assert from "node:assert/strict";
import { dirname } from "node:path";
import { assertSameNode, assertSameNodes } from "./fake_dom_assertions.mjs";
import { fakeRecoveryHandle } from "./fake_recovery_handle.mjs";
import { ElementFake, installTaskShell, walk } from "./task_shell_dom.mjs";
import { taskShellBridgeSource } from "./task_shell_bridge.mjs";
import { assetModules, reviewProbeAssets } from "./asset_modules.mjs";
import { installCauseHolderCheck } from "./cause_holders.mjs";
import { liveSnapshot, taskFixture, taskWith } from "./task_fixture.mjs";
import { assertReviewProjection, observedRail, pageSnapshots, taskProbe, turns } from "./task_probe.mjs";

const probe = globalThis.probe = taskProbe();

const { app, status, settings, titleSelector } = installTaskShell();
const executionPaints = new Set();
let clock = 0;
const paintDue = new Map();
const advanceClock = async (milliseconds) => {
  const target = clock + milliseconds;
  while (true) {
    const next = [...paintDue].filter(([, due]) => due <= target).sort((a, b) => a[1] - b[1])[0];
    if (!next) break;
    next[0]();
    await turns();
  }
  clock = target;
  await turns();
};
globalThis.performance = {now: () => clock};
Object.assign(window, {
  setTimeout(callback, delay) {
    assert.ok(delay === 10000 || (delay >= 0 && delay <= 500));
    const due = clock + delay;
    const paint = () => {
      executionPaints.delete(paint); paintDue.delete(paint);
      clock = Math.max(clock, due); callback();
    };
    if (delay <= 500) executionPaints.add(paint);
    paintDue.set(paint, due);
    return paint;
  },
  clearTimeout(callback) { executionPaints.delete(callback); paintDue.delete(callback); },
});

const TASK_A = `task-${"a".repeat(32)}`;
const TASK_B = `task-${"db".repeat(16)}`;
const TASK_C = `task-${"c".repeat(32)}`;
const TASK_D = `task-${"d".repeat(32)}`;
const TASK_E = `task-${"e".repeat(32)}`;
const TASK_F = `task-${"f".repeat(32)}`;
const SESSION_E = "5".repeat(32);
const SESSION_G = "7".repeat(32);
const TASK_G = `task-${"7".repeat(32)}`;
const pageSnapshot = pageSnapshots();
{
  const other = pageSnapshots();
  const first = pageSnapshots();
  assert.deepEqual([first, first, other].map(make => make(TASK_G, SESSION_G).revision), [1, 2, 1]);
}
const calls = [];
const creates = [];
const closes = [];
const drains = new Map();
const lists = [];
const planSetups = new Set([TASK_G, TASK_B]);
const bystander = { task_id: TASK_B, session_id: "db".repeat(16), session_state: "completed",
  session_released: true, task_kind: "sync-plan", request_id: "db".repeat(16), plan_request_id: "db".repeat(16),
  session_kind: "sync-plan", execution_session_id: null };
const priorPlan = planSummary({ task_id: TASK_B, request_id: bystander.request_id, required_bytes: "12" });
const planOpens = [];
const planWindows = [];
const planViewUpdates = [];
const planSelections = [];
const planAnchors = [];
const planHighlights = [];
const planExecutions = [];
const executionControls = [];
const integrityControls = [];
const bulkControls = [];
const planAgainStarts = [];
const setupReads = [];
const setupDrafts = [];
const executionDetails = [];
const planDetails = [];
const reviewRenders = [];
const reviewViews = [];
const confirmationRequests = [];
const executeInvoker = new HTMLElement("button");
let StartPlanUncertainErrorType = null;
let OutcomeUnavailableErrorType = null;
let deferAnchor = false;

function deferred(collection, onDelayed = null) {
  let resolve;
  let reject;
  const promise = new Promise((acceptResolve, onReject) => {
    resolve = acceptResolve;
    reject = onReject;
  });
  const recovery = onDelayed === null ? null : fakeRecoveryHandle({ state: "submitting", message: null });
  if (recovery !== null) onDelayed(recovery);
  const entry = { promise, resolve, recovery,
    notify(fields) {
      Object.assign(this.recovery, fields);
      onDelayed?.(this.recovery);
    },
    reject,
  };
  collection.push(entry);
  return promise;
}

globalThis.taskHarness = {
  calls,
  createTask(onDelayed) { calls.push(["create"]); return deferred(creates, onDelayed); },
  closeTask(taskId, sessionId, onDelayed) {
    calls.push(["close", taskId, sessionId]);
    const promise = deferred(closes, onDelayed);
    return promise;
  },
  listTasks() { calls.push(["list"]); return deferred(lists); },
  startTaskDrain(taskId, sessionId, acceptUpdate, acceptRefusal, initialState, acceptRelease, acceptRecovered, acceptReleaseDelay) {
    calls.push(["drain", taskId, sessionId, initialState]);
    drains.set(taskId, { acceptUpdate, acceptRefusal, acceptRelease, acceptRecovered, acceptReleaseDelay });
    return () => calls.push(["stop", taskId]);
  },
  openPlanView(...args) {
    calls.push(["open-plan", ...args]);
    if (args[0] === TASK_B) return Promise.resolve(priorPlan);
    return deferred(planOpens);
  },
  getPlanWindow(...args) { calls.push(["plan-window", ...args]); return deferred(planWindows); },
  getPlanAnchor(...args) {
    calls.push(["plan-anchor", ...args]);
    return deferAnchor ? deferred(planAnchors) : Promise.reject(new Error("anchor unavailable"));
  },
  revealPlanMove(...args) {
    calls.push(["reveal-move", ...args.slice(0, -1)]);
    return deferred(planViewUpdates);
  },
  getPlanOperationAnchor(...args) {
    calls.push(["plan-operation-anchor", ...args]);
    return deferAnchor ? deferred(planAnchors) : Promise.reject(new Error("operation anchor unavailable"));
  },
  getExecutionDetail(...args) {
    calls.push(["execution-detail", ...args]);
    return deferred(executionDetails);
  },
  getPlanDetail(...args) {
    calls.push(["plan-detail", ...args]);
    return deferred(planDetails);
  },
  updatePlanView(...args) {
    assert.equal(typeof args.at(-1), "function", "view mutation exposes delay feedback");
    calls.push(["update-plan", ...args.slice(0, -1)]);
    return deferred(planViewUpdates);
  },
  mutatePlanHighlight(...args) {
    assert.equal(typeof args.at(-1), "function", "highlight mutation exposes delay feedback");
    calls.push(["highlight-plan", ...args.slice(0, -1)]);
    return deferred(planHighlights);
  },
  mutatePlanSelection(...args) {
    assert.equal(typeof args.at(-1), "function", "selection mutation exposes delay feedback");
    calls.push(["select-plan", ...args.slice(0, -1)]);
    return deferred(planSelections, args.at(-1));
  },
  mutatePlanHighlightedSelection(...args) {
    calls.push(["select-highlighted", ...args.slice(0, -1)]);
    return deferred(planSelections, args.at(-1));
  },
  mutatePlanScope(...args) {
    calls.push(["select-scope", ...args.slice(0, -1)]);
    return deferred(planSelections, args.at(-1));
  },
  startExecution(...args) {
    assert.equal(typeof args.at(-1), "function", "execution admission exposes delay feedback");
    calls.push(["execute-plan", ...args.slice(0, -1)]);
    const promise = deferred(planExecutions, args.at(-1));
    return promise;
  },
  controlAllTasks(action, onDelayed) {
    calls.push(["control-all", action]);
    return deferred(bulkControls, onDelayed);
  },
  controlExecution(...args) {
    assert.equal(typeof args.at(-1), "function", "execution control exposes delay feedback");
    calls.push(["control-execution", ...args.slice(0, -1)]);
    const promise = deferred(executionControls, args.at(-1));
    return promise;
  },
  controlIntegrity(...args) {
    return deferred(integrityControls, args.at(-1));
  },
  planAgain(...args) {
    assert.equal(typeof args.at(-1), "function", "plan-again exposes delay feedback");
    calls.push(["plan-again", ...args.slice(0, -1)]);
    return deferred(planAgainStarts, args.at(-1));
  },
  readSetup(taskId = null) {
    const plan = planSetups.has(taskId);
    const options = {
      filters: [], deletion_policy: "trash", trash_on_update: false,
      preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
      propagate_source_casing: false, verify_after_execute: false,
    };
    const result = {
      task_id: taskId,
      snapshot: plan ? {
        setup_state: "frozen", task_kind: "sync-plan",
        source: { display: "C:\\source" }, target: { display: "D:\\target" },
        root: null, options, plan_again: { available: true }, can_edit: true,
      } : {
        setup_state: "default", task_kind: null, source: null, target: null, root: null,
        options, plan_again: null, can_edit: false,
      },
      recents: taskId === null ? { sources: [], targets: [], pairs: [] } : null,
    };
    if (taskId === TASK_G && globalThis.taskHarness.deferTaskGSetup) {
      const pending = deferred(setupReads);
      setupReads.at(-1).result = result;
      return pending;
    }
    return Promise.resolve(result);
  },
  deferTaskGSetup: false,
  editSetup(taskId) { calls.push(["edit-setup", taskId]); return deferred(setupDrafts); },
};
globalThis.planReviewHarness = { callbacks: null, reviewRenders, reviewViews, disposeCount: 0 };
globalThis.inventoryReviewHarness = { callbacks: null, reviewRenders: [], disposeCount: 0 };
globalThis.executionConfirmationHarness = { confirmationRequests, roots: null };


const iconsSource = `
  export const createIcon = (document) => document.createElement("svg");
`;
const assetRoot = dirname(process.argv[2]);
const realModules = await assetModules(assetRoot);
globalThis.Element = ElementFake;
const renderSource = `export * from ${JSON.stringify(realModules.url("render.js"))};`;
const taskStatusUrl = realModules.url("task_status.js");
const { progressFacts, railProgressFacts, resultWarnings, selectTaskExecution, taskStatusDigest } = await import(taskStatusUrl);
const { cause, causeCodes, ERROR_MESSAGES, wording } = await realModules.load("causes.js");
const { admissionUnresolved: taskAdmissionUnresolved, controlState, executionExists: taskExecutionExists,
  closeFailed, closeManualReady, closePending, closeRecovery,
  originalExecutionFact, selectionCommitted, sessionState: taskSessionState } = await realModules.load("task_record.js");
// Every render's message holders are null or table causes (cause_holders.mjs).
installCauseHolderCheck(causeCodes());
const PLAN_UNAVAILABLE = wording(cause("plan_unavailable"));
// Sentinel causes: holders carry causes, and a probe recognises these by identity.
const EXECUTION_CHECK_SENTINEL = cause("outcome_delayed");
const EXECUTION_FIXED_SENTINEL = cause("outcome_unconfirmed");
const RELEASE_CHECK_SENTINEL = cause("outcome_pending");
const LOST_REPLY_SENTINEL = cause("outcome_unavailable");
const ORDER_FIXED_SENTINEL = cause("outcome_invalid_result");
const OWNER_SENTINEL = cause("outcome_checking");
const FOREGROUND_SENTINEL = cause("view_pending");
const railModules = await assetModules(assetRoot, {
  "icons.js": iconsSource, "render.js": renderSource,
  "task_status.js": `export * from ${JSON.stringify(taskStatusUrl)};`,
});
const startupScenario = process.argv[5];
if (startupScenario === undefined) {
  assert.equal(taskStatusDigest(taskFixture({})).title, "New task");
  assert.equal(taskStatusDigest(taskFixture({})).progress.indeterminate, false);
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "inventory", sessionState: "active" })).title, "Scanning");
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", sessionState: "active", error: cause("plan_refused") })).progress.indeterminate, false);
  assert.equal(taskStatusDigest(taskFixture({ form: { attempt: { kind: "sync-plan", dispatched: true, running: true } } })).detail, "Planning in progress.");
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", sessionState: "active" })).progress.indeterminate, true);
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", reviewLoading: true,
    review: { summary: { filter_counts: { all: 2 }, required_bytes: "0" } },
  })).progress.indeterminate, true);
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", form: {
    attempt: { kind: "sync-plan", dispatched: true, running: true },
  } })).progress.indeterminate, true);
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", form: {
    attempt: { kind: "sync-plan", dispatched: true, running: true },
  } })).title, "Planning");
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", form: {
    attempt: { kind: "plan-again", dispatched: true, running: true },
  } })).progress.indeterminate, true);
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", form: {
    attempt: { kind: "sync-plan", dispatched: false, running: true },
  } })).progress.indeterminate, true);
  for (const kind of ["sync-plan", "inventory"]) {
    const attempt = { kind, dispatched: false, running: true };
    assert.equal(taskStatusDigest(taskFixture({ form: { attempt } })).title, "Checking folders");
    attempt.dispatched = true;
    assert.equal(taskStatusDigest(taskFixture({ form: { attempt } })).title, kind === "inventory" ? "Scanning" : "Planning");
    attempt.running = false;
    assert.equal(taskStatusDigest(taskFixture({ form: { attempt } })).title, "Outcome unknown");
    assert.equal(taskStatusDigest(taskFixture({ form: { attempt } })).progress.indeterminate, false);
  }
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", reviewLoading: true,
    error: cause("plan_unavailable"),
  })).progress.indeterminate, false);
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", sessionState: "active",
    review: { summary: { filter_counts: { all: 2 }, required_bytes: "0" } },
  })).progress.indeterminate, false);
  assert.equal(taskStatusDigest(taskFixture({ taskKind: "sync-plan", reviewLoading: false,
    review: { summary: { filter_counts: { all: 2 }, required_bytes: "0" } },
  })).progress.indeterminate, false);
  assert.equal(taskStatusDigest(taskFixture({ sessionState: "completed", review: { summary: {
    filter_counts: { all: 2 }, required_bytes: "1024", operation_count: 2,
  } } })).title, "Plan ready");
  assert.equal(taskStatusDigest(taskFixture({ sessionKind: "sync-execution", executionExists: true, sessionState: "active",
    sessionId: "8".repeat(32), snapshot: liveSnapshot("8".repeat(32), "paused") })).title, "Execution paused");
  assert.equal(taskStatusDigest(taskFixture({ sessionKind: "sync-execution", executionExists: true, sessionState: "active",
    sessionId: "8".repeat(32),
    snapshot: { wire_version: 8, external_wait: false, session_id: "8".repeat(32),
      session_state: "active", progress_inconsistent: false, phase: "verify", presentation: {
      value: 50, determinate: true, indeterminate: false,
      items_done: 2, items_total: 4,
      throughput_bytes_per_second: null, eta_seconds: null,
    } } })).progress.value, 50);
  for (const summary of [
    { filter_counts: { all: 180 }, required_bytes: "5368709120", selected_operation_count: 0, preflight_ready: false },
    { filter_counts: { all: 180 }, selected_operation_count: 3, required_bytes: "1024" },
    { filter_counts: { all: 0 }, required_bytes: "0" },
  ]) {
    assert.equal(taskStatusDigest(taskFixture({ sessionState: "completed", review: { summary } })).detail,
      "Review the plan before execution.", "the rail never states cached counts");
  }
  assert.equal(taskStatusDigest(taskFixture({ sessionKind: "sync-execution", executionExists: true, sessionState: "active",
    sessionId: "8".repeat(32),
    snapshot: { session_id: "8".repeat(32), session_state: "active", phase: "verify", presentation: {
      value: 0, determinate: false, indeterminate: true,
      items_done: null, items_total: null,
      throughput_bytes_per_second: null, eta_seconds: null,
    } } })).title, "Verifying");
  assert.equal(taskStatusDigest(taskFixture({ sessionKind: "sync-execution", executionExists: true, sessionState: "refused" })).title, "Execution did not start");
  assert.equal(taskStatusDigest(taskFixture({ form: { source: { text: "source" }, target: { text: "" } } })).targetPath, "-");
  const baselineVerifyResult = {
    headline: "verification-incomplete", filesystem: "completed", integrity: "baselined",
    recording: "ok", audit: "ok", disposition: "ran", canceled: false, error: null,
  };
  function ordinaryVerifyTask(result = baselineVerifyResult, sessionState = "completed") {
    return taskFixture({taskId: "ordinary", label: "Ordinary", taskKind: "inventory", sessionKind: "verify",
      sessionId: "7".repeat(32), sessionState, snapshot: {session_id: "7".repeat(32), session_state: sessionState,
        terminal_result: result, phase: "verify", presentation: {value: 1, determinate: true,
          indeterminate: false, items_done: 1, items_total: 1}}});
  }
  function ordinaryVerifyDigest(result = baselineVerifyResult, sessionState = "completed") {
    return taskStatusDigest(ordinaryVerifyTask(result, sessionState));
  }
  // The classifier supplies this same axis for all-baselined and mixed baselined/verified runs.
  const baselineDigest = ordinaryVerifyDigest();
  assert.equal(baselineDigest.title, "Baseline created");
  assert.equal(baselineDigest.state, "completed");
  assert.equal(ordinaryVerifyDigest({...baselineVerifyResult, headline:"success", integrity:"verified"}).title,
    "Verification completed");
  for (const [sessionState, expected] of [["completed", "Inventory scan completed"],
    ["failed", "Inventory scan failed"], ["refused", "Inventory scan did not start"],
    ["canceled", "Inventory scan canceled"]]) {
    assert.equal(taskStatusDigest(taskFixture({taskKind:"inventory", sessionKind:"inventory", sessionState})).title, expected);
  }
  assert.equal(baselineDigest.detail, "Files without prior checksums received new baselines, not verification. Any existing baselines matched.");
  for (const axis of ["recording", "audit"]) {
    const degradedBaseline = ordinaryVerifyDigest({...baselineVerifyResult, [axis]: "degraded"});
    assert.equal(degradedBaseline.state, "degraded",
      "baseline creation must not conceal recording or audit degradation");
    assert.equal(degradedBaseline.title, "Baseline created", "degradation does not retitle a created baseline");
    assert.equal(degradedBaseline.kind, null, "baseline_created needs both axes ok");
    // What the run did is a fact of its integrity axis, not of its tone or kind (M2-B7 O5, F3).
    assert.deepEqual([...degradedBaseline.advice], [baselineDigest.detail], "the baseline sentence is the run's advice");
    assert.ok(degradedBaseline.detail.startsWith(baselineDigest.detail), "the baseline sentence stays");
    assert.ok(degradedBaseline.detail.length > baselineDigest.detail.length, "and the warnings follow it");
    assert.deepEqual([...degradedBaseline.warnings.short],
      [axis === "recording" ? "Item recording degraded" : "History recording degraded"]);
  }
  for (const integrity of ["missing", "modified", "incomplete"]) {
    assert.equal(ordinaryVerifyDigest({...baselineVerifyResult, integrity}).title, "Verification incomplete");
  }
  assert.equal(ordinaryVerifyDigest({...baselineVerifyResult, headline: "mismatch", integrity: "mismatch"}).title,
    "Verification needs review");
  assert.equal(ordinaryVerifyDigest({...baselineVerifyResult, headline: "canceled", canceled: true}, "canceled").title,
    "Verification canceled");
  assert.equal(ordinaryVerifyDigest({...baselineVerifyResult, headline: "refused", disposition: "unrun"}, "refused").title,
    "Verification did not start");
  assert.equal(ordinaryVerifyDigest({...baselineVerifyResult, headline: "failed", filesystem: "failed"}, "failed").title,
    "Verification needs review");
  const capacityRailResult = {
    headline: "failed", filesystem: "failed", integrity: "baselined",
    recording: "ok", audit: "ok", disposition: "ran", error: null,
  };
  const capacityRailWindow = {
    session_id: "8".repeat(32), result: capacityRailResult,
    failed_operation_count: 1, disk_capacity_failure_count: 1,
    has_successful_copied_files: false,
  };
  assert.equal(taskStatusDigest(taskFixture({
    sessionKind: "sync-execution", sessionId: "8".repeat(32),
    executionExists: true, sessionState: "failed",
    review: { window: { execution: capacityRailWindow } },
  })).title, "Execution failed", "the page owns capacity detail");
  assert.equal(taskStatusDigest(taskFixture({
    sessionKind: "sync-execution", executionExists: true, sessionId: "8".repeat(32), sessionState: "failed",
    snapshot: { wire_version: 8, external_wait: false, session_id: "8".repeat(32), session_state: "failed",
      terminal_result: { ...capacityRailResult, integrity: "mismatch" },
      presentation: { value: 0, determinate: false, indeterminate: false,
        items_done: null, items_total: null, throughput_bytes_per_second: null,
        eta_seconds: null }, phase: null, progress_inconsistent: false },
    review: { window: { execution: { ...capacityRailWindow, session_id: "8".repeat(32) } } },
  })).title, "Execution failed", "the snapshot's independent failure axis remains decisive");
  const {createTaskRail} = await railModules.load("rail.js");
  {
    const rail = createTaskRail(Object.fromEntries(
      ["onCreate", "onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings", "onPauseAll", "onResumeAll", "onStopAll", "onCloseFinished"].map(name => [name, () => {}])));
    const list = walk(rail.element).find(element => element.classList.values.has("nami-task-rail__items"));
    const older = taskFixture({taskId: TASK_A, label: "Task 1"});
    const newer = taskFixture({taskId: TASK_B, label: "Task 2"});
    const newest = taskFixture({taskId: TASK_C, label: "Task 3"});
    rail.render([newer, older], newer.id, null);
    const [newerRow, olderRow] = list.children;
    let detachments = 0;
    const writes = [];
    for (const row of [newerRow, olderRow]) {
      row.remove = () => { detachments += 1; ElementFake.prototype.remove.call(row); };
      const [select, retry] = row.children;
      const [title, status, paths] = select.children;
      for (const field of [title, status, ...paths.children.map(path => path.children[1]), retry]) {
        let text = field.textContent;
        Object.defineProperty(field, "textContent", {
          get() { return text; },
          set(value) { writes.push(value); text = value; },
        });
      }
    }
    rail.render([taskWith(newer), taskWith(older)], newer.id, null);
    assert.deepEqual(writes, [], "a render leaves unchanged cards' text alone");
    rail.render([taskWith(newer, { error: cause("setup_unreadable") }), older], newer.id, null);
    assert.ok(writes.includes(wording(cause("setup_unreadable"))), "a changed card gets its new status");
    rail.render([newest, newer, older], newest.id, null);
    const [newestRow] = list.children;
    assertSameNodes(list.children, [newestRow, newerRow, olderRow], "prepend preserves newest-first row identities");
    assert.equal(detachments, 0, "refresh and prepend leave existing rail rows attached");
    rail.render([older, newer], older.id, null);
    assertSameNodes(list.children, [olderRow, newerRow], "removal and reorder preserve retained row identities");
    assert.equal(newestRow.parentNode, null, "removed task row is detached");
  }
  const headlineRail = createTaskRail(Object.fromEntries(
    ["onCreate", "onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings", "onPauseAll", "onResumeAll", "onStopAll", "onCloseFinished"].map(name => [name, () => {}])));
  const headlineTask = taskFixture({taskId:"headline", label:"Headline", taskKind:"sync-plan", workPane:"plan",
    sessionId:"8".repeat(32), sessionKind:"sync-execution", sessionState:"active",
    executionExists:true, error:null,
    review:{window:{execution:{session_id:"8".repeat(32), result:null}}}});
  for (const [patch, expected] of [
    [{}, "executing"],
    [{snapshot:liveSnapshot("8".repeat(32), "paused")}, "paused"],
    [{sessionState:"completed"}, "error"],
    [{sessionState:"canceled"}, "error"],
    [{review:null, error:cause("review_unavailable")}, "attention"],
    [{taskKind:"inventory", inventoryError:cause("inventory_unavailable")}, "attention"],
    [{workPane:"verify", inventoryError:cause("inventory_unavailable")}, "attention"],
    [{sessionKind:"verify", sessionState:"completed"}, "completed"],
    [{close:{state:"uncertain", recovery:{state:"fixed-unknown"}}}, "unavailable"],
  ]) {
    const value = taskWith(headlineTask, patch);
    headlineRail.render([value], value.id, null);
    const card = walk(headlineRail.element).find(element => element.dataset?.taskLabel === "Headline");
    assert.equal(card.dataset.headlineStatus, expected);
    assert.equal(card.dataset.status, patch.close ? "unavailable" : taskStatusDigest(value).state,
      "headline color never changes progress/lifecycle ownership");
  }
  // A long cause: a preflight refusal naming many codes.
  const longCause = cause("execution_refused", { origin: "preflight", codes: Array(30).fill("root_changed") });
  const longError = wording(longCause);
  const unrunTask = {review:{window:{execution:{session_id:headlineTask.snapshot.sessionId,
    result:{headline:"refused", disposition:"unrun", error:longError}}}}};
  for (const [patch, expected, view = {}] of [
    [{error:longCause}, longError],
    [{inventoryError:longCause}, longError],
    [{releaseRecovery:{message:longCause}}, longError],
    [{releaseRecovery:{message:longCause, canCheck:true}}, "Use Check outcome."],
    [{releaseRecovery:{message:longCause, canCheck:true}, inventoryError:cause("inventory_unavailable")}, "Use Check outcome."],
    [{close:{state:"sending", recovery:{message:longCause, canCheck:true}}}, "Use Close to check outcome."],
    [{close:{state:"retry"}, closeMessage:longCause}, "Use Retry close to check cleanup."],
    [{close:{state:"sending", recovery:{message:longCause, state:"fixed-unknown"}}}, longError],
    [{}, longError, {closeBlockReason:longCause}],
    [unrunTask, "Execution did not start."],
    [{...unrunTask, form:{canPlanAgain:true}}, "Plan again to retry."],
    [{...unrunTask, sessionState:"refused", sessionReleased:true, form:{canPlanAgain:true, setup:{can_edit:true}}}, "Retry is available."],
    // Retry waits for the host to release the session.
    [{...unrunTask, sessionState:"refused", sessionReleased:false, form:{canPlanAgain:true, setup:{can_edit:true}}}, "Plan again to retry."],
    // A listed task replaced this one: only Plan again is left.
    [{...unrunTask, sessionState:"refused", sessionReleased:true, form:{canPlanAgain:true, setup:{can_edit:true}}}, "Plan again to retry.", {replaced:true}],
    [{review:{window:{execution:{session_id:headlineTask.snapshot.sessionId,
      result:{headline:"failed", disposition:"ran", error:longError}}}}}, "Select task to review issues."],
  ]) {
    const value = taskWith(headlineTask, patch);
    headlineRail.render([value], value.id, null, "task", null, new Map([[value.id, view]]));
    const status = walk(headlineRail.element).find(element => element.classList.values.has("nami-task-card__status"));
    assert.equal(status.textContent, expected);
    assert.equal(status.title, {"Execution did not start.": "Execution did not start.",
      "Plan again to retry.": "Execution did not start. Plan again is available.",
      "Retry is available.": "Execution did not start. Retry is available."}[expected] ?? longError);
    assert.equal(wording(closeRecovery(value)?.message ?? value.causes.closeMessage ?? view.closeBlockReason
      ?? value.attempts.drain.releaseRecovery?.message ?? value.causes.error ?? value.causes.inventoryError)
      ?? value.review.review.window.execution.result.error, longError,
      "compact rail text preserves the task's full explanatory state");
  }
  // The rail takes a page name; a stray boolean, the retired Settings flag, is refused.
  for (const page of [false, true, "Settings"]) {
    assert.throws(() => headlineRail.render([], null, null, page), /unknown page/, String(page));
  }
  {
    // The rail points a created baseline at its details, by the digest's kind;
    // once its updates stop, the digest is no longer that kind.
    const baselineTask = taskFixture({taskId: "baseline", label: "Baseline", taskKind: "inventory", sessionKind: "verify",
      sessionId: "7".repeat(32), sessionState: "completed", snapshot: {session_id: "7".repeat(32),
        session_state: "completed", terminal_result: baselineVerifyResult, phase: "verify",
        presentation: {value: 1, determinate: true, indeterminate: false, items_done: 1, items_total: 1}}});
    assert.equal(taskStatusDigest(baselineTask).kind, "baseline_created");
    headlineRail.render([baselineTask], baselineTask.id, null);
    const status = walk(headlineRail.element).find(element => element.classList.values.has("nami-task-card__status"));
    assert.equal(status.textContent, "Review baseline details.");
    const stopped = taskStatusDigest(taskWith(baselineTask, {drainUnavailable: true, recoveryRetry: () => {}}));
    assert.equal(stopped.title, "Updates unavailable");
    assert.equal(stopped.kind, null, "a stopped baseline task is not shown as a created baseline");
  }
  {
    // An ended integrity run states degraded item recording and audit whatever its
    // headline (task_status.js resultWarnings), on the digest and the rail. A run
    // degraded only there reads completed; a verification that was incomplete stays so.
    const RECORDING = "Item recording degraded: some item results may not be saved. This does not affect your files.";
    const AUDIT = "History recording degraded: some or all of this run may be missing from History. This does not affect your files.";
    const railOf = (task) => {
      headlineRail.render([task], task.id, null);
      return walk(headlineRail.element).find(element => element.classList.values.has("nami-task-card__status"));
    };
    const recording = {recording:"degraded", recording_degraded_items:2};
    for (const [state, facts, line, tooltip] of [
      ["completed", {headline:"success", integrity:"verified"}, "Verification completed.", "Verification completed."],
      ["completed", {headline:"degraded", integrity:"verified", audit:"degraded"}, "History recording degraded.", AUDIT],
      ["completed", {headline:"verification-incomplete", integrity:"incomplete", ...recording},
        "Verification incomplete · Item recording degraded.", `Verification incomplete. ${RECORDING}`],
      ["failed", {headline:"failed", filesystem:"failed", audit:"degraded"},
        "Verification needs review · History recording degraded.", `Verification needs review. ${AUDIT}`],
      ["canceled", {headline:"canceled", canceled:true, ...recording},
        "Verification canceled · Item recording degraded.", `Verification canceled. ${RECORDING}`],
      ["completed", {headline:"mismatch", integrity:"mismatch", ...recording, audit:"degraded"},
        "Verification needs review · Item recording degraded · History recording degraded.",
        `Verification needs review. ${RECORDING} ${AUDIT}`],
    ]) {
      const result = {...baselineVerifyResult, ...facts};
      const rail = railOf(ordinaryVerifyTask(result, state));
      assert.equal(rail.textContent, line, facts.headline);
      assert.equal(rail.title, tooltip, facts.headline);
      if (facts.headline !== "success") {
        assert.equal(railOf(ordinaryVerifyTask({...result, error:"read failed"}, state)).textContent,
          `${line} Select task to review issues.`, facts.headline);
      }
    }
    // The sentence carries no count, which only counts per-item degradation; Details' issues line has it.
    for (const items of [0, 1, 5]) {
      assert.deepEqual([...resultWarnings({...baselineVerifyResult, recording: "degraded",
        recording_degraded_items: items}).full], [RECORDING], `${items} degraded items`);
    }
    for (const mode of ["baseline", "rebaseline"]) {
      const modeTask = taskWith(ordinaryVerifyTask({...baselineVerifyResult, headline: "degraded", integrity: "verified",
        audit: "degraded"}), {sessionKind: mode});
      assert.equal(taskStatusDigest(modeTask).title, `${mode === "baseline" ? "Baseline" : "Rebaseline"} completed`);
    }
    // An execution canceled before it started names the restart its page offers, unless a warning leads the line.
    const waited = (facts, form, view = {}) => {
      const task = taskWith(headlineTask, {sessionState:"canceled", sessionReleased:true, form,
        review:{window:{execution:{session_id:headlineTask.snapshot.sessionId, result:{...baselineVerifyResult, headline:"canceled",
          filesystem:"canceled", integrity:"not-run", disposition:"unrun", canceled:true, ...facts}}}}});
      headlineRail.render([task], task.id, null, "task", null, new Map([[task.id, view]]));
      const card = walk(headlineRail.element).find(element => element.dataset?.taskLabel === "Headline");
      const line = card.children[1];
      return [card.children[0].textContent, card.dataset.headlineStatus, line.textContent, line.title];
    };
    const both = {canPlanAgain:true, setup:{can_edit:true}};
    for (const [facts, form, view, tone, line, tooltip] of [
      [{}, both, {}, "canceled", "Retry is available.", "Execution canceled before it started. Retry is available."],
      [{}, both, {replaced:true}, "canceled", "Plan again to retry.", "Execution canceled before it started. Plan again is available."],
      [{}, {canPlanAgain:false}, {}, "canceled", "Execution canceled before it started.", "Execution canceled before it started."],
      [recording, both, {}, "degraded", "Execution canceled · Item recording degraded.",
        `Execution canceled before it started. Retry is available. ${RECORDING}`],
    ]) assert.deepEqual(waited(facts, form, view), ["Execution canceled", tone, line, tooltip]);
    {
      // A canceled plan's warnings are said on its card and its page's facts.
      const planned = taskFixture({taskId:"planned", label:"Planned", taskKind:"sync-plan", sessionKind:"sync-plan",
        sessionId:"5".repeat(32), sessionState:"canceled", snapshot:{session_id:"5".repeat(32), session_state:"canceled", phase:null,
          terminal_result:{...baselineVerifyResult, headline:"canceled", filesystem:"canceled", integrity:"not-run", canceled:true, audit:"degraded"},
          presentation:{value:0, determinate:false, indeterminate:false, items_done:null, items_total:null}}});
      const digest = taskStatusDigest(planned);
      assert.deepEqual([digest.title, digest.state, digest.detail], ["Planning canceled", "degraded", `No plan was created. ${AUDIT}`]);
      assert.equal(railOf(planned).textContent, "Planning canceled · History recording degraded.");
      const failed = taskWith(planned, {sessionState:"failed", snapshot:{...planned.snapshot.snapshot, session_state:"failed",
        terminal_result:{...planned.snapshot.snapshot.terminal_result, headline:"failed", filesystem:"failed", canceled:false}}});
      assert.deepEqual([taskStatusDigest(failed).state, railOf(failed).textContent], ["error", "No plan was created."]);
    }
    assert.deepEqual(resultWarnings(null), {full: [], short: []}, "a missing result has no warnings");
    assert.deepEqual(resultWarnings({...baselineVerifyResult}), {full: [], short: []});
    // M2-B7 O5 (F6): a scan whose History recording degraded says so in the
    // same statement, on the digest and the rail, and does not read completed.
    const scan = taskFixture({taskId:"scan", label:"Scan", taskKind:"inventory", sessionKind:"inventory",
      sessionId:"5".repeat(32), sessionState:"completed", snapshot:{session_id:"5".repeat(32),
        session_state:"completed", phase:"inventory", terminal_result:{...baselineVerifyResult,
          headline:"success", integrity:"not-run", audit:"degraded"},
        presentation:{value:1, determinate:true, indeterminate:false, items_done:1, items_total:1}}});
    const scanDigest = taskStatusDigest(scan);
    assert.equal(scanDigest.title, "Inventory scan completed");
    assert.equal(scanDigest.state, "degraded", "a scan with a warning does not read completed");
    assert.deepEqual([...scanDigest.warnings.full], [AUDIT]);
    assert.equal(railOf(scan).textContent, "History recording degraded.", "the rail states the scan's warning");
  }
  {
    // The rail's active detail (task_status.js railProgressFacts) reads counts,
    // time remaining, rate for a sync execution, one with its Plan review loaded,
    // and an integrity session alike; each part appears only while the snapshot
    // supplies it, and unknown counts keep the generic wording.
    const sessionId = "6".repeat(32);
    const counted = (presentation) => ({session_id: sessionId, session_state: "active", lifecycle_state: "running",
      phase: "verify", session_progress: "continuation", terminal_result: null,
      presentation: {value: 30, determinate: true, indeterminate: false, items_done: 3, items_total: 10,
        throughput_bytes_per_second: null, eta_seconds: null, ...presentation}});
    const kinds = [
      ["sync execution", {sessionKind: "sync-execution", taskKind: "sync-plan", executionExists: true}],
      ["sync execution with its Plan loaded", {sessionKind: "sync-execution", taskKind: "sync-plan", executionExists: true,
        review: {summary: {filter_counts: {all: 2}, required_bytes: "0"}}}],
      ["integrity", {sessionKind: "verify", taskKind: "inventory"}],
    ];
    const railDetail = (patch, presentation, lifecycle = "running") => {
      const value = taskFixture({taskId: "progress", label: "Progress", sessionId, sessionState: "active", error: null,
        ...patch, snapshot: {...counted(presentation), lifecycle_state: lifecycle,
          can_resume: lifecycle === "paused"}});
      headlineRail.render([value], value.id, null);
      const status = walk(headlineRail.element).find(element => element.classList.values.has("nami-task-card__status"));
      assert.equal(status.title, taskStatusDigest(value).detail, "the tooltip repeats the full detail");
      return status.textContent;
    };
    // The rail's compact time remaining: seconds rounded up, seconds kept under
    // three minutes, hours with whole minutes from an hour.
    for (const [etaSeconds, compact] of [[0, "0s"], [12.4, "13s"], [59, "59s"], [60, "1min"], [70, "1min 10s"],
      [179, "2min 59s"], [181, "3min"], [3599, "59min"], [3600, "1h"], [9000, "2h 30m"]]) {
      assert.equal(railProgressFacts({done: 1, total: 2, etaSeconds}), `1 of 2 · ${compact}`,
        `${etaSeconds} seconds reads ${compact} on the rail`);
    }
    for (const [name, patch] of kinds) {
      assert.equal(railDetail(patch, {}), "3 of 10.", `${name}: counts alone, no percent`);
      assert.equal(railDetail(patch, {throughput_bytes_per_second: 1536, eta_seconds: 65}),
        "3 of 10 · 1min 5s · 1.50 KiB/s.", `${name}: compact time remaining ahead of rate`);
      assert.equal(railDetail(patch, {throughput_bytes_per_second: 1536}),
        "3 of 10 · 1.50 KiB/s.", `${name}: an unknown ETA omits only the ETA`);
      assert.equal(railDetail(patch, {eta_seconds: 0}), "3 of 10 · 0s.",
        `${name}: a zero ETA is still known`);
      assert.equal(railDetail(patch, {items_done: null, items_total: null, throughput_bytes_per_second: 1536}),
        name === "integrity" ? "Inventory activity in progress." : "Execution in progress.",
        `${name}: unknown counts keep the generic wording`);
      assert.doesNotMatch(railDetail(patch, {throughput_bytes_per_second: null, eta_seconds: null}, "paused"),
        /B\/s|remaining|items/, `${name}: a paused session words its lifecycle, not progress`);
      // The rail's bar takes the shared lifecycle cue (progressLifecycle): a
      // paused run's bar is paused, a running one keeps the active fill.
      const bar = () => walk(headlineRail.element).find(element => element.classList.values.has("nami-task-card__progress"));
      railDetail(patch, {}, "paused");
      assert.equal(bar().dataset.lifecycle, "paused", `${name}: a paused run's rail bar is paused`);
      railDetail(patch, {});
      assert.equal(bar().dataset.lifecycle, undefined, `${name}: a running run's rail bar keeps the active fill`);
      assert.equal(bar().style.getPropertyValue("--nami-progress-value"), "30%", `${name}: the rail bar shows the value`);
    }
    {
      // The shared painter (render.js paintProgress): a rising value glides over
      // the time since its last change, clamped to 50-400 ms; a first paint, a
      // falling value or a new subject jumps; an unchanged value is not repainted.
      const { paintProgress } = await realModules.load("render.js");
      const track = new ElementFake("div");
      const step = () => track.style.getPropertyValue("--nami-progress-step");
      const paint = (value, key = "run") => paintProgress(track, {value, indeterminate: false, lifecycle: null}, key);
      const start = clock;
      paint(10);
      assert.equal(step(), "0ms", "a first paint jumps");
      clock = start + 100; paint(20);
      assert.equal(step(), "100ms", "a rising value glides over the update gap");
      assert.equal(track.style.getPropertyValue("--nami-progress-value"), "20%");
      clock = start + 110; paint(25);
      assert.equal(step(), "50ms", "a burst glides no faster than the floor");
      clock = start + 5110; paint(30);
      assert.equal(step(), "400ms", "a long gap glides no slower than the ceiling");
      clock = start + 5200; paint(30);
      assert.equal(step(), "400ms", "an unchanged value is not repainted");
      clock = start + 5300; paint(5);
      assert.equal(step(), "0ms", "a falling value jumps");
      clock = start + 5400; paint(50, "other");
      assert.equal(step(), "0ms", "a new subject jumps");
      paintProgress(track, {value: 50, indeterminate: true, lifecycle: "canceled"}, "other");
      assert.equal(track.classList.values.has("nami-progress--indeterminate"), true);
      assert.equal(track.dataset.lifecycle, "canceled");
      paintProgress(track, {value: 50, indeterminate: false, lifecycle: null}, "other");
      assert.equal(track.classList.values.has("nami-progress--indeterminate"), false);
      assert.equal(track.dataset.lifecycle, undefined);
      clock = start;
    }
    // The cards' formatter omits each unknown part, a label leads, and nothing known yields null;
    // the rail's variant drops percent and puts time remaining ahead of rate.
    const progress = {done: 3, total: 10, determinate: true, value: 29.6, throughputBytesPerSecond: 2048, etaSeconds: 3660};
    assert.equal(progressFacts(progress, "Verifying"),
      "Verifying · 3 of 10 items · 30% · 2.00 KiB/s · 1 hour 1 minute remaining");
    assert.equal(progressFacts({...progress, throughputBytesPerSecond: null, etaSeconds: undefined}), "3 of 10 items · 30%");
    assert.equal(progressFacts({...progress, determinate: false, done: null, total: null}), "2.00 KiB/s · 1 hour 1 minute remaining");
    assert.equal(progressFacts({determinate: false, value: 0}), null);
    assert.equal(progressFacts({determinate: false, value: 0}, "Executing"), "Executing");
    assert.equal(railProgressFacts(progress), "3 of 10 · 1h 1m · 2.00 KiB/s");
    assert.equal(railProgressFacts({determinate: true, value: 50}), null);
    // A live run's degraded audit leads its rail line in the short words and the
    // tooltip in full (task_status.js liveWarnings), for a sync execution and an
    // integrity run alike; title and state are unchanged. The reducer drops the
    // field at the terminal state, so a finishing session shows none.
    const AUDIT = "History recording degraded: some or all of this run may be missing from History. This does not affect your files.";
    const liveRail = (patch, degraded, lifecycle = "running") => {
      const value = taskFixture({taskId: "progress", label: "Progress", sessionId, sessionState: "active", error: null,
        ...patch, snapshot: {...counted({eta_seconds: 65}), lifecycle_state: lifecycle,
          can_resume: lifecycle === "paused", live_audit_degraded: degraded}});
      headlineRail.render([value], value.id, null);
      const status = walk(headlineRail.element).find(element => element.classList.values.has("nami-task-card__status"));
      const digest = taskStatusDigest(value);
      return [status.textContent, status.title, digest.title, digest.state, digest.detail];
    };
    for (const [name, patch] of kinds) {
      for (const lifecycle of ["running", "paused"]) {
        const [line, tooltip, title, state, detail] = liveRail(patch, true, lifecycle);
        const quiet = liveRail(patch, false, lifecycle);
        assert.deepEqual([title, state], quiet.slice(2, 4), `${name} ${lifecycle}: no title or state change`);
        assert.equal(line, `History recording degraded. ${quiet[0]}`, `${name} ${lifecycle}: the warning leads the line`);
        assert.equal(tooltip, `${AUDIT} ${detail}`, `${name} ${lifecycle}: the tooltip states it in full`);
      }
      assert.equal(liveRail(patch, true)[0], "History recording degraded. 3 of 10 · 1min 5s.", name);
      const finishing = liveRail({...patch}, false, "completed");
      assert.doesNotMatch(finishing[0] + finishing[1], /History recording degraded/, `${name}: none once finishing`);
    }
  }
  {
    // The rail words an unread Plan and a failed first read by whether the card is current.
    const unreadRail = createTaskRail(Object.fromEntries(
      ["onCreate", "onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings", "onPauseAll", "onResumeAll", "onStopAll", "onCloseFinished"].map(name => [name, () => {}])));
    const unread = taskFixture({taskId: "unread", label: "Unread", taskKind: "sync-plan", sessionKind: "sync-plan",
      sessionId: "8".repeat(32), sessionState: "completed", sessionReleased: false, executionExists: false,
      review: null, reviewLoading: false, error: null, workPane: "plan"});
    const card = (value, selectedTaskId, page) => {
      unreadRail.render([value], selectedTaskId, null, page);
      const select = walk(unreadRail.element).find(element => element.dataset?.taskLabel === "Unread");
      return [select.children[0].textContent, select.children[1].textContent, select.children[1].title];
    };
    assert.deepEqual(card(unread, "unread", "task").slice(0, 2), ["Plan ready", "Loading the plan…"],
      "the current card awaiting its release-time read is never told to select itself");
    assert.deepEqual(card(unread, "unread", "settings").slice(0, 2), ["Plan ready", "Select the task to review the plan."],
      "with Settings open, selecting the task reads its Plan");
    assert.deepEqual(card(unread, "unread", "history").slice(0, 2), ["Plan ready", "Select the task to review the plan."],
      "with History open, selecting the task reads its Plan");
    assert.deepEqual(card(unread, null, "task").slice(0, 2), ["Plan ready", "Select the task to review the plan."]);
    const failed = taskWith(unread, { sessionReleased: true, error: cause("plan_unavailable")});
    const retry = "Plan unavailable. Select the task to retry.";
    assert.deepEqual(card(failed, "unread", "task"), ["Error", PLAN_UNAVAILABLE, PLAN_UNAVAILABLE],
      "the current task's page offers Reload view");
    assert.deepEqual(card(failed, null, "task"), ["Error", retry, retry], "selecting another task's card retries its read");
    assert.deepEqual(card(failed, "unread", "settings"), ["Error", retry, retry]);
    assert.equal(taskStatusDigest(failed).detail, PLAN_UNAVAILABLE);
    assert.equal(taskStatusDigest(failed, true).detail, retry);
    const onIntegrity = taskWith(failed, { executionExists: true, workPane: "verify" });
    const linked = taskWith(onIntegrity, { sessionKind: "sync-execution", sessionReleased: false });
    assert.equal(card(linked, null, "task")[1], retry, "linked verification still reads the Plan on selection");
    for (const selected of ["unread", null]) {
      const openSync = "Plan unavailable. Open this task’s Sync page to retry.";
      assert.deepEqual(card(onIntegrity, selected, "task").slice(1), [openSync, openSync],
        "a Sync task left on Integrity reads its Plan only on switching to Sync");
    }
    // A failed first Inventory read is retried by selecting its task too (U10).
    const inventoryFailed = taskWith(unread, { taskKind: "inventory", sessionKind: "inventory", sessionReleased: true,
      workPane: "verify", inventoryError: cause("inventory_unavailable") });
    assert.equal(card(inventoryFailed, null, "task")[1], "Inventory unavailable. Select the task to retry.",
      "selecting another task's card retries its Inventory read");
    // A card names no control of the task's page, which alone offers Reload view and Refresh inventory.
    assert.equal(card(inventoryFailed, "unread", "task")[1], "Inventory unavailable.", "its page offers Reload view");
    const changed = taskWith(inventoryFailed, { inventoryError: cause("inventory_changed") });
    assert.deepEqual([card(changed, "unread", "task")[1], card(changed, null, "task")[1]],
      ["Inventory changed.", "Inventory changed. Select the task to continue."]);
    const refusedScan = "Inventory unavailable for the refused scan. Check the location and reconnect its drive if needed.";
    for (const selected of ["unread", null]) {
      assert.deepEqual(card(taskWith(inventoryFailed, { sessionState: "refused",
        inventoryError: cause("inventory_refused_scan") }), selected, "task").slice(1), [refusedScan, refusedScan]);
    }
    // A sync task reads Inventory on selection only from its Integrity pane.
    const syncFailed = taskWith(unread, { executionExists: true, sessionReleased: true,
      inventoryError: cause("inventory_unavailable") });
    assert.equal(card(taskWith(syncFailed, { workPane: "verify" }), null, "task")[1],
      "Inventory unavailable. Select the task to retry.");
    assert.equal(card(syncFailed, null, "task")[1], "Inventory unavailable.",
      "a sync task left on its Sync pane reads no Inventory when selected");
  }
}

const setupSource = `
  export function createSetupPanel() {
    const element = new HTMLElement("div");
    const modeSelector = new HTMLElement("div");
    modeSelector.hidden = true;
    globalThis.setupSelector = modeSelector;
    return { element, modeSelector, render() { modeSelector.hidden = false; },
      suspend() { modeSelector.hidden = true; globalThis.setupSuspended = true; } };
  }
`;
const planReviewSource = `
  export function createPlanReviewPanel(callbacks, detailsState) {
    globalThis.planReviewHarness.details = detailsState;
    globalThis.planReviewHarness.callbacks = {...callbacks,
      onWindow(review, offset, overlaps = (window) => window.offset === offset, settled) {
        callbacks.onWindow(review, offset, overlaps, settled);
      },
    };
    const element = new HTMLElement("div", "Plan review test surface");
    globalThis.planReviewHarness.element = element;
    const link = new HTMLElement("button", "Previous run");
    link.focus = () => { globalThis.taskHarness.focused = link; };
    element.append(link);
    globalThis.planReviewHarness.previousRun = link;
    return {
      element,
      focusPreviousRun: () => link.focus(),
      userGesture: () => globalThis.planReviewHarness.traveling === true,
      render(task, view) {
        globalThis.planReviewHarness.reviewRenders.push(task);
        globalThis.planReviewHarness.reviewViews.push(view);
        globalThis.planReviewHarness.onRender?.(task);
      },
      dispose() { globalThis.planReviewHarness.disposeCount += 1; },
      suspend() {},
    };
  }
`;
const inventoryReviewSource = `
    export function createInventoryReviewPanel(callbacks) {
      globalThis.inventoryReviewHarness.callbacks = callbacks;
      const element = new HTMLElement("div");
      globalThis.inventoryReviewHarness.element = element;
      const link = new HTMLElement("button", "Previous run");
      link.focus = () => { globalThis.taskHarness.focused = link; };
      element.append(link);
      globalThis.inventoryReviewHarness.previousRun = link;
      return {
        element,
        focusPreviousRun: () => link.focus(),
        render(task) {
          globalThis.inventoryReviewHarness.reviewRenders.push(task);
        },
        dispose() { globalThis.inventoryReviewHarness.disposeCount += 1; },
        suspend() {},
      };
    }
  `;
const panelModules = await assetModules(assetRoot, {
  "render.js": renderSource, "setup.js": setupSource,
  "plan_review.js": planReviewSource, "inventory_review.js": inventoryReviewSource,
});
const executionConfirmationSource = `
  export function createExecutionConfirmation(roots) {
    globalThis.executionConfirmationHarness.roots = roots;
    return {
      element: new HTMLElement("dialog"),
      show(request) {
        const dialog = { ...request, dismissals: 0 };
        globalThis.executionConfirmationHarness.confirmationRequests.push(dialog);
        return () => { dialog.dismissals += 1; };
      },
    };
  }
`;
const bridgeModules = await assetModules(assetRoot, { "bridge.js": taskShellBridgeSource });
const bridgeUrl = bridgeModules.url("bridge.js");
StartPlanUncertainErrorType = (await import(bridgeUrl)).StartPlanUncertainError;
OutcomeUnavailableErrorType = (await import(bridgeUrl)).OutcomeUnavailableError;
const readinessSource = `
  export const installReadinessReceiver = () => ({
    revision: () => 0,
    whenReceivedAfter: () => Promise.resolve("0".repeat(32)),
  });
`;
const appearanceSource = "export const installAppearanceReceiver = () => ({});";
const themeSource = `
  export const installCombobox = () => ({});
    export const installThemeCombobox = (root) => root;
  export const installThemeSelector = () => ({
    invalidate() {}, refresh() { return Promise.resolve(); }, open() {},
  });
`;
// The title strip's selectors (view_selector_probe owns their keyboard model),
// the task function's and the one History and Data share: each records the
// options app.js renders and its choice callback.
const viewSelectorSource = `
  export function createViewSelector(label, onSelect) {
    const element = new HTMLElement("div", label);
    const selector = { element, onSelect, options: null };
    globalThis.taskHarness[label === "Task function" ? "selector" : "recordPages"] = selector;
    return { element, render(options) { selector.options = options; } };
  }
`;

const appModules = await assetModules(assetRoot, {
  ...await reviewProbeAssets(assetRoot, `
    viewToken: () => nav.view.token, refreshTasks, readPlan, taskFunctionOptions, watchChecksums
  `, `
    planReads: (task) => tableReadOwner(task),
    queuePlanFollow: review => queueReviewFollow(review, PLAN_SURFACE),
    followInSettings(review) {
      const shown = taskPageShown;
      taskPageShown = () => false;
      try { queueReviewFollow(review, PLAN_SURFACE); } finally { taskPageShown = shown; }
    }
  `),
  "bridge.js": `export * from ${JSON.stringify(bridgeUrl)};`,
  "readiness.js": readinessSource, "appearance.js": appearanceSource, "theme.js": themeSource,
  "settings.js": "export const installSetupDefaults = () => ({ open() {} });",
  // History's page, counting its entries; its owner has its own probe.
  "history.js": `export function createHistoryPage(createCommands) {
    createCommands(() => {});
    const page = { element: new HTMLElement("section", "History page"), entries: 0, enter() { page.entries += 1; },
      enterRun(taskId) { page.origin = taskId; }, tasksChanged() {} };
    globalThis.taskHarness.historyPage = page;
    return page;
  }`,
  "history_commands.js": "export const createHistoryCommands = (needs) => { globalThis.taskHarness.history = needs; };",
  // Data's page, counting its entries, as History's; its owner has its own probe.
  "data.js": `export const DATA_CONFIRMATIONS = {};
  export function createDataPage() {
    const page = { element: new HTMLElement("section", "Data page"), entries: 0, enter() { page.entries += 1; } };
    globalThis.taskHarness.dataPage = page;
    return page;
  }`,
  "about.js": "export const installAboutNotices = () => ({ element: document.createElement('dialog') });",
  "execution_confirmation.js": executionConfirmationSource,
  "close_finished.js": 'export const createCloseFinishedConfirmation = () => { throw new Error("unused close dialog"); };',
  "view_selector.js": viewSelectorSource,
  "task_status.js": `export * from ${JSON.stringify(taskStatusUrl)};`,
  "icons.js": iconsSource, "render.js": renderSource,
  // The app's rail, recording the render views app.js derives for each task.
  "rail.js": observedRail(railModules),
  "panels.js": `import { createWorkPanel as createPanel } from ${JSON.stringify(panelModules.url("panels.js"))};
    export function createWorkPanel(...args) {
      globalThis.probe.panels(...args);
      return createPanel(...args);
    }`,
});

// The view app.js last rendered beside a task.
const renderedView = (task) => probe.views.get(task.id);

// Exercise the app's list reader without manufacturing an unrelated page
// switch or a Plan again command for every delivery.
async function requestList() {
  const before = lists.length;
  void globalThis.taskHarness.refreshTasks();
  await until(() => lists.length === before + 1);
  return lists.at(-1);
}

async function showListed(summary, ...others) {
  if (!probe.task(summary.task_id)) probe.select(TASK_B);
  const list = await requestList();
  list.resolve({ tasks: [bystander, ...others, {
    execution_session_id: summary.session_kind === "sync-execution" ? summary.session_id : null, ...summary,
  }] });
  await turns();
  return probe.task(summary.task_id);
}

function byText(text) {
  if (/^Task \d+$/.test(text)) return taskButton(text);
  return walk(app).find((element) => element.textContent === text);
}

function createButton() {
  return walk(app).find((element) => element.classList.values.has("nami-task-rail__create"));
}

function taskButton(label) {
  return walk(app).find(
    (element) => element.tagName === "BUTTON" && element.dataset?.taskLabel === label,
  );
}

function taskButtons() {
  return walk(app).filter(
    (element) => element.tagName === "BUTTON" &&
      element.classList.values.has("nami-task-card") &&
      element.parentNode.classList.values.has("nami-task-rail__row"),
  );
}

function settingsButton() {
  return walk(app).find(
    (element) => element.classList.values.has("nami-task-rail__settings"),
  );
}

function historyButton() {
  return walk(app).find((element) => element.classList.values.has("nami-task-rail__history"));
}

async function until(predicate, message = "task-shell probe condition timed out") {
  for (let index = 0; index < 100; index += 1) {
    if (predicate()) return;
    if (executionPaints.size > 0) {
      const [paint] = [...paintDue].sort((first, second) => first[1] - second[1])[0];
      paint();
    }
    await new Promise((resolve) => setImmediate(resolve));
  }
  throw new Error(message);
}

function planSummary(overrides = {}) {
  return {
    disposition: "opened",
    task_id: TASK_G,
    request_id: "a".repeat(32),
    view_revision: 0,
    selection_revision: 0,
    selection_state: "reviewing",
    highlight_revision: 0,
    highlight_anchor_node_id: null,
    highlight_focus_node_id: null,
    highlight_focus_visible_index: null,
    highlighted_count: 0,
    source_path: "C:\\source",
    target_path: "D:\\target",
    selected_operation_count: 1,
    selectable_operation_count: 1,
    scope_selected_operation_count: 1,
    scope_selectable_operation_count: 1,
    operation_count: 1,
    filter_counts: { all: 1, copy: 1, mkdir: 0, move: 0, rename: 0,
      update: 0, move_update: 0, trash: 0, delete: 0, noop: 0,
      blocked: 0, unsupported: 0, error: 0, notice: 0 },
    preflight_ready: false,
    preflight_refusal_count: 1,
    warning_count: 1,
    requires_destructive_confirmation: false,
    destructive_operation_count: 0,
    destructive_operation_counts: { update: 0, move_update: 0, trash: 0, delete: 0 },
    irreversible_operation_count: 0,
    irreversible_update_count: 0,
    required_bytes: "0",
    visible_row_count: 1,
    matched_item_count: 1,
    search_query: "",
    filters: [],
    sort_column: "path",
    sort_direction: "ascending",
    collapsed_count: 0,
    execution: {
      execution_revision: 0,
      session_id: null,
      result: null,
      failed_operation_count: null,
      disk_capacity_failure_count: null,
      has_successful_copied_files: null,
      gap: null,
      trash_location: null,
      refusal: null,
    },
    ...overrides,
  };
}

function planWindow(summary, offset = 0) {
  return {
    disposition: "current",
    view_revision: summary.view_revision,
    highlight_revision: summary.highlight_revision,
    offset,
    total: 1,
    execution: summary.execution,
    rows: [{
      node_id: `node-${"b".repeat(32)}`,
      display: "Source changed after planning",
      depth: 0,
      is_container: false,
      visible_index: 0,
      parent_visible_index: null,
      first_child_visible_index: null,
      position_in_set: 1,
      set_size: 1,
      expanded: null,
      row_kind: "notice",
      operation_id: null,
      operation_kind: null,
      presentation_kind: null,
      prior_name: null,
      reason: null,
      blocked_reason: null,
      selection: "disabled",
      highlighted: false,
      selectable_operation_count: 0,
      selected_operation_count: 0,
      operation_count: 0,
      size: null,
      mtime_ns: null,
      dependency_count: 0,
      risk: "none",
      move_peer_id: null,
      move_group: null,
      notice: "The source changed. Create a fresh plan.",
      selection_exclusion_reason: null,
      execution: null,
    }],
  };
}

const imported = appModules.load("app.js").then(({ reviewProbe }) => Object.assign(globalThis.taskHarness, reviewProbe));
await until(() => lists.length === 1);
if (startupScenario !== undefined) {
  const emptyButton = () => walk(app).find((element) =>
    element.classList.values.has("nami-task-rail__empty-slot"));
  await imported;
  assert.equal(creates.length, 0, "startup must wait for its initial task list");
  let outcomeChecks = 0;
  if (startupScenario === "manual-pending" || startupScenario === "manual-close") {
    createButton().click();
    await until(() => creates.length === 1);
    if (startupScenario === "manual-pending") {
      creates[0].recovery.check = async () => { outcomeChecks += 1; };
      creates[0].notify({ state: "unavailable", canCheck: true, message: cause("outcome_unavailable") });
    }
    if (startupScenario === "manual-close") {
      creates[0].resolve({ task_id: TASK_A });
      await until(() => taskButtons().length === 1);
      await turns();
      walk(app).find((element) => element.ariaLabel === "Close Task 1").click();
      await until(() => closes.length === 1);
      closes[0].resolve({ task_id: TASK_A, session_id: null, disposition: "closed" });
      await until(() => taskButtons().length === 0);
    }
  }
  lists[0].resolve({ tasks: [] });
  await turns();
  assert.equal(emptyButton().tagName, "BUTTON");
  assert.equal(emptyButton().type, "button");
  assert.ok(emptyButton().classList.values.has("nami-button"));
  assert.equal(emptyButton().children[1].textContent, "New Task");
  if (startupScenario === "manual-close") {
    await until(() => lists.length === 2);
    lists[1].resolve({ tasks: [] });
    await turns();
    assert.equal(creates.length, 1, "an early manual close must not be replenished");
  } else {
    await until(() => creates.length === 1);
    if (startupScenario !== "manual-pending") {
      assert.equal(emptyButton().disabled, true, "both Create controls share pending state");
      assert.equal(createButton().disabled, true);
      emptyButton().click();
      assert.equal(creates.length, 1, "pending creation cannot submit a second command");
    }
    if (startupScenario === "failed") {
      creates[0].reject(new Error("capacity refusal"));
      await turns();
      assert.match(status.textContent, /could not be created/);
      assert.equal(emptyButton().disabled, false);
    } else if (startupScenario === "fixed-unknown") {
      // A cause distinct from the page's fallback guidance, so the shown status is the recovery's own.
      creates[0].notify({ state: "fixed-unknown", canCheck: false, message: cause("outcome_invalid_result") });
      creates[0].reject(new (await import(bridgeUrl)).TaskCreateUncertainError(null, false));
      await turns();
      assert.equal(emptyButton().disabled, true);
      assert.equal(createButton().disabled, true);
      assert.equal(status.textContent, wording(cause("outcome_invalid_result")));
    } else {
      if (startupScenario === "recovery" || startupScenario === "manual-pending") {
        if (startupScenario === "recovery") {
          creates[0].recovery.check = async () => { outcomeChecks += 1; };
          creates[0].notify({ state: "unavailable", canCheck: true, message: cause("outcome_unavailable") });
        }
        await turns();
        assert.equal(outcomeChecks, 0, "startup does not Check a pending manual creation");
        assert.equal(emptyButton().ariaLabel, "Check new task outcome");
        emptyButton().click();
        await turns();
        assert.equal(outcomeChecks, 1);
        assert.equal(creates.length, 1, "Check observes the original command");
        creates[0].notify({ state: "unavailable", checking: true, message: cause("outcome_checking") });
        assert.equal(status.hidden, false);
        assert.equal(status.textContent, wording(cause("outcome_checking")));
        creates[0].notify({ state: "settled", checking: false, canCheck: false, message: null });
      }
      creates[0].resolve({ task_id: TASK_A });
      await until(() => taskButtons().length === 1);
      await turns();
      assert.equal(taskButton("Task 1").ariaCurrent, "page");
      assert.equal(status.hidden, true, "opening the confirmed task clears the outcome check");
      walk(app).find((element) => element.ariaLabel === "Close Task 1").click();
      await until(() => closes.length === 1);
      closes[0].resolve({ task_id: TASK_A, session_id: null, disposition: "closed" });
      await until(() => taskButtons().length === 0);
    }
  }
  void globalThis.taskHarness.refreshTasks();
  const lastList = lists.at(-1);
  lastList.resolve({ tasks: [] });
  await turns();
  assert.equal(creates.length, 1, "later empty reads never auto-create");
  assert.ok(emptyButton());
  if (startupScenario === "empty") {
    emptyButton().click();
    await until(() => creates.length === 2);
    creates[1].resolve({ task_id: TASK_B });
    await until(() => taskButtons().length === 1);
    assert.ok(taskButton("Task 2"), "empty button uses ordinary Create");
  }
  process.stdout.write("ok");
  process.exit(0);
}
const blankTask = (task_id) => ({ task_id, session_id: null, session_state: null, session_released: false,
  task_kind: null, request_id: null, plan_request_id: null, session_kind: null, execution_session_id: null });
const scanning = { task_id: TASK_E, session_id: SESSION_E, session_state: "active", session_released: false,
  task_kind: "inventory", request_id: "e".repeat(32), plan_request_id: null, session_kind: "inventory", execution_session_id: null };
lists[0].resolve({ tasks: [blankTask(TASK_A), bystander, scanning] });
await imported;
await turns();

assert.equal(creates.length, 0, "existing startup tasks prevent automatic creation");
assert.equal(taskButton("Task 3")?.ariaCurrent, "page");
assert.deepEqual(
  taskButtons().map((button) => button.dataset.taskLabel),
  ["Task 3", "Task 2", "Task 1"],
  "task rail must be newest-first",
);
const stableTaskBButton = taskButton("Task 2");
taskButton("Task 2").click();
assert.equal(taskButton("Task 2")?.ariaCurrent, "page");
await until(() => planWindows.length === 1);
planWindows.shift().resolve(planWindow(priorPlan));
await until(() => probe.task(TASK_B).review.review?.summary === priorPlan);
taskButton("Task 1").click();
assert.equal(taskButton("Task 1")?.ariaCurrent, "page");
assert.equal(titleSelector.hidden, false, "Setup shows the title strip's selector");
assert.equal(globalThis.setupSelector.hidden, false);

// M2-B6: History sits right above Settings at the rail bottom. Task pages,
// Settings and History move among each other, the selected task is kept, and
// History is read afresh on each entry.
{
  const history = historyButton();
  const page = globalThis.taskHarness.historyPage;
  assert.deepEqual(history.parentNode.children.slice(-2), [history, settingsButton()],
    "History sits right above Settings");
  assert.equal(history.children[1].textContent, "History and Data", "one entrance names both pages");
  assert.equal(history.ariaCurrent, "false");
  const selected = probe.selected;
  history.click();
  assert.equal(probe.page, "history");
  assert.deepEqual([history.ariaCurrent, settingsButton().ariaCurrent], ["page", "false"]);
  assert.ok(taskButtons().every((button) => button.ariaCurrent === "false"), "no task is current while History shows");
  assert.ok(walk(app).includes(page.element), "the work area shows History's page");
  // Once entered, the title strip's selector switches between the two pages.
  const { selector, recordPages, dataPage } = globalThis.taskHarness;
  const shownSelector = () => [titleSelector.hidden, selector.element.hidden, recordPages.element.hidden,
    recordPages.options.map(({ id, label, available, current }) => [id, label, available, current])];
  const choices = (page) => ["history", "locations", "database"].map((id) =>
    [id, id[0].toUpperCase() + id.slice(1), true, id === page]);
  assert.deepEqual(shownSelector(), [false, true, false, choices("history")]);
  for (const id of ["locations", "database"]) {
    recordPages.onSelect(id);
    assert.equal(probe.page, id);
    assert.deepEqual([history.ariaCurrent, settingsButton().ariaCurrent], ["page", "false"]);
    assert.ok(walk(app).includes(dataPage.element));
    assert.deepEqual(shownSelector()[3], choices(id));
    assert.equal(probe.selected, selected);
    recordPages.onSelect(id);
  }
  assert.equal(dataPage.entries, 2, "choosing the page shown does nothing");
  recordPages.onSelect("history");
  assert.equal(probe.page, "history");
  recordPages.onSelect("locations");
  assert.equal(dataPage.entries, 3, "each entry reads Locations again");
  history.click();
  assert.equal(probe.page, "history", "the entrance leads to History");
  page.entries = 1;
  assert.equal(page.entries, 1, "entering History reads it afresh");
  assert.equal(probe.selected, selected, "History keeps the selected task");
  const token = globalThis.taskHarness.viewToken();
  history.click();
  assert.equal(page.entries, 1, "History's entrance does nothing while History shows");
  assert.equal(globalThis.taskHarness.viewToken(), token);
  settingsButton().click();
  assert.equal(probe.page, "settings", "History moves to Settings");
  assert.deepEqual([history.ariaCurrent, settingsButton().ariaCurrent], ["false", "page"]);
  assert.equal(walk(app).includes(page.element), false, "Settings replaces History's page");
  history.click();
  assert.equal(probe.page, "history", "Settings moves to History");
  assert.deepEqual([history.ariaCurrent, settingsButton().ariaCurrent], ["page", "false"]);
  assert.equal(page.entries, 2, "each entry reads History again");
  taskButton("Task 1").click();
  assert.equal(probe.page, "task", "a task card leaves History for its task");
  assert.equal(taskButton("Task 1").ariaCurrent, "page");
  assert.deepEqual([history.ariaCurrent, settingsButton().ariaCurrent], ["false", "false"]);
  assert.equal(walk(app).includes(page.element), false);
}

createButton().click();
await until(() => creates.length === 1);
taskButton("Task 2").click();
creates[0].resolve({ task_id: TASK_C });
await turns();
assert.equal(taskButton("Task 2")?.ariaCurrent, "page", "late create must not steal navigation");
assert.ok(byText("Task 4"));

createButton().click();
await until(() => creates.length === 2);
await requestList();
await until(() => lists.length === 2);
creates[1].resolve({ task_id: TASK_D });
await turns();
const admittedLabel = probe.task(TASK_D).label;
assert.ok(byText(admittedLabel), "an admitted create remains visible in its document");
lists[1].resolve({ tasks: [blankTask(TASK_A), bystander, blankTask(TASK_C), scanning] });
await until(() => lists.length === 3);
await turns();
assert.ok(byText(admittedLabel), "a list overtaken by create is stale");
const retainedThroughD = { tasks: [blankTask(TASK_A), bystander, blankTask(TASK_C), blankTask(TASK_D), scanning] };
lists[2].resolve(retainedThroughD);
await turns();
assert.ok(byText(admittedLabel), "current list retains the admitted task");
assert.ok(taskButton("Task 2") === stableTaskBButton, "refresh preserves existing cards");

await requestList();
await until(() => lists.length === 4);
createButton().click();
await until(() => creates.length === 3);
creates[2].resolve({ task_id: TASK_F });
await turns();
const blankCard = () => taskButton(probe.task(TASK_F).label);
assert.ok(blankCard());
lists[3].resolve(retainedThroughD);
await until(() => lists.length === 5);
const retainedThroughF = [...retainedThroughD.tasks, blankTask(TASK_F)];
lists[4].resolve({ tasks: retainedThroughF });
await turns();
assert.ok(blankCard(), "a delayed list cannot erase a completed create");

taskButton("Task 1").click();
await requestList();
await until(() => lists.length === 6);
const firstClose = walk(app).find((element) => element.ariaLabel === "Close Task 1");
assert.equal(firstClose.title, "Close Task 1", "the icon-only Close button shows its name as a tooltip");
const workArea = walk(app).find((element) => element.ariaLabel?.startsWith("Work area"));
assert.equal(workArea.role, "region", "the work area is a named landmark");
firstClose.click();
await until(() => closes.length === 1);
assert.ok(byText("Task 1"), "card remains until close success");
closes[0].resolve({ task_id: TASK_A, session_id: null, disposition: "closed" });
await turns();
assert.ok(byText("Task 1") === undefined, "closed task is absent");
assert.equal(taskButtons()[0]?.ariaCurrent, "page", "close selects the newest task");
lists[5].resolve({ tasks: retainedThroughF });
await until(() => lists.length === 7);
assert.equal(taskButton("Task 1"), undefined, "the stale list cannot restore a closed task even while rereading");
lists[6].resolve({ tasks: retainedThroughF.filter((task) => task.task_id !== TASK_A) });
await turns();
assert.ok(byText("Task 1") === undefined, "a delayed list cannot restore a closed task");

const busyClose = walk(app).find((element) => element.ariaLabel === "Close Task 3");
busyClose.click();
await until(() => closes.length === 2);
closes[1].resolve({ task_id: TASK_E, session_id: SESSION_E, disposition: "pending" });
await turns();
assert.ok(byText("Canceling and closing…"));
drains.get(TASK_E).acceptUpdate(pageSnapshot(TASK_E, SESSION_E, { session_state: "canceled" }));
assert.equal(closes.length, 2, "the terminal update alone cannot continue Close");
drains.get(TASK_E).acceptRelease(TASK_E, SESSION_E);
await until(() => closes.length === 3);
assert.deepEqual(calls.at(-1), ["close", TASK_E, SESSION_E]);
closes[2].resolve({ task_id: TASK_E, session_id: SESSION_E, disposition: "closed" });
await turns();
assert.ok(byText("Task 3") === undefined, "closed active task is absent");

await requestList();
await until(() => lists.length === 8);
lists[7].resolve({ tasks: [
  bystander, blankTask(TASK_C), blankTask(TASK_D), blankTask(TASK_F),
  {
    task_id: TASK_G, session_id: SESSION_G, session_state: "completed",
    session_released: false, task_kind: "sync-plan", request_id: "a".repeat(32),
    plan_request_id: "a".repeat(32), session_kind: "sync-plan", execution_session_id: null,
  },
] });
await turns();
// A completed plan session has a plan; its unread review states no outcome or counts.
const planCard = () => taskButton(probe.task(TASK_G).label);
assert.equal(planCard().dataset.status, "plan");
assert.ok(byText("Plan ready"), "an unread completed plan reads Plan ready");
assert.ok(byText("Select the task to review the plan."));
assert.ok(byText("Completed") === undefined && byText("Completed.") === undefined,
  "a missing review never becomes a Completed outcome");
assert.deepEqual(
  calls.find((call) => call[0] === "drain" && call[1] === TASK_G),
  ["drain", TASK_G, SESSION_G, { terminal: true, sessionReleased: false }],
  "a retained unreleased terminal task attaches for presentation",
);

globalThis.taskHarness.deferTaskGSetup = true;
planCard().click();
const beforeReleaseSurface = byText("Plan review test surface");
assert.ok(beforeReleaseSurface, "an admitted terminal Plan keeps its shell before release");
assert.equal(reviewRenders.at(-1).review.reviewLoading, false, "the read waits for release");
assert.equal(planCard().children[1].textContent, "Loading the plan…",
  "the current unread card awaiting release is never told to select itself");
drains.get(TASK_G).acceptRelease(TASK_G, SESSION_G);
await until(() => planOpens.length === 1);
assert.deepEqual(calls.at(-1), ["open-plan", TASK_G]);
const firstLoadingSurface = byText("Plan review test surface");
assertSameNode(firstLoadingSurface, beforeReleaseSurface, "release retains the same Plan shell");
assert.ok(firstLoadingSurface, "selected task shows the retained review while loading");
assert.ok(byText("Loading the plan…"), "the selected card is never told to select itself");
// Another read of the task's table in flight does not hide a failed first read.
const releaseOtherRead = globalThis.taskHarness.planReads(reviewRenders.at(-1)).beginForeground();
planOpens[0].reject(new Error("simulated initial plan open failure"));
await until(() => reviewRenders.at(-1).review.reviewLoading === false);
assert.equal(wording(reviewRenders.at(-1).causes.error), "Plan unavailable. Select Reload view to retry.");
assert.ok(byText("Plan unavailable. Select Reload view to retry.") !== undefined);
releaseOtherRead();
assert.ok(byText("Loading task setup…") === undefined);
assertSameNode(byText("Plan review test surface"), firstLoadingSurface,
  "failed initial open retains the admitted Plan shell");

// Reload view retries the selected task's first read.
globalThis.planReviewHarness.callbacks.onReloadPlan(reviewRenders.at(-1));
await until(() => planOpens.length === 2);
assert.deepEqual(calls.at(-1), ["open-plan", TASK_G]);
assert.equal(reviewRenders.at(-1).review.reviewLoading, true);
assert.equal(reviewRenders.at(-1).causes.error, null, "a retry replaces the stale failure while it reads");
planOpens[1].resolve(planSummary());
await until(() => planWindows.length === 1);
planWindows[0].reject(new Error("simulated initial plan window failure"));
await until(() => byText("Plan unavailable. Select Reload view to retry.") !== undefined);
assert.equal(wording(reviewRenders.at(-1).causes.error), "Plan unavailable. Select Reload view to retry.");
assert.ok(byText("Loading task setup…") === undefined);
assertSameNode(byText("Plan review test surface"), firstLoadingSurface,
  "an admitted Plan retains its shell after an initial review read fails");
assert.equal(wording(reviewRenders.at(-1).causes.error), "Plan unavailable. Select Reload view to retry.");

planCard().click();
planCard().click();
assert.equal(planOpens.length, 4, "each selection reopens the Plan");
planOpens[2].resolve(planSummary());
await turns();
assert.equal(planWindows.length, 1, "an obsolete response cannot read the new selection's window");
assert.ok(byText("Plan review test surface"), "Plan retry exposes its loading surface");
assertSameNode(byText("Plan review test surface"), firstLoadingSurface,
  "retry reuses the same review element after refusal");
assert.equal(reviewRenders.at(-1).review.reviewLoading, true);
const refusedReview = planSummary();
planOpens[3].resolve(refusedReview);
await until(() => planWindows.length === 2);
planWindows[1].resolve(planWindow(refusedReview));
await until(() => reviewRenders.at(-1)?.review.review?.summary === refusedReview);
assertSameNode(byText("Plan review test surface"), firstLoadingSurface,
  "loaded review remains attached after the delayed window arrives");
function readsFor(review) {
  return [...reviewRenders].reverse().find((task) => task.id === review.summary.task_id).review.planReads;
}
let firstReview = reviewRenders.at(-1).review.review;
assertReviewProjection(firstReview);
assert.match(wording(firstReview.message), /Plan failed review/, "actionable warnings remain");
assert.equal(reviewRenders.at(-1).causes.error, null, "a successful selection retry clears the rail error");
assert.equal(reviewViews.at(-1).canPlanAgain, false, "Plan again waits for task setup readiness");
globalThis.planReviewHarness.callbacks.onPlanAgain(firstReview);
assert.equal(planAgainStarts.length, 0, "pre-readiness Plan again cannot dispatch");
assert.match(wording(firstReview.message), /current action/);
assert.equal(setupReads.length, 4, "the release and each selection read Setup; Reload view reads only the Plan");
globalThis.taskHarness.deferTaskGSetup = false;
setupReads[0].resolve(setupReads[0].result);
await turns();
assert.equal(reviewViews.at(-1).canPlanAgain, false, "an older Setup read stays stale");
setupReads[3].resolve(setupReads[3].result);
await until(() => reviewViews.at(-1).canPlanAgain === true);
async function reopenUnchangedPlan() {
  const opens = planOpens.length;
  const windows = planWindows.length;
  planCard().click();
  assert.equal(planOpens.length, opens + 1, "reselection checks the latest summary");
  const latest = {...firstReview.summary};
  planOpens.at(-1).resolve(latest);
  await turns();
  assert.equal(planWindows.length, windows, "matching revisions reuse the confirmed window");
  assertSameNode(firstReview.summary, latest);
}
{
  const task = probe.task(TASK_G);
  globalThis.taskHarness.deferTaskGSetup = true;
  for (const withAttempt of [false, true]) {
    await reopenUnchangedPlan();
    setupReads.at(-1).reject(new Error("Setup unavailable"));
    await turns();
    assert.equal(task.causes.error?.code, "setup_unreadable");
    assert.equal(planCard().children[1].textContent, wording(cause("setup_unreadable")));
    setupReads[withAttempt ? 2 : 1].resolve(setupReads[0].result);
    await turns();
    assert.equal(task.causes.error?.code, "setup_unreadable", "an older success cannot clear a newer failure");
    const count = setupReads.length;
    await reopenUnchangedPlan();
    assert.equal(setupReads.length, count + 1, "selecting the current card retries Setup");
    const form = task.attempts.start.form;
    if (withAttempt) form.attempt = { kind: "plan-again", running: true };
    setupReads.at(-1).resolve(setupReads.at(-1).result);
    await turns();
    assert.equal(task.causes.error, null, "a successful retry clears the Setup error");
    assert.notEqual(planCard().children[1].textContent, wording(cause("setup_unreadable")));
    if (withAttempt) {
      assertSameNode(task.attempts.start.form, form);
      form.attempt = null;
    }
  }
  await reopenUnchangedPlan();
  const other = task.causes.error = cause("close_refused");
  setupReads.at(-1).resolve(setupReads.at(-1).result);
  await turns();
  assert.equal(task.causes.error, other, "a Setup read leaves other errors alone");
  await reopenUnchangedPlan();
  setupReads.at(-1).reject(new Error("Setup unavailable"));
  await turns();
  assert.equal(task.causes.error, other, "a failed Setup read hides no other error");
  task.causes.error = null;
  globalThis.taskHarness.deferTaskGSetup = false;
}
// Edit setup and Back (M2-B9a): the review with its selection, commitment, view
// and place, the session with its controls, and the drain are as they were. The
// desktop hears only the draft's own read, then what any return reads.
async function draftAndBack(task, review, label, rereads = 0) {
  const { options } = task.attempts.start.form;
  const facts = () => {
    const { attempts: { start: { form: _form, setupRead: _read, ...starts }, ...attempts }, snapshot, causes, commands } = task;
    const { action: _a, windowRequest: _w, highlightRun: _h, planDetail: _p, executionDetail: _e, summary, ...rest }
      = task.review.review;
    return { starts, attempts: { ...attempts }, snapshot: { ...snapshot }, causes: { ...causes }, commands: { ...commands },
      // A cleared read or timer is null; one never used is absent.
      review: rereads === 0 ? task.review.review : null, rest: JSON.parse(JSON.stringify(Object.fromEntries(Object.entries(rest).filter(([, value]) => value != null)))),
      summary: structuredClone(summary), pane: task.review.workPane,
      committed: selectionCommitted(task), control: controlState(task), execution: taskExecutionExists(task) };
  };
  await until(() => renderedView(task).canEditSetup === true, `${label}: offered`);
  const before = facts();
  const heard = calls.length;
  const drain = drains.get(task.id);
  globalThis.planReviewHarness.callbacks.onEditSetup(task, null);
  assert.equal(probe.page, "draft", label);
  assert.equal(taskButton(task.label).ariaCurrent, "page", `${label}: the draft's task stays current in the rail`);
  assert.equal(globalThis.taskHarness.selector.element.hidden, true, `${label}: a draft has no Sync or Integrity choice`);
  assert.ok(byText("Plan review test surface") === undefined, `${label}: the review is out of view`);
  setupDrafts.at(-1).resolve({ task_id: task.id, task_kind: "sync-plan", root: null,
    ...Object.fromEntries(["source", "target"].map((purpose) => [purpose, { purpose, state: "resolved",
      choice_id: `slot-${"1".repeat(32)}`, continuation_id: null, display: `X:\\${purpose}`, location_id: "1",
      candidates: [], detail: null }])), options });
  await turns();
  probe.pages.setup.onOption("verify_after_execute", true);
  probe.pages.setup.onEdit("source", "C:\\edited");
  assert.deepEqual(calls.slice(heard), [["edit-setup", task.id]], `${label}: nothing else is sent`);
  assert.deepEqual(facts(), before, `${label}: with the draft open`);
  const opens = planOpens.length;
  const windows = planWindows.length;
  probe.pages.setup.onCloseDraft();
  assert.equal(probe.page, "task");
  assert.equal(planOpens.length, opens + 1, `${label}: Back checks the latest summary, as reselection does`);
  planOpens.at(-1).resolve(review.summary);
  await turns();
  // An execution's window is read again on every return; a plan's is reused.
  assert.equal(planWindows.length, windows + rereads, `${label}: the windows a return reads`);
  if (rereads > 0) planWindows.at(-1).resolve(review.window);
  await turns();
  assert.deepEqual(calls.slice(heard + 1).filter(([name]) => !["open-plan", "plan-window", "plan-detail", "execution-detail"].includes(name)), [],
    `${label}: Back changes nothing on the desktop`);
  assert.deepEqual(facts(), before, `${label}: after Back`);
  assert.equal(drains.get(task.id), drain, `${label}: the task keeps its drain`);
  assert.ok(byText("Plan review test surface"));
}
await reopenUnchangedPlan();
assert.equal(firstReview.summary.preflight_ready, false);
await draftAndBack(probe.task(TASK_G), firstReview, "a Plan in review");
assert.equal(firstReview.window.rows[0].row_kind, "notice");

const originalWindow = firstReview.window;
const priorRenderCount = reviewRenders.length;
globalThis.planReviewHarness.callbacks.onWindow(firstReview, 256);
globalThis.planReviewHarness.callbacks.onWindow(firstReview, 512);
assert.equal(planWindows.length, 3, "scroll reads have at most one transport in flight");
assert.equal(readsFor(firstReview).foregroundReaders, 1, "the whole scroll pump owns one foreground reader");
assert.equal(firstReview.pending, null, "window reads do not disable review actions");
assert.equal(reviewRenders.length, priorRenderCount, "fetch start does not remount the review");
planWindows[2].resolve(planWindow(refusedReview, 256));
await until(() => planWindows.length === 4);
assert.equal(firstReview.window, originalWindow, "superseded offset cannot publish");
assert.deepEqual(calls.at(-1), ["plan-window", TASK_G, 0, 512, 256]);
const latestWindow = planWindow(refusedReview, 512);
planWindows[3].resolve(latestWindow);
await until(() => firstReview.viewportRead == null);
assert.equal(firstReview.window, latestWindow);
assert.equal(readsFor(firstReview).foregroundReaders, 0);
assert.equal(reviewRenders.length, priorRenderCount + 1, "one current receipt renders once");
globalThis.planReviewHarness.callbacks.onWindow(firstReview, 768);
globalThis.planReviewHarness.callbacks.onWindow(firstReview, null);
planWindows[4].resolve(planWindow(refusedReview, 768));
await until(() => firstReview.viewportRead == null);
assert.equal(firstReview.window, latestWindow, "return to covered rows invalidates the read");
globalThis.planReviewHarness.callbacks.onWindow(firstReview, 0);
planWindows[5].resolve(originalWindow);
await until(() => firstReview.viewportRead == null);
assert.equal(firstReview.window, originalWindow);
// Current viewport overlap, not the latest requested offset, decides whether
// a scroll reply may publish. Keyboard/highlight calls use their separate path.
const overlapCallBase = planWindows.length;
let viewportIndex = 280;
const overlaps = (window) => window.offset <= viewportIndex
  && window.offset + window.rows.length > viewportIndex;
globalThis.planReviewHarness.callbacks.onWindow(firstReview, 256, overlaps);
for (const offset of [260, 264, 268, 272]) {
  viewportIndex = offset + 32;
  globalThis.planReviewHarness.callbacks.onWindow(firstReview, offset, overlaps);
}
assert.equal(planWindows.length, overlapCallBase + 1);
const overlappingWindow = planWindow(refusedReview, 256);
overlappingWindow.total = 1000;
overlappingWindow.rows = Array.from({length: 256}, (_, index) => ({
  ...originalWindow.rows[0], visible_index: 256 + index,
}));
planWindows.at(-1).resolve(overlappingWindow);
await until(() => firstReview.viewportRead == null);
assert.equal(firstReview.window, overlappingWindow);
assert.equal(planWindows.length, overlapCallBase + 1, "newer covered scroll demand does not discard the response");
firstReview.window = originalWindow;
for (const reason of ["settings", "zero-height", "disjoint", "failure"]) {
  const base = planWindows.length;
  const settlements = [];
  globalThis.planReviewHarness.callbacks.onWindow(firstReview, 768,
    () => reason === "settings", (outcome) => settlements.push(outcome));
  if (reason === "settings") settingsButton().click();
  if (reason === "failure") planWindows[base].reject(new Error("read unavailable"));
  else planWindows[base].resolve(planWindow(refusedReview, 768));
  await until(() => firstReview.viewportRead == null);
  assert.deepEqual(settlements, [reason === "settings" ? "retired" : undefined],
    `${reason} releases the exact renderer request`);
  assert.equal(planWindows.length, base + 1, "settlement does not automatically retry the read");
  assert.equal(firstReview.window, originalWindow, "dropped reads preserve accepted rows");
  if (reason === "settings") await reopenUnchangedPlan();
  await turns();
}
// Returning to this task creates a new navigation demand even at the same
// offset. Settlement of its old read cannot clear or fail the new queued read.
for (const failed of [false, true]) {
  const callsBefore = planWindows.length;
  globalThis.planReviewHarness.callbacks.onWindow(firstReview, 768);
  blankCard().click();
  await reopenUnchangedPlan();
  await turns();
  globalThis.planReviewHarness.callbacks.onWindow(firstReview, 768);
  assert.equal(planWindows.length, callsBefore + 1);
  if (failed) planWindows[callsBefore].reject(new Error("old navigation read failed"));
  else planWindows[callsBefore].resolve(planWindow(refusedReview, 768));
  await until(() => planWindows.length === callsBefore + 2);
  const returnedWindow = planWindow(refusedReview, 768);
  planWindows.at(-1).resolve(returnedWindow);
  await until(() => firstReview.viewportRead == null);
  assert.equal(firstReview.window, returnedWindow);
}
firstReview.window = originalWindow;
planWindows.splice(2); // Keep the following independent gesture receipt ordinals.

globalThis.planReviewHarness.callbacks.onWindow(firstReview, 768);
globalThis.planReviewHarness.callbacks.onViewChange(firstReview, { sortColumn: "size" });
assert.equal(firstReview.pending, "view", "view feedback is published before its receipt");
assert.equal(readsFor(firstReview).foregroundReaders, 2, "scroll and full view work have distinct reader evidence");
planWindows[2].resolve(planWindow(refusedReview, 768));
await until(() => firstReview.viewportRead == null);
assert.equal(firstReview.window, originalWindow, "a newer view action invalidates old window data");
planWindows.pop();
blankCard().click();
const sortedReview = planSummary({
  disposition: "updated", view_revision: 1, visible_row_count: 2,
  sort_column: "size", sort_direction: "ascending", preflight_ready: true,
});
planViewUpdates[0].resolve(sortedReview);
await turns();
assert.equal(planWindows.length, 2, "a hidden sort does not read a window");
assert.equal(firstReview.summary.sort_column, "path", "the late reply cannot paint the hidden Plan");
planCard().click();
planOpens.at(-1).resolve(sortedReview);
await until(() => planWindows.length === 3);
const sortedWindow = planWindow(sortedReview);
sortedWindow.total = 2;
sortedWindow.rows.push({...sortedWindow.rows[0], node_id: `node-${"c".repeat(32)}`, visible_index: 1});
planWindows[2].resolve(sortedWindow);
await until(() => reviewRenders.at(-1).review.review !== firstReview);
firstReview = reviewRenders.at(-1).review.review;
assert.equal(readsFor(firstReview).foregroundReaders, 0);
assert.equal(firstReview.summary.sort_column, "size");
assert.equal(firstReview.message, null, "successful view refresh adds no footer noise");

const detailRow = { operation_id: "9".repeat(32) };
const hostileDetail = {
  disposition: "current",
  execution_revision: 0,
  operation_id: detailRow.operation_id,
  operation: { display: "<img src=x onerror=alert(1)>" },
};
globalThis.planReviewHarness.callbacks.onExecutionDetail(firstReview, detailRow);
await until(() => executionDetails.length === 1);
assert.equal(titleSelector.hidden, false, "the Plan review page shows the title strip's selector");
settingsButton().click();
assert.equal(titleSelector.hidden, true, "Settings hides the title strip's selector");
assert.equal(firstReview.executionDetail, null, "Settings retires pending execution detail");
executionDetails[0].resolve(hostileDetail);
await turns();
assert.equal(firstReview.executionDetail, null, "a hostile reply cannot publish in Settings");
const detailCallsInSettings = executionDetails.length;
globalThis.planReviewHarness.callbacks.onExecutionDetail(firstReview, detailRow);
await turns();
assert.equal(executionDetails.length, detailCallsInSettings, "Settings admits no detail request");
await reopenUnchangedPlan();
assert.equal(firstReview.executionDetail, null, "returning from Settings restores no retired detail");

globalThis.planReviewHarness.callbacks.onExecutionDetail(firstReview, detailRow);
await until(() => executionDetails.length === 2);
settingsButton().click();
await reopenUnchangedPlan();
globalThis.planReviewHarness.callbacks.onExecutionDetail(firstReview, detailRow);
await until(() => executionDetails.length === 3);
const currentDetail = { ...hostileDetail, operation: { display: "current detail" } };
executionDetails[2].resolve(currentDetail);
await until(() => firstReview.executionDetail?.state === "current");
executionDetails[1].reject(new Error("retired detail failed late"));
await turns();
assert.equal(firstReview.executionDetail.response, currentDetail, "a late retired error cannot replace current detail");
globalThis.planReviewHarness.callbacks.onExecutionDetail(firstReview, null);
assert.equal(firstReview.executionDetail, null);

const plannedReadsBeforeHighlight = planDetails.length;
const [pointerRow, keyboardRow] = firstReview.window.rows;
globalThis.planReviewHarness.callbacks.onHighlight(firstReview, "replace", keyboardRow.node_id, true, 1, 0);
await advanceClock(100);
assert.equal(executionDetails.length, 3, "a planned row needs no execution detail");
assert.equal(planDetails.length, plannedReadsBeforeHighlight + 1,
  "keyboard travel reads only the settled row's planned paths");
const retiredPlannedRead = planDetails.at(-1);
globalThis.planReviewHarness.callbacks.onHighlight(firstReview, "replace", pointerRow.node_id);
await turns();
assert.equal(planWindows.length, 3, "neither loaded gesture reads a window");
assert.equal(planHighlights.length, 0, "neither loaded gesture stages a range");
assert.equal(planDetails.length, plannedReadsBeforeHighlight + 2,
  "a pointer click owns a distinct planned-detail read");
const plannedNodeId = pointerRow.node_id;
assert.equal(firstReview.localNodeId, plannedNodeId);
const plannedReply = { disposition: "current", view_revision: firstReview.summary.view_revision,
  node_id: plannedNodeId, detail: { path: "Case\\Current.txt",
    prior_path: "Case\\Previous.txt", move_destination_path: null, path_origin: "target", source_path: null, notice: null } };
planDetails.at(-1).resolve(plannedReply);
await until(() => firstReview.planDetail?.state === "current");
retiredPlannedRead.reject(new Error("late obsolete planned detail"));
await turns();
assert.equal(firstReview.planDetail.response, plannedReply,
  "late obsolete planned errors preserve the newer highlighted detail");
settingsButton().click();
assert.equal(firstReview.planDetail, null, "Settings retires planned paths");
await reopenUnchangedPlan();
assert.equal(firstReview.planDetail.state, "loading", "navigation reads the focused node again");
assert.equal(firstReview.planDetail.response, null, "navigation cannot restore retired planned paths");
const navigationPlannedRead = planDetails.at(-1);

globalThis.planReviewHarness.callbacks.onSelect(
  firstReview,
  firstReview.window.rows[0],
  false,
);
await until(() => firstReview.pending === "selection");
assert.equal(readsFor(firstReview).foregroundReaders, 1, "selection mutation, anchor, and window share one reader span");
const selectedReview = planSummary({
  disposition: "conflict", view_revision: 2, selection_revision: 1,
  selected_operation_count: 1,
});
planSelections[0].resolve(selectedReview);
await until(() => planWindows.length === 4);
planWindows[3].resolve(planWindow(selectedReview));
await until(() => firstReview.pending === null);
assert.equal(readsFor(firstReview).foregroundReaders, 0);
navigationPlannedRead.resolve(plannedReply);
await turns();
assert.equal(firstReview.planDetail.viewRevision, 2, "the same row in a new view gets fresh detail");
assert.equal(firstReview.planDetail.response, null, "a newer view discards the navigation detail reply");

firstReview.summary = planSummary({
  disposition: "current",
  view_revision: 2,
  selection_revision: 1,
  preflight_ready: true,
  preflight_refusal_count: 0,
  warning_count: 0,
  requires_destructive_confirmation: false,
  destructive_operation_count: 0,
  required_bytes: "7",
});
globalThis.planReviewHarness.callbacks.onExecute(firstReview, executeInvoker);
await until(() => planExecutions.length === 1);
assert.equal(confirmationRequests.length, 0, "non-destructive Execute bypasses confirmation");
assert.deepEqual(
  calls.at(-1),
  ["execute-plan", TASK_G, firstReview.summary.request_id, 1, false],
);
planExecutions[0].reject(Object.assign(new Error("maintenance-guidance-sentinel"),
  { code: "maintenance_pending" }));
await until(() => reviewRenders.at(-1).attempts.executionAttempt === null);
assert.equal(wording(firstReview.message), ERROR_MESSAGES.maintenance_pending);

firstReview.summary = planSummary({
  disposition: "current",
  view_revision: 2,
  selection_revision: 1,
  preflight_ready: true,
  preflight_refusal_count: 0,
  warning_count: 0,
  requires_destructive_confirmation: true,
  destructive_operation_count: 1,
  destructive_operation_counts: { update: 1, move_update: 0, trash: 0, delete: 0 },
  irreversible_operation_count: 1,
  irreversible_update_count: 1,
  required_bytes: "7",
});
globalThis.planReviewHarness.callbacks.onExecute(firstReview, executeInvoker);
assert.equal(firstReview.pending, "confirmation", "modal feedback precedes confirmation");
assert.equal(renderedView(reviewRenders.at(-1)).closeBlockReason?.code, "close_execution_in_flight",
  "a pending confirmation fences Close");
assert.equal(planExecutions.length, 1, "destructive Execute does not submit before confirmation");
assert.equal(confirmationRequests.length, 1);
globalThis.planReviewHarness.callbacks.onSelect(
  firstReview,
  firstReview.window.rows[0],
  false,
);
assert.equal(planSelections.length, 1, "selection cannot change while the modal owns the intent");
confirmationRequests[0].onCancel();
await turns();
assert.equal(planExecutions.length, 1, "Cancel submits no command");
assert.equal(firstReview.pending, null);

globalThis.planReviewHarness.callbacks.onExecute(firstReview, executeInvoker);
assert.equal(confirmationRequests.length, 2);
const frozenRequestId = firstReview.summary.request_id;
const frozenSelectionRevision = firstReview.summary.selection_revision;
const frozenSummary = firstReview.summary;
firstReview.summary = planSummary({
  ...firstReview.summary,
  request_id: "d".repeat(32),
  selection_revision: 9,
});
confirmationRequests[1].onConfirm();
confirmationRequests[1].onConfirm();
await turns();
assert.equal(planExecutions.length, 1, "a changed selection invalidates destructive consent");
assert.equal(firstReview.pending, null);
firstReview.summary = frozenSummary;
globalThis.planReviewHarness.callbacks.onExecute(firstReview, executeInvoker);
confirmationRequests[2].onConfirm();
confirmationRequests[2].onConfirm();
await until(() => planExecutions.length === 2);
assert.deepEqual(
  calls.at(-1),
  ["execute-plan", TASK_G, frozenRequestId, frozenSelectionRevision, true],
  "Confirm submits the one exact pre-dialog snapshot",
);
assert.equal(firstReview.pending, "execute", "execute feedback precedes admission");
blankCard().click();
const executionSession = "8".repeat(32);
const planDrain = drains.get(TASK_G);
let executionOutcomeChecks = 0;
const checkExecution = () => {
  executionOutcomeChecks += 1;
  return Promise.resolve(null);
};
planExecutions[1].notify({ state: "unavailable", canCheck: true,
  message: EXECUTION_CHECK_SENTINEL, check: checkExecution });
await until(() => reviewRenders.at(-1).attempts.executionAttempt.recovery?.canCheck === true);
assert.equal(firstReview.pending, "execute");
assert.equal(reviewRenders.at(-1).attempts.executionAttempt.state, "submitting");
globalThis.planReviewHarness.callbacks.onSelect(
  firstReview,
  firstReview.window.rows[0],
  false,
);
assert.equal(planSelections.length, 1, "uncertain admission keeps selection frozen");
assert.equal(planExecutions.length, 2, "navigation cannot create an implicit retry");
const uncertainClose = walk(app).find(
  (element) => element.ariaLabel === "Resolve the in-flight execution request before closing.",
);
assert.equal(uncertainClose?.disabled, true, "uncertain admission visibly fences Close");
const closeCallsBeforeUncertainClick = closes.length;
uncertainClose.click();
assert.equal(
  closes.length,
  closeCallsBeforeUncertainClick,
  "uncertain admission cannot issue a Close command",
);
planCard().click();
const replacementSummaryForCheck = planSummary({
  ...firstReview.summary, selection_revision: 10,
});
const replacementWindows = planWindows.length;
planOpens.at(-1).resolve(replacementSummaryForCheck);
await until(() => planWindows.length === replacementWindows + 1);
planWindows.at(-1).resolve(planWindow(replacementSummaryForCheck));
await until(() => probe.task(TASK_G).review.review !== firstReview);
const replacementReview = probe.task(TASK_G).review.review;
assert.equal(replacementReview.summary, replacementSummaryForCheck);
planExecutions[1].recovery.message = null; // Check uses the original handle without its notice.
globalThis.planReviewHarness.callbacks.onExecute(replacementReview, executeInvoker);
await until(() => executionOutcomeChecks === 1);
assert.equal(planExecutions.length, 2,
  "checking the original confirmed intent after review replacement does not resubmit execution");
const admissionOpenBase = planOpens.length;
const planTerminalSnapshot = pageSnapshot(TASK_G, SESSION_G, {
  revision: 40, session_state: "completed", terminal_result: null,
});
planDrain.acceptUpdate(planTerminalSnapshot);
assert.equal(reviewRenders.at(-1).snapshot.snapshot, planTerminalSnapshot);
planExecutions[1].resolve({ task_id: TASK_G, session_id: executionSession, request_id: executionSession });
await until(() => calls.some(
  (call) => call[0] === "drain" && call[1] === TASK_G && call[2] === executionSession,
));
const executionDrain = drains.get(TASK_G);
assert.equal(reviewRenders.at(-1).snapshot.snapshot, null,
  "execution admission retires the Plan session's presentation");
assert.equal(taskStatusDigest(reviewRenders.at(-1)).title, "Execution in progress",
  "the rail cannot report the Plan terminal state for active execution");
assert.notEqual(executionDrain, planDrain, "execution replaces the released plan drain");
assert.equal(planExecutions.length, 2, "navigation cannot duplicate execution admission");
await until(() => planOpens.length === admissionOpenBase + 1);
const admissionReload = planOpens.at(-1);

planDrain.acceptUpdate(pageSnapshot(TASK_G, SESSION_G, {lifecycle_state: "paused"}));
assert.equal(
  controlState(reviewRenders.at(-1)),
  "running",
  "a released plan drain cannot change the execution session",
);
const preRefreshReview = reviewRenders.at(-1).review.review;
assert.equal(preRefreshReview.pending, null, "the replacement review no longer holds the accepted admission");
globalThis.planReviewHarness.callbacks.onControl(preRefreshReview, "pause");
assert.equal(preRefreshReview.pending, "pause", "control feedback precedes its receipt");
assert.deepEqual(calls.at(-1), ["control-execution", TASK_G, executionSession, "pause"]);
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: "running" }));
assert.equal(reviewRenders.at(-1).snapshot.snapshot?.session_id, executionSession,
  "the execution's lower independent revision is adopted");
executionControls[0].resolve({
  code: "accepted", session_id: executionSession, before: "running",
  after: "pausing", detail: "Pause requested; custody is reaching a checkpoint.", accepted: true,
});
await until(() => preRefreshReview.pending === null);
assert.equal(controlState(reviewRenders.at(-1)), "running",
  "the accepted control receipt does not replace snapshot state");
assert.equal(preRefreshReview.message, null);
assert.equal(reviewRenders.at(-1).attempts.executionControlAttempt.accepted, true);
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: "paused" }));
assert.equal(controlState(reviewRenders.at(-1)), "paused");
executionDrain.acceptRefusal(new Error("drain interrupted"), () => true);
assert.match(taskStatusDigest(reviewRenders.at(-1)).detail, /Task updates stopped/);
executionDrain.acceptRecovered(TASK_G, executionSession);
assert.equal(preRefreshReview.message, null, "recovery stores no lifecycle copy");
// A paused run offers no draft, though the last Setup read still allowed one.
assert.equal(probe.task(TASK_G).attempts.start.form.setup.can_edit, true);
assert.equal(renderedView(probe.task(TASK_G)).canEditSetup, false);
globalThis.planReviewHarness.callbacks.onEditSetup(probe.task(TASK_G), null);
assert.equal(probe.page, "task");
assert.equal(setupDrafts.length, 1);

// Execution admission does not replace the old review object until reload
// succeeds, but it commits that review's selection: the stale UI offers no
// selection, and selection sends nothing. Plan again is deliberately not
// used: it creates a different task identity.
const viewWindowBase = planWindows.length;
admissionReload.reject(new Error("post-admission reload failed"));
await turns();
assert.equal(planOpens.length, admissionOpenBase + 1, "Execute starts a single post-admission Plan read");
await until(() => planWindows.length === viewWindowBase + 1);
const retainedAdmissionReview = reviewRenders.at(-1).review.review;
const unchangedSelection = retainedAdmissionReview.summary;
const unchangedAdmissionWindow = retainedAdmissionReview.window;
assert.equal(retainedAdmissionReview.pending, null);
assert.equal(selectionCommitted(reviewRenders.at(-1)), true);
assert.equal(reviewRenders.at(-1).attempts.executionAttempt, null);
globalThis.planReviewHarness.callbacks.onSelect(
  retainedAdmissionReview, retainedAdmissionReview.window.rows[0], false,
);
await turns();
assert.equal(planSelections.length, 1, "an accepted execution's selection sends no request");
assert.equal(readsFor(retainedAdmissionReview).foregroundReaders, 0);
// A view change is the foreground gesture that remains.
const rowCollapse = { collapseNodeId: retainedAdmissionReview.window.rows[0].node_id, collapsed: true };
const viewUpdateBase = planViewUpdates.length;
globalThis.planReviewHarness.callbacks.onViewChange(retainedAdmissionReview, rowCollapse);
await until(() => readsFor(retainedAdmissionReview).foregroundReaders === 1);
planWindows[viewWindowBase].resolve(planWindow(unchangedSelection));
await until(() => !reviewRenders.at(-1).review.executionWindowRefreshRunning);
assert.equal(retainedAdmissionReview.window, unchangedAdmissionWindow, "a view change supersedes background publication");
assert.equal(reviewRenders.at(-1).review.executionWindowDirty, true);
planViewUpdates[viewUpdateBase].reject(new Error("view response failed"));
await until(() => planOpens.length === admissionOpenBase + 2);
const viewRecoveryReload = planOpens.at(-1);
assert.equal(readsFor(retainedAdmissionReview).foregroundReaders, 0);
assert.equal(retainedAdmissionReview.summary, unchangedSelection, "a rejected view change has no effect");

// Until the new scope is confirmed, a second collapse cannot change the view.
globalThis.planReviewHarness.callbacks.onViewChange(retainedAdmissionReview, rowCollapse);
await turns();
assert.equal(planViewUpdates.length, viewUpdateBase + 1);
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: "paused" }));
flushExecutionPaint();
viewRecoveryReload.reject(new Error("view recovery reload failed"));
await until(() => !reviewRenders.at(-1).review.reviewLoading);
assert.equal(retainedAdmissionReview.reload?.message.code, "view_unavailable");
probe.pages.plan.onReloadPlan(reviewRenders.at(-1));
await until(() => planOpens.length === admissionOpenBase + 3);
const committedReload = planOpens.at(-1);
assert.equal(readsFor(retainedAdmissionReview).foregroundReaders, 0);
assert.equal(retainedAdmissionReview.summary, unchangedSelection);

const committedReview = planSummary({
  request_id: unchangedSelection.request_id,
  selection_state: "committed", view_revision: 3, selection_revision: 1,
  preflight_ready: true, preflight_refusal_count: 0, warning_count: 0,
});
committedReload.resolve(committedReview);
const committedWindowBase = planWindows.length;
await until(() => planWindows.length === committedWindowBase + 1);
planWindows.at(-1).resolve(planWindow(committedReview));
await until(() => !reviewRenders.at(-1).review.reviewLoading);
assert.equal(reviewRenders.at(-1).review.review.summary.selection_state, "committed",
  "post-admission reconciliation keeps the summary committed");
await until(() => !reviewRenders.at(-1).review.executionWindowRefreshRunning);
assert.equal(reviewRenders.at(-1).review.review.window.offset, unchangedAdmissionWindow.offset,
  "post-admission execution reconciliation retains the foreground viewport");
const liveTask = reviewRenders.at(-1);
assert.equal(liveTask.snapshot.sessionId, executionSession);
assert.equal(liveTask.review.review.summary.selection_state, "committed");
assert.equal(
  controlState(liveTask),
  "paused",
  "Plan review refresh preserves the observed live control state",
);
assert.equal(readsFor(liveTask.review.review).foregroundReaders, 0);
assert.equal(liveTask.review.reviewLoading, false);
assert.equal(liveTask.review.executionWindowRefreshRunning, false);
assert.equal(liveTask.snapshot.sessionKind, "sync-execution");
assert.equal(liveTask.review.reviewSessionId, liveTask.snapshot.executionSessionId);
const executedWindowBase = planWindows.length;
planCard().click();
planOpens.at(-1).resolve(committedReview);
await until(() => planWindows.length === executedWindowBase + 1, "execution evidence needs a fresh window");
planWindows.at(-1).resolve(planWindow(committedReview));
await until(() => !liveTask.review.reviewLoading);

const conflictWindow = (reviewSummary) => ({
  ...planWindow(reviewSummary), disposition: "conflict",
});
const conflictOpenBase = planOpens.length;
function publishExecutionProgress() {
  executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: controlState(liveTask),
      active_item: liveTask.snapshot.executionPresentation?.activeItem ?? null }));
  flushExecutionPaint();
}
function flushExecutionPaint() {
  assert.equal(executionPaints.size, 1);
  const [paint] = executionPaints;
  executionPaints.delete(paint);
  paint();
}
const renderCount = reviewRenders.length;
const windowCount = planWindows.length;
const burstAnchorCount = planAnchors.length;
for (let index = 0; index < 10; index += 1) {
  executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: controlState(liveTask),
      last_settled_operation_id: index.toString(16).padStart(32, "0") }));
}
assert.equal(liveTask.snapshot.executionPresentation.lastSettledOperationId, "9".padStart(32, "0"),
  "a batch of fast outcomes retains only its latest processed operation before painting");
assert.equal(planAnchors.length, burstAnchorCount, "fast settled operations launch no per-file anchor requests");
assert.equal(executionPaints.size, 1, "ordinary snapshots share one pending presentation");
const dirtyBeforeGap = liveTask.review.executionWindowDemand.token;
const livePlanReads = globalThis.taskHarness.planReads(liveTask);
const readBeforeGap = livePlanReads.captureRefresh(dirtyBeforeGap);
const priorReadDisposition = () => livePlanReads.refreshDisposition(readBeforeGap, true, true,
  liveTask.review.executionWindowDemand.token);
assert.equal(priorReadDisposition(), "current");
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, {
  lifecycle_state: controlState(liveTask), gap_first_missed_seq: 3, loss_count: 1,
}));
assert.equal(priorReadDisposition(), "reread", "a window read captured before the gap must reread");
assert.notEqual(liveTask.review.executionWindowDemand.token, dirtyBeforeGap,
  "a loss invalidates prior reads at the accepted snapshot");
assert.equal(executionPaints.size, 0, "the gap supersedes the pending paint");
assert.ok(reviewRenders.length > renderCount, "the gap is immediately visible");
let conflictWindowBase = windowCount;
await until(() => planWindows.length === conflictWindowBase + 1);
planWindows.at(-1).resolve(conflictWindow(committedReview));
await until(() => planOpens.length === conflictOpenBase + 1);
const firstConflictReload = planOpens.at(-1);
firstConflictReload.resolve(committedReview);
await until(() => planWindows.length === conflictWindowBase + 2);
planWindows.at(-1).resolve(conflictWindow(committedReview));
await until(() => reviewRenders.at(-1).review.executionWindowRefreshRunning === false
  && reviewRenders.at(-1).review.reviewLoading === false);
await turns();
assert.equal(planWindows.length, conflictWindowBase + 2, "a persistent conflict cannot self-poll");
assert.equal(planOpens.length, conflictOpenBase + 1, "a conflict gets one forced review reopen");
assert.equal(liveTask.review.review.reload?.message.code, "view_unavailable", "a conflict offers one explicit Reload view");

const conflictedReview = liveTask.review.review;
publishExecutionProgress();
await until(() => planWindows.length === conflictWindowBase + 3);
publishExecutionProgress();
assert.equal(planWindows.length, conflictWindowBase + 3, "a newer live event cannot open a parallel window read");
planWindows.at(-1).resolve(conflictWindow(committedReview));
await until(() => planWindows.length === conflictWindowBase + 4,
  "a newer dirty demand reopens the window after its read settles");
assert.equal(planOpens.length, conflictOpenBase + 1,
  "a newer dirty demand rereads before interpreting a stale conflict receipt");
planWindows.at(-1).resolve(conflictWindow(committedReview));
conflictWindowBase += 1;
await until(() => planOpens.length === conflictOpenBase + 2);
const secondConflictReload = planOpens.at(-1);
secondConflictReload.resolve(committedReview);
await until(() => planWindows.length === conflictWindowBase + 4);
planWindows.at(-1).resolve(planWindow(committedReview));
await until(() => liveTask.review.review !== conflictedReview);
await turns();
assert.equal(planWindows.length, conflictWindowBase + 4, "the one forced reopen captures the newer live event");
let liveReview = liveTask.review.review;
const executionWindow = (reviewSummary, offset, revision, result = null) => ({
  ...planWindow(reviewSummary, offset),
  total: 2048,
  rows: planWindow(reviewSummary, offset).rows.map((row) => ({
    ...row, visible_index: offset, node_id: `node-${detailRow.operation_id}`,
    row_kind: "operation", operation_id: detailRow.operation_id, operation_kind: "copy", presentation_kind: "copy",
    display: "example.bin", notice: null, operation_count: 1,
    selectable_operation_count: 1, selected_operation_count: 1, selection: "selected",
    execution: { operation: null, automatic_verification: null, evidence: null },
  })),
  execution: {
    ...planWindow(reviewSummary, offset).execution,
    session_id: executionSession,
    execution_revision: revision,
    result,
    started_at: result === null ? null : "2026-09-23T01:00:00+00:00",
    ended_at: result === null ? null : "2026-09-23T01:01:05+00:00",
    failed_operation_count: result === null ? null : result.filesystem === "failed" ? 1 : 0,
    disk_capacity_failure_count: result === null ? null : 0,
    has_successful_copied_files: result === null ? null : false,
  },
});
const executionResult = (patch = {}) => ({
  headline: "success", filesystem: "completed", integrity: "verified",
  recording: "ok", audit: "ok", disposition: "ran", canceled: false,
  phases: [], bytes_done: "0", bytes_total: "0", error: null,
  recording_degraded_items: 0, recording_issues: [], omitted_detail_count: 0,
  presentation_omitted_detail_count: 0, review_refusal: null, ...patch,
});
const failedResult = executionResult({ headline: "failed", filesystem: "failed" });
const completedResult = executionResult();
const arbitrationWindowBase = planWindows.length;
assert.equal(liveTask.review.executionWindowRefreshRunning, false);

globalThis.planReviewHarness.callbacks.onWindow(liveReview, 256);
publishExecutionProgress();
assert.equal(planWindows.length, arbitrationWindowBase + 1, "scroll-first dirty refresh waits");
planWindows[arbitrationWindowBase].resolve(executionWindow(committedReview, 256, 2));
await until(() => planWindows.length === arbitrationWindowBase + 2);
planWindows[arbitrationWindowBase + 1].resolve(executionWindow(committedReview, 256, 2));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(liveReview.window.offset, 256);

publishExecutionProgress();
await until(() => planWindows.length === arbitrationWindowBase + 3);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 512);
planWindows[arbitrationWindowBase + 3].resolve(executionWindow(committedReview, 512, 3));
await until(() => liveReview.window.offset === 512);
liveReview.executionDetail = { retained: true };
planWindows[arbitrationWindowBase + 2].resolve(executionWindow(committedReview, 256, 1, failedResult));
await until(() => planWindows.length === arbitrationWindowBase + 5);
assert.equal(liveReview.window.execution.execution_revision, 3);
assert.deepEqual(liveReview.executionDetail, { retained: true });
assert.notDeepEqual(liveReview.window.execution.result, failedResult);
planWindows[arbitrationWindowBase + 4].resolve(executionWindow(committedReview, 512, 4, completedResult));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(liveReview.window.execution.execution_revision, 4);
assert.deepEqual(liveReview.window.execution.result, completedResult);
assert.equal(liveReview.window.execution.started_at, "2026-09-23T01:00:00+00:00");
assert.equal(liveReview.window.execution.ended_at, "2026-09-23T01:01:05+00:00");
assert.equal(liveReview.executionDetail, null);

publishExecutionProgress();
await until(() => planWindows.length === arbitrationWindowBase + 6);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, null);
planWindows[arbitrationWindowBase + 5].resolve(executionWindow(committedReview, 512, 3));
await until(() => planWindows.length === arbitrationWindowBase + 7,
  "a refresh overtaken by a viewport cancellation rereads");
assert.equal(liveReview.window.execution.execution_revision, 4);
planWindows[arbitrationWindowBase + 6].resolve(executionWindow(committedReview, 512, 4));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(readsFor(liveReview).foregroundReaders, 0);

publishExecutionProgress();
await until(() => planWindows.length === arbitrationWindowBase + 8);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 768);
planWindows[arbitrationWindowBase + 7].resolve(executionWindow(committedReview, 512, 4));
await turns();
assert.equal(liveReview.window.offset, 512, "refresh completion during foreground work is inert");
planWindows[arbitrationWindowBase + 8].resolve(executionWindow(committedReview, 768, 5));
await until(() => planWindows.length === arbitrationWindowBase + 10);
planWindows[arbitrationWindowBase + 9].resolve(executionWindow(committedReview, 768, 5));
await until(() => !liveTask.review.executionWindowRefreshRunning);

publishExecutionProgress();
await until(() => planWindows.length === arbitrationWindowBase + 11);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1024);
planWindows[arbitrationWindowBase + 11].resolve(executionWindow(committedReview, 1024, 5));
await until(() => liveReview.window.offset === 1024);
planWindows[arbitrationWindowBase + 10].resolve(executionWindow(committedReview, 768, 5));
await until(() => planWindows.length === arbitrationWindowBase + 13);
assert.equal(liveReview.window.offset, 1024, "late equal-revision refresh cannot replace foreground offset");
planWindows[arbitrationWindowBase + 12].resolve(executionWindow(committedReview, 1024, 5));
await until(() => !liveTask.review.executionWindowRefreshRunning);

publishExecutionProgress();
await until(() => planWindows.length === arbitrationWindowBase + 14);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1280);
assert.equal(readsFor(liveReview).foregroundReaders, 1);
planWindows[arbitrationWindowBase + 13].reject(new Error("superseded refresh failed"));
planWindows[arbitrationWindowBase + 14].resolve(executionWindow(committedReview, 1280, 6));
await until(() => planWindows.length === arbitrationWindowBase + 16);
assert.doesNotMatch(wording(liveReview.message) ?? "", /refresh delayed/, "a stale rejection publishes no error");
planWindows[arbitrationWindowBase + 15].resolve(executionWindow(committedReview, 1280, 6));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(liveReview.window.offset, 1280);
assert.equal(readsFor(liveReview).foregroundReaders, 0);
planWindows.splice(arbitrationWindowBase);

const foregroundViewWindowBase = planWindows.length;
const foregroundViewUpdate = planViewUpdates.length;
const viewWindowBefore = liveReview.window;
deferAnchor = true;
globalThis.planReviewHarness.callbacks.onViewChange(liveReview, { sortColumn: "size" });
publishExecutionProgress();
await until(() => liveTask.review.executionWindowDirty === true);
assert.equal(planWindows.length, foregroundViewWindowBase, "dirty refresh defers through view mutation");
const liveViewSummary = planSummary({
  ...committedReview, disposition: "applied", view_revision: 4,
  sort_column: "size", sort_direction: "ascending",
});
planViewUpdates[foregroundViewUpdate].resolve(liveViewSummary);
await until(() => planAnchors.length === 1);
assert.equal(planWindows.length, foregroundViewWindowBase, "anchor acquisition still owns the foreground span");
assert.equal(liveReview.window, viewWindowBefore);
planAnchors[0].resolve({ disposition: "current", index: 1280 });
deferAnchor = false;
await until(() => planWindows.length === foregroundViewWindowBase + 1);
assert.deepEqual(calls.at(-1), ["plan-window", TASK_G, 4, 1280, 256]);
planWindows[foregroundViewWindowBase].resolve(executionWindow(liveViewSummary, 1280, 6));
await until(() => planWindows.length === foregroundViewWindowBase + 2);
assert.deepEqual(calls.at(-1), ["plan-window", TASK_G, 4, 1280, 256]);
planWindows[foregroundViewWindowBase + 1].resolve(executionWindow(liveViewSummary, 1280, 6));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(readsFor(liveReview).foregroundReaders, 0);
assert.equal(liveTask.review.executionWindowDirty, false);
planWindows.splice(foregroundViewWindowBase);

const foregroundHighlightWindowBase = planWindows.length;
const liveHighlightSummary = planSummary({
  ...liveViewSummary, disposition: "applied", highlight_revision: 1, highlighted_count: 1,
  highlight_anchor_node_id: liveReview.window.rows[0].node_id,
  highlight_focus_node_id: liveReview.window.rows[0].node_id,
  highlight_focus_visible_index: 1280,
});
const autoDetailsBefore = executionDetails.length;
globalThis.planReviewHarness.callbacks.onHighlight(liveReview, "clear", null);
globalThis.planReviewHarness.callbacks.onHighlight(liveReview, "toggle", liveReview.window.rows[0].node_id);
await until(() => planHighlights.length === 1);
publishExecutionProgress();
await turns();
assert.equal(planWindows.length, foregroundHighlightWindowBase, "highlight mutation itself holds dirty replay");
planHighlights[0].resolve(liveHighlightSummary);
await until(() => planWindows.length === foregroundHighlightWindowBase + 1);
publishExecutionProgress();
assert.equal(planWindows.length, foregroundHighlightWindowBase + 1, "dirty refresh defers through highlight window");
planWindows[foregroundHighlightWindowBase].resolve(executionWindow(liveHighlightSummary, 1280, 6));
await until(() => planWindows.length === foregroundHighlightWindowBase + 2);
assert.equal(executionDetails.length, autoDetailsBefore + 1,
  "authoritative focused operation requests one bounded detail");
planWindows[foregroundHighlightWindowBase + 1].resolve(executionWindow(liveReview.summary, 1280, 6));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(executionDetails.length, autoDetailsBefore + 1,
  "unchanged execution revision and focus do not duplicate detail reads");
assert.equal(readsFor(liveReview).foregroundReaders, 0);
assert.equal(liveTask.review.executionWindowDirty, false);
planWindows.splice(foregroundHighlightWindowBase);

const failedForegroundBase = planWindows.length;
const windowBeforeErrors = liveReview.window;
globalThis.planReviewHarness.callbacks.onHighlight(liveReview, "toggle", liveReview.window.rows[0].node_id);
await until(() => planHighlights.length === 2);
const rejectedHighlight = liveReview.highlightQueue.catch(() => {});
publishExecutionProgress();
planHighlights[1].reject(new Error("highlight request failed"));
await rejectedHighlight;
await until(() => planWindows.length === failedForegroundBase + 1);
assert.equal(readsFor(liveReview).foregroundReaders, 0, "rejected highlight releases its entire span");
assert.equal(liveReview.window, windowBeforeErrors);
planWindows[failedForegroundBase].resolve(executionWindow(liveReview.summary, 1280, 6));
await until(() => !liveTask.review.executionWindowRefreshRunning);
const windowBeforeScrollError = liveReview.window;
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1536);
publishExecutionProgress();
planWindows[failedForegroundBase + 1].reject(new Error("scroll request failed"));
await until(() => planWindows.length === failedForegroundBase + 3);
assert.equal(readsFor(liveReview).foregroundReaders, 0, "rejected scroll cannot strand dirty refresh");
assert.equal(liveReview.window, windowBeforeScrollError);
assert.deepEqual(calls.at(-1), ["plan-window", TASK_G, liveReview.summary.view_revision, 1280, 256]);
planWindows[failedForegroundBase + 2].resolve(executionWindow(liveReview.summary, 1280, 6));
await until(() => !liveTask.review.executionWindowRefreshRunning);
planWindows.splice(failedForegroundBase);

async function returnToExecution(window, revision) {
  const windows = planWindows.length;
  const opens = planOpens.length;
  const summary = liveReview.summary;
  liveReview.scrollTop = window.offset * 24;
  planCard().click();
  assert.equal(planOpens.length, opens + 1, "an execution return checks the latest Plan summary");
  planOpens.at(-1).resolve(summary);
  await until(() => planWindows.length === windows + 1);
  const offset = calls.filter(([name]) => name === "plan-window").at(-1)[3];
  assert.equal(offset, window.offset, "return reads the retained viewport");
  planWindows.at(-1).resolve(executionWindow(summary, offset, revision));
  await until(() => !liveTask.review.reviewLoading);
  liveReview = liveTask.review.review;
  assert.equal(liveReview.scrollTop, window.offset * 24, "the fresh window retains the reading position");
  assert.equal(liveReview.window.offset, window.offset);
}

// A response cannot publish across navigation.
for (const destination of ["settings", "task"]) {
  const navigationBase = planWindows.length;
  const retainedWindow = liveReview.window;
  const retainedResult = liveReview.window.execution.result;
  publishExecutionProgress();
  await until(() => planWindows.length === navigationBase + 1);
  if (destination === "settings") settingsButton().click();
  else blankCard().click();
  planWindows[navigationBase].resolve(executionWindow(liveReview.summary, 0, 1, failedResult));
  await until(() => !liveTask.review.executionWindowRefreshRunning);
  assert.equal(liveReview.window, retainedWindow);
  assert.equal(liveReview.window.execution.result, retainedResult);
  assert.equal(liveTask.review.executionWindowDirty, true);
  await turns();
  assert.equal(planWindows.length, navigationBase + 1, "hidden dirty review does not self-poll");
  await returnToExecution(retainedWindow, 6);
  await until(() => !liveTask.review.executionWindowRefreshRunning);
  assert.equal(liveTask.review.executionWindowDirty, false);
  planWindows.splice(navigationBase);
}

const followAnchorBase = planAnchors.length;
const moveUpdateBase = planViewUpdates.length;
const moveWindowBase = planWindows.length;
const moveSummary = { ...liveReview.summary, view_revision: liveReview.summary.view_revision + 1,
  search_query: "", filters: [], disposition: "applied" };
globalThis.planReviewHarness.callbacks.onRevealMove(liveReview, `node-${"9".repeat(32)}`);
await until(() => planViewUpdates.length === moveUpdateBase + 1);
assert.equal(liveReview.pending, "view");
planViewUpdates[moveUpdateBase].resolve({ summary: moveSummary, node_id: `node-${"8".repeat(32)}`, index: 400 });
await until(() => planWindows.length === moveWindowBase + 1);
assert.deepEqual(calls.at(-1), ["plan-window", TASK_G, moveSummary.view_revision, 396, 256]);
planWindows[moveWindowBase].resolve(executionWindow(moveSummary, 396, 6));
await until(() => liveReview.pending === null);
assert.equal(liveReview.summary, moveSummary);
assert.equal(liveReview.follow.enabled, false);
assert.equal(liveReview.moveScrollOffset, 396);
assert.equal(readsFor(liveReview).foregroundReaders, 0);
let moveWindowBeforeStale = liveReview.window;
globalThis.planReviewHarness.callbacks.onRevealMove(liveReview, `node-${"9".repeat(32)}`);
await until(() => planViewUpdates.length === moveUpdateBase + 2);
settingsButton().click();
planViewUpdates[moveUpdateBase + 1].resolve({ summary: { ...moveSummary, view_revision: moveSummary.view_revision + 1 },
  node_id: `node-${"8".repeat(32)}`, index: 500 });
await until(() => liveReview.pending === null);
assert.equal(liveReview.window, moveWindowBeforeStale);
assert.equal(planWindows.length, moveWindowBase + 1);
await returnToExecution(moveWindowBeforeStale, 6);
moveWindowBeforeStale = liveReview.window;
const staleMoveUpdateBase = planViewUpdates.length;
const staleMoveWindowBase = planWindows.length;
globalThis.planReviewHarness.callbacks.onRevealMove(liveReview, `node-${"9".repeat(32)}`);
await until(() => planViewUpdates.length === staleMoveUpdateBase + 1);
planViewUpdates.at(-1).resolve({ summary: moveSummary, node_id: `node-${"8".repeat(32)}`, index: 500 });
await until(() => planWindows.length === staleMoveWindowBase + 1);
blankCard().click();
const staleMoveMessage = liveReview.message;
planWindows.at(-1).resolve({ ...executionWindow(moveSummary, 500, 6), disposition: "conflict" });
await until(() => liveReview.pending === null);
assert.equal(liveReview.window, moveWindowBeforeStale);
assert.equal(liveReview.summary, moveSummary);
assert.equal(Boolean(liveReview.reload), false, "obsolete reveal windows do not offer recovery");
assert.equal(liveReview.message, staleMoveMessage, "obsolete reveal windows remain silent");
assert.equal(readsFor(liveReview).foregroundReaders, 0);
await returnToExecution(moveWindowBeforeStale, 6);
planViewUpdates.splice(moveUpdateBase);
planWindows.splice(moveWindowBase);
const followWindowBase = planWindows.length;
const followSummaryBefore = liveReview.summary;
liveReview.summary = {
  ...liveReview.summary,
  search_query: "",
  filters: [],
  sort_column: "path",
  sort_direction: "ascending",
};
const activeOperationId = "f".repeat(32);
function sendCursor(facts) {
  executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, {
    lifecycle_state: controlState(liveTask), ...facts,
  }));
}
sendCursor({ active_item: { item_id: activeOperationId, item_type: "operation" } });
liveReview.follow.enabled = true;
liveReview.follow.eligible = true;
liveReview.follow.hasTarget = true;
deferAnchor = true;
// A settled older viewport cannot manufacture a newer intent after Follow.
const custodyAnchorBase = planAnchors.length;
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1792, () => false);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1824, () => false);
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
assert.equal(planAnchors.length, custodyAnchorBase);
planWindows[followWindowBase].resolve(executionWindow(liveReview.summary, 1792, 6));
await until(() => planAnchors.length === custodyAnchorBase + 1);
planAnchors[custodyAnchorBase].resolve({disposition:"current", index:1280});
await until(() => planWindows.length === followWindowBase + 2);
planWindows.at(-1).resolve(executionWindow(liveReview.summary, 1280, 6));
await until(() => liveReview.followRead == null);
await turns();
assert.equal(planWindows.length, followWindowBase + 2,
  "disjoint viewport settlement cannot re-admit its older intent after newer Follow admission");
assert.equal(liveReview.window.offset, 1280);
assert.equal(readsFor(liveReview).foregroundReaders, 0);
// A gesture that retains the current target keeps Follow on without
// moving a user's chosen position at gesture end.
liveReview.follow.scrollOffset = null;
globalThis.planReviewHarness.traveling = true;
globalThis.planReviewHarness.callbacks.onFollowOverride(liveReview, 1280, 1289);
globalThis.taskHarness.queuePlanFollow(liveReview);
globalThis.planReviewHarness.traveling = false;
await turns();
assert.equal(liveReview.follow.enabled, true);
assert.equal(liveReview.follow.scrollOffset, null);
liveReview.follow.anchorKey = null;
liveReview.follow.anchorIndex = null;
liveReview.follow.scrollOffset = null;
planAnchors.splice(custodyAnchorBase);
planWindows.splice(followWindowBase);

// An actual new viewport callback after queued Follow is a newer user intent.
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1792, () => false);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1824, () => false);
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1536, () => true);
planWindows[followWindowBase].resolve(executionWindow(liveReview.summary, 1792, 6));
await until(() => planWindows.length === followWindowBase + 2);
assert.equal(planAnchors.length, custodyAnchorBase, "new viewport intent replaces pending Follow before anchor dispatch");
assert.deepEqual(calls.at(-1), ["plan-window", TASK_G, liveReview.summary.view_revision, 1536, 256]);
planWindows.at(-1).resolve(executionWindow(liveReview.summary, 1536, 6));
await until(() => readsFor(liveReview).foregroundReaders === 0);
assert.equal(liveReview.window.offset, 1536);
planWindows.splice(followWindowBase);

globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1792, () => false);
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
assert.equal(planAnchors.length, followAnchorBase, "Follow waits behind the task's viewport transport");
globalThis.planReviewHarness.callbacks.onWindow(liveReview, null);
planWindows[followWindowBase].reject(new Error("retired viewport unavailable"));
await until(() => planAnchors.length === followAnchorBase + 1);
planWindows.splice(followWindowBase);
assert.equal(liveReview.followRead != null, true,
  "exact viewport cancellation cannot cancel the same-review queued Follow job");
assert.doesNotMatch(wording(liveReview.message) ?? "", /More rows unavailable/);
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
await turns();
assert.equal(
  planAnchors.length,
  followAnchorBase + 1,
  "the same target and follow generation coalesce behind one anchor lookup",
);
globalThis.planReviewHarness.callbacks.onFollowOverride(liveReview);
assert.equal(liveReview.follow.enabled, false, "manual override disables automatic follow");
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, true);
assert.equal(liveReview.follow.enabled, true, "Enable restores follow for an active target");
planAnchors[followAnchorBase].resolve({ disposition: "current", index: 1280 });
await turns();
assert.equal(
  planWindows.length,
  followWindowBase,
  "the stale anchor reply cannot navigate after a newer follow generation",
);
await until(() => planAnchors.length === followAnchorBase + 2);
planAnchors[followAnchorBase + 1].resolve({ disposition: "current", index: 1280 });
await until(() => planWindows.length === followWindowBase + 1);
const contextExecutionWindow = () => {
  const window = executionWindow(liveReview.summary, 1276, 6);
  const target = window.rows[0];
  return {...window, rows: Array.from({length:5}, (_, index) => ({...target,
    visible_index:1276 + index, node_id:index === 4 ? target.node_id : `context-${index}`}))};
};
planWindows[followWindowBase].resolve(contextExecutionWindow());
await until(() => liveReview.follow.scrollOffset === 1276);
deferAnchor = false;
planAnchors.splice(followAnchorBase);
planWindows.splice(followWindowBase);

liveReview.follow.scrollOffset = null; // the renderer consumed the first jump; the user scrolled within this window
const sameTargetWindowBase = planWindows.length;
const sameTargetAnchorBase = planAnchors.length;
publishExecutionProgress();
assert.equal(liveReview.follow.scrollOffset, null,
  "an automatic byte tick does not snap the same visible target back into place");
assert.equal(planAnchors.length, sameTargetAnchorBase,
  "the cached visible target needs no new anchor lookup");
await until(() => planWindows.length === sameTargetWindowBase + 1);
planWindows[sameTargetWindowBase].resolve(contextExecutionWindow());
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(liveReview.follow.scrollOffset, null,
  "ordinary window refresh still preserves the user's within-window scroll");
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
assert.equal(liveReview.follow.scrollOffset, 1276,
  "explicit Go to current jumps to the cached target");
assert.equal(planAnchors.length, sameTargetAnchorBase,
  "explicit cached Go does not launch an anchor lookup");
const contextWindow = liveReview.window;
liveReview.follow.anchorIndex = 2;
liveReview.window = {...contextWindow, offset:0};
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
assert.equal(liveReview.follow.scrollOffset, 0, "targets near the start clamp context to row zero");
assert.equal(liveReview.follow.anchorIndex, 2, "clamping does not rewrite the active target");
liveReview.follow.anchorIndex = 1280;
liveReview.window = contextWindow;
// A new direct operation target already in the current window needs only scroll.
{
  const saved = {window: liveReview.window, follow: {...liveReview.follow},
    presentation: liveTask.snapshot.executionPresentation, pane: liveTask.review.workPane, dirty:liveTask.review.executionWindowDirty};
  liveTask.review.executionWindowDirty = false;
  const first = "d".repeat(32);
  const second = "e".repeat(32);
  const rows = [first, second].map((operation_id, index) => ({
    ...contextWindow.rows[0], node_id: `loaded-${index}`, operation_id, visible_index: 1280 + index,
  }));
  liveReview.window = {...contextWindow, offset: 1280, rows,
    execution: {...contextWindow.execution, session_id: executionSession}};
  const retainedWindow = liveReview.window;
  const anchorCount = planAnchors.length;
  const windowCount = planWindows.length;
  sendCursor({ last_settled_integrity_item_id: first });
  liveReview.follow.scrollOffset = null;
  globalThis.taskHarness.followInSettings(liveReview);
  assert.equal(liveReview.follow.scrollOffset, null, "Settings rejects even a loaded Follow target");
  assert.equal(liveReview.follow.anchorKey, saved.follow.anchorKey);
  for (const [index, operationId] of [first, second].entries()) {
    sendCursor({ last_settled_integrity_item_id: operationId });
    liveTask.review.executionWindowDirty = false; // Exercise Follow with an already current overlay.
    liveReview.follow.scrollOffset = null;
    globalThis.taskHarness.queuePlanFollow(liveReview);
    flushExecutionPaint();
    assert.equal(liveReview.follow.anchorIndex, 1280 + index);
    assert.equal(liveReview.follow.scrollOffset, 1280, "leading context stays within loaded coverage");
    assertSameNode(liveReview.window, retainedWindow, "loaded Follow keeps the exact window");
  }
  liveReview.follow.scrollOffset = null;
  globalThis.taskHarness.queuePlanFollow(liveReview);
  flushExecutionPaint();
  assert.equal(liveReview.follow.scrollOffset, null, "same-target ticks preserve manual position");
  // The gesture skips relocation as the current row moves from 1281 to
  // 1280. Manual override must compare the viewport with the current row.
  globalThis.planReviewHarness.traveling = true;
  sendCursor({ last_settled_integrity_item_id: first });
  liveTask.review.executionWindowDirty = false;
  flushExecutionPaint();
  assert.equal(liveReview.follow.scrollOffset, null, "a new loaded target cannot move a gesture");
  globalThis.planReviewHarness.callbacks.onFollowOverride(liveReview, 1271, 1280);
  assert.equal(liveReview.follow.enabled, true, "keeping the new target in sight preserves Follow");
  globalThis.planReviewHarness.callbacks.onFollowOverride(liveReview, 1281, 1290);
  assert.equal(liveReview.follow.enabled, false, "keeping only the previous target in sight disables Follow");
  globalThis.planReviewHarness.traveling = false;
  globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, true);
  assert.equal(liveReview.follow.enabled, true);
  assert.equal(planAnchors.length, anchorCount);
  assert.equal(planWindows.length, windowCount);
  for (const outcome of ["success", "failure"]) {
    const settlements = [];
    const pendingBase = planWindows.length;
    globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1792, () => false,
      (state) => settlements.push(state));
    globalThis.planReviewHarness.callbacks.onWindow(liveReview, 1824, () => false,
      (state) => settlements.push(state));
    assert.equal(planWindows.length, pendingBase + 1, "viewport intent coalesces behind one read");
    globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
    assert.equal(liveReview.viewportRead, null, "local Go retires the competing viewport intent");
    if (outcome === "success") planWindows[pendingBase].resolve(executionWindow(liveReview.summary, 1792, 6));
    else planWindows[pendingBase].reject(new Error("obsolete viewport read"));
    await until(() => readsFor(liveReview).foregroundReaders === 0);
    await turns();
    assertSameNode(liveReview.window, retainedWindow, "late viewport outcome cannot replace local Go");
    assert.equal(liveReview.follow.scrollOffset, 1280);
    assert.equal(planWindows.length, pendingBase + 1, "obsolete coalesced viewport cannot retry after local Go");
    assert.deepEqual(settlements, ["retired", "retired"]);
    planWindows.splice(pendingBase);
  }
  liveReview.window = saved.window;
  liveReview.follow = saved.follow;
  sendCursor({ active_item: saved.presentation.activeItem });
  liveTask.review.workPane = saved.pane;
  liveTask.review.executionWindowDirty = saved.dirty;
}

globalThis.planReviewHarness.callbacks.onFollowOverride(liveReview, 1280, 1289);
assert.equal(liveReview.follow.enabled, true, "manual travel within the target viewport preserves Follow");
planWindows.splice(sameTargetWindowBase);

globalThis.planReviewHarness.callbacks.onFollowOverride(liveReview);
sendCursor({});
liveReview.follow.hasTarget = false;
const noActiveAnchorCount = planAnchors.length;
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, true);
await turns();
assert.equal(liveReview.follow.enabled, false, "Enable cannot turn on follow without an active operation");
assert.equal(planAnchors.length, noActiveAnchorCount, "no active operation launches no anchor lookup");
assert.equal(wording(liveReview.follow.message), "No operation is active.");
const settledCursor = "a".repeat(32);
const settledAnchorBase = planAnchors.length;
sendCursor({ phase: "verify", active_item: {item_id: "b".repeat(32), item_type: "operation"},
  last_settled_operation_id: settledCursor });
planWindows.at(-1).resolve(contextExecutionWindow());
await until(() => !liveTask.review.executionWindowRefreshRunning);
const settledWindowBase = planWindows.length;
deferAnchor = true;
globalThis.planReviewHarness.callbacks.onNavigateCurrent(liveReview, false);
await until(() => planAnchors.length === settledAnchorBase + 1);
assert.deepEqual(calls.at(-1), ["plan-operation-anchor", TASK_G, executionSession,
  liveReview.summary.view_revision, settledCursor],
  "Plan navigation retains the last execute operation while verification has its own active item");
planAnchors.at(-1).resolve({disposition: "current", index: 1280});
await until(() => planWindows.length === settledWindowBase + 1);
planWindows.at(-1).resolve(contextExecutionWindow());
await until(() => liveReview.followRead == null);
assert.equal(liveReview.follow.hasTarget, true);
sendCursor({ phase: "verify" });
liveReview.follow.hasTarget = false;
liveReview.follow.anchorKey = null;
liveReview.follow.anchorIndex = null;
liveReview.follow.scrollOffset = null;
planAnchors.splice(settledAnchorBase);
planWindows.splice(settledWindowBase);
deferAnchor = false;
liveReview.summary = followSummaryBefore;

const replacedControlBase = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(liveReview, "resume");
const replacedControlOpenBase = planOpens.length;
const replacedControlWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(liveTask);
await until(() => planOpens.length === replacedControlOpenBase + 1);
planOpens.at(-1).resolve(liveReview.summary);
await until(() => planWindows.length === replacedControlWindowBase + 1);
planWindows.at(-1).resolve(executionWindow(liveReview.summary, 0, 6));
await until(() => liveTask.review.review !== liveReview);
const replacedReview = liveTask.review.review;
assert.equal(replacedReview.pending, "resume", "review replacement retains an in-flight control");
const duplicateControlCount = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(replacedReview, "resume");
assert.equal(executionControls.length, duplicateControlCount, "replacement cannot dispatch a duplicate control");
executionControls[replacedControlBase].resolve({
  code: "not-found", session_id: executionSession, before: "paused",
  after: "paused", detail: "Resume was refused after review replacement.", accepted: false,
});
await until(() => replacedReview.pending === null);
assert.equal(wording(liveTask.attempts.executionControlAttempt.refusal), "Resume was refused after review replacement.");
executionControls.splice(replacedControlBase, 1);
liveReview = replacedReview;

const erroredControlIndex = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(liveReview, "resume");
const erroredOpenBase = planOpens.length;
const erroredWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(liveTask);
await until(() => planOpens.length === erroredOpenBase + 1);
planOpens.at(-1).resolve(liveReview.summary);
await until(() => planWindows.length === erroredWindowBase + 1);
planWindows.at(-1).resolve(executionWindow(liveReview.summary, 0, 6));
const priorErrorReview = liveReview;
await until(() => liveTask.review.review !== priorErrorReview);
liveReview = liveTask.review.review;
assert.equal(liveReview.pending, "resume");
executionControls[erroredControlIndex].reject(new Error("simulated lost control reply"));
await until(() => liveReview.pending === null);
assert.equal(wording(liveTask.attempts.executionControlAttempt.refusal), "Resume refused. Follow live status.",
  "a task error remains a refusal after review replacement");
executionControls.splice(erroredControlIndex, 1);

globalThis.planReviewHarness.callbacks.onControl(liveReview, "resume");
assert.equal(liveReview.pending, "resume", "resume feedback precedes its receipt");
assert.deepEqual(calls.at(-1), ["control-execution", TASK_G, executionSession, "resume"]);
const controlWindowBase = planWindows.length;
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: "running" }));
await until(() => planWindows.length === controlWindowBase + 1);
const pendingControlWindow = planWindows[controlWindowBase];
executionControls[1].resolve({
  code: "accepted", session_id: executionSession, before: "paused",
  after: "pending", detail: "Resume requested; resource admission is pending.", accepted: true,
});
await until(() => liveReview.pending === null);
assert.equal(
  controlState(reviewRenders.at(-1)),
  "running",
  "a late resume receipt cannot regress the observed running state",
);

globalThis.planReviewHarness.callbacks.onControl(liveReview, "pause");
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: "running" }));
executionControls[2].resolve({
  code: "not-found", session_id: executionSession, before: null,
  after: null, detail: "Pause was not accepted.", accepted: false,
});
await until(() => liveReview.pending === null);
assert.equal(controlState(reviewRenders.at(-1)), "running");
assert.equal(wording(reviewRenders.at(-1).attempts.executionControlAttempt.refusal), "Pause was not accepted.");

globalThis.planReviewHarness.callbacks.onControl(liveReview, "pause");
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: "running" }));
executionControls[3].reject(new Error("simulated uncertain control receipt"));
await until(() => liveReview.pending === null);
assert.equal(controlState(reviewRenders.at(-1)), "running");
assert.equal(wording(reviewRenders.at(-1).attempts.executionControlAttempt.refusal), "Pause refused. Follow live status.");

globalThis.planReviewHarness.callbacks.onControl(liveReview, "pause");
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, { lifecycle_state: "pausing" }));
executionControls[4].reject(new Error("simulated late uncertain control receipt"));
await until(() => liveReview.pending === null);
assert.equal(controlState(reviewRenders.at(-1)), "pausing");
assert.equal(liveReview.message, null, "lifecycle wording is projected from the snapshot");

globalThis.planReviewHarness.callbacks.onControl(liveReview, "cancel");
assert.equal(liveReview.pending, "cancel", "cancel feedback precedes its receipt");
assert.deepEqual(calls.at(-1), ["control-execution", TASK_G, executionSession, "cancel"]);
const refusedResult = executionResult({ headline: "refused", filesystem: "refused",
  integrity: "not-run", disposition: "unrun" });
assert.equal(planWindows.length, controlWindowBase + 1, "control updates share one in-flight window read");
executionDrain.acceptUpdate(pageSnapshot(TASK_G, executionSession, {
  session_state: "refused", terminal_result: refusedResult,
  started_at: null, ended_at: "2026-09-23T02:00:00+00:00",
}));
await turns();
assert.equal(taskSessionState(reviewRenders.at(-1)), "refused");
assert.equal(liveTask.snapshot.snapshot.terminal_result, refusedResult,
  "live terminal snapshot precedes retained window capture");
assert.equal(liveTask.snapshot.snapshot.started_at, null);
assert.equal(liveTask.snapshot.snapshot.ended_at, "2026-09-23T02:00:00+00:00");
const terminalMessage = liveReview.message;
assert.match(taskStatusDigest(liveTask).detail, /Execution did not start/, "terminal refusal stays in its task facts");
executionControls[5].resolve({
  code: "accepted", session_id: executionSession, before: "pausing",
  after: "pausing", detail: "Cancel will settle after the pause drain.", accepted: true,
});
await until(() => liveReview.pending === null);
assert.equal(liveReview.message, terminalMessage, "a late control receipt cannot replace terminal status");
assert.equal(
  reviewRenders.at(-1).review.review.summary.selection_state,
  "committed",
  "post-admission refusal retains committed selection and unrun review truth",
);
const releaseWindowBefore = liveReview.window;
const releaseResultBefore = liveTask.snapshot.snapshot.terminal_result;
const retainedSummary = liveReview.summary;
const retiredViewUpdate = planViewUpdates.length;
liveTask.review.reviewSessionId = null;
const releaseOpenBase = planOpens.length;
executionDrain.acceptRelease(TASK_G, executionSession);
await until(() => planOpens.length === releaseOpenBase + 1);
const retainedReload = planOpens.at(-1);
assert.equal(planWindows.length, controlWindowBase + 1, "live execution updates coalesce behind one bounded window read");
assert.equal(planWindows.at(-1), pendingControlWindow, "release retains the in-flight control window");
pendingControlWindow.resolve(executionWindow(retainedSummary, 1280, 7, failedResult));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(liveReview.window, releaseWindowBefore, "reload admission invalidates old refresh before review replacement");
assert.equal(liveTask.snapshot.snapshot.terminal_result, releaseResultBefore);
assert.equal(liveTask.review.reviewLoading, true);

// A user detail read can observe the newly retained revision during reload.
// Its real conflict disposition adds dirty intent after reload admission.
const releaseDetailIndex = executionDetails.length;
globalThis.planReviewHarness.callbacks.onExecutionDetail(liveReview, liveReview.window.rows[0]);
await until(() => executionDetails.length === releaseDetailIndex + 1);
executionDetails[releaseDetailIndex].resolve({
  disposition: "conflict", execution_revision: 7, operation_id: detailRow.operation_id,
  operation: null, automatic_verification: null, evidence: null,
});
await until(() => liveReview.executionDetail === null);
assert.equal(planWindows.length, controlWindowBase + 1, "dirty detail reconciliation cannot compete with reload");
globalThis.planReviewHarness.callbacks.onViewChange(liveReview, { sortColumn: "path" });
assert.equal(planViewUpdates.length, retiredViewUpdate, "sorting waits for the released view");
retainedReload.resolve(retainedSummary);
await until(() => planWindows.length === controlWindowBase + 2);
planWindows.at(-1).resolve({
  ...executionWindow(retainedSummary, 0, 7), disposition: "conflict",
});
await until(() => liveTask.review.reviewLoading === false);
assert.equal(liveTask.review.review, liveReview, "a conflict cannot replace the retained review");
globalThis.planReviewHarness.callbacks.onViewChange(liveReview, { sortColumn: "path" });
assert.equal(readsFor(liveReview).foregroundReaders, 1);
const appliedView = planSummary({
  ...retainedSummary, disposition: "applied", view_revision: 5,
  sort_column: "path", sort_direction: "ascending",
});
planViewUpdates[retiredViewUpdate].resolve(appliedView);
await until(() => planWindows.length === controlWindowBase + 3);
assert.deepEqual(calls.at(-1), ["plan-window", TASK_G, appliedView.view_revision, 0, 256]);
planWindows.at(-1).resolve(executionWindow(appliedView, 0, 7, failedResult));
await until(() => readsFor(liveReview).foregroundReaders === 0);
await until(() => planWindows.length === controlWindowBase + 4);
planWindows.at(-1).resolve(executionWindow(appliedView, 0, 7, failedResult));
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(liveTask.review.executionWindowDirty, false);
assert.equal(liveReview.window.execution.execution_revision, 7);
assert.equal(liveReview.summary, appliedView, "the foreground view response keeps presentation authority");
let postTerminalReview = liveReview;
assert.equal(
  postTerminalReview.window.execution.result,
  failedResult,
  "foreground reconciliation retains terminal execution truth",
);
const activeWindowBase = planWindows.length;
globalThis.planReviewHarness.callbacks.onWindow(postTerminalReview, 256);
await until(() => planWindows.length === activeWindowBase + 1);
assert.equal(readsFor(postTerminalReview).foregroundReaders, 1);
const activeReloadOpenBase = planOpens.length;
globalThis.taskHarness.readPlan(liveTask);
await until(() => planOpens.length === activeReloadOpenBase + 1);
planOpens.at(-1).resolve(postTerminalReview.summary);
await until(() => planWindows.length === activeWindowBase + 2);
planWindows[activeWindowBase + 1].resolve(
  executionWindow(postTerminalReview.summary, 0, 7, failedResult),
);
await until(() => liveTask.review.reviewLoading === false);
assert.equal(liveTask.review.review, postTerminalReview,
  "reload admission cannot retire a foreground window already in progress");
planWindows[activeWindowBase].resolve(
  executionWindow(postTerminalReview.summary, 256, 7, failedResult),
);
await until(() => readsFor(postTerminalReview).foregroundReaders === 0);
await until(() => planWindows.length === activeWindowBase + 3);
planWindows[activeWindowBase + 2].resolve(
  executionWindow(postTerminalReview.summary, 256, 7, failedResult),
);
await until(() => !liveTask.review.executionWindowRefreshRunning);
assert.equal(postTerminalReview.window.offset, 256,
  "the acquired window remains authoritative through deferred execution reconciliation");
// A reload rejection is classified after foreground work has fully settled.
// A current one reports once and rereads no window (A13c step 6); retired
// navigation remains silent.
for (const retired of [false, true]) {
  const readsBefore = planWindows.length;
  const opensBefore = planOpens.length;
  globalThis.taskHarness.readPlan(liveTask);
  await until(() => planOpens.length === opensBefore + 1);
  globalThis.planReviewHarness.callbacks.onWindow(postTerminalReview, 512);
  planWindows[readsBefore].resolve(executionWindow(postTerminalReview.summary, 512, 7, failedResult));
  await until(() => readsFor(postTerminalReview).foregroundReaders === 0);
  if (retired) settingsButton().click();
  const feedback = postTerminalReview.message;
  const error = liveTask.causes.error;
  planOpens[opensBefore].reject(new Error("reload failed after foreground settlement"));
  await until(() => !liveTask.review.reviewLoading);
  assert.equal(liveTask.review.review, postTerminalReview);
  assert.equal(postTerminalReview.message, feedback);
  if (retired) {
    assert.equal(liveTask.causes.error, error, "obsolete reload failure cannot claim task failure");
    await turns();
    assert.equal(planWindows.length, readsBefore + 1, "retired reload failure cannot revive captured demand");
    planCard().click();
    // U10: the return retries the failure the first pass stored, once.
    await until(() => planOpens.length === opensBefore + 2);
    planOpens.at(-1).resolve(postTerminalReview.summary);
    await until(() => planWindows.length === readsBefore + 2);
    planWindows.at(-1).resolve(executionWindow(postTerminalReview.summary, 0, 7, failedResult));
    await until(() => !liveTask.review.reviewLoading);
    assert.equal(liveTask.review.review.reload, null, "the retried read clears Reload view");
    postTerminalReview = liveTask.review.review;
    await turns();
    assert.equal(planOpens.length, opensBefore + 2);
  } else {
    assert.equal(postTerminalReview.reload?.message?.code, "view_unavailable", "a current reload failure reports");
    // U9: Reload view is the one message; no plan_unavailable beside the retained review.
    assert.equal(liveTask.causes.error, error, "a reload failure beside a shown review adds no task error");
    await turns();
    assert.equal(planWindows.length, readsBefore + 1, "a failed reload marks no window for a reread");
  }
}

const againOpens = planOpens.length;
const againWindows = planWindows.length;
probe.pages.plan.onReloadPlan(liveTask);
await until(() => planOpens.length === againOpens + 1);
globalThis.planReviewHarness.callbacks.onPlanAgain(postTerminalReview);
await until(() => planAgainStarts.length === 1);
assert.deepEqual(calls.at(-1), ["plan-again", TASK_G, null, null]);
let againChecks = 0;
planAgainStarts[0].notify({ canCheck: true, checking: false, check: async () => { againChecks++; } });
planOpens.at(-1).resolve(postTerminalReview.summary);
await until(() => planWindows.length === againWindows + 1);
planWindows.at(-1).resolve(executionWindow(postTerminalReview.summary, 0, 7, failedResult));
await until(() => liveTask.review.review !== postTerminalReview);
postTerminalReview = liveTask.review.review;
assert.equal(postTerminalReview.pending, "plan-again", "Reload keeps the original Check action");
globalThis.planReviewHarness.callbacks.onPlanAgain(postTerminalReview);
await until(() => againChecks === 1);
assert.equal(planAgainStarts.length, 1);
planAgainStarts[0].reject(new Error("simulated Plan-again refusal"));
await until(() => postTerminalReview.pending === null);
await draftAndBack(liveTask, postTerminalReview, "a finished run and its committed selection", 1);
postTerminalReview = liveTask.review.review;
const retainedExecution = {
  task_id: TASK_G, task_kind: "sync-plan", session_kind: "sync-execution", session_id: executionSession,
  session_state: "refused", session_released: true, execution_session_id: executionSession,
  plan_request_id: frozenRequestId, request_id: executionSession,
};
{
  // Only the host's two fixed full-rail refusals show their texts;
  // task_unavailable keeps the generic texts at every task count.
  const { BridgeCommandError } = await import(bridgeUrl);
  const full = "The last of 128 task slots is kept for replacing a task. Close a finished task, then try again.";
  const every = "All 128 task slots are in use, including the one kept for replacing a task. Close two finished tasks, then try again.";
  const generic = "A task could not be created. Close an unused task or wait, then try again.";
  const refuseCreate = async (code, message) => {
    const base = creates.length;
    createButton().click();
    await until(() => creates.length === base + 1);
    creates[base].reject(new BridgeCommandError(code, message));
    await turns();
    return status.textContent;
  };
  const refusePlanAgain = async (code, message) => {
    const base = planAgainStarts.length;
    globalThis.planReviewHarness.callbacks.onPlanAgain(postTerminalReview);
    await until(() => planAgainStarts.length === base + 1);
    planAgainStarts[base].reject(new BridgeCommandError(code, message));
    await until(() => postTerminalReview.pending === null);
    return wording(postTerminalReview.message);
  };
  // Hold the failed task's setup re-read so its refusal text is still on the form.
  const setupBase = setupReads.length;
  globalThis.taskHarness.deferTaskGSetup = true;
  const adopted = [];
  for (const filled of [false, true]) {
    if (filled) {
      for (let index = 0; index < 126; index += 1) {
        adopted.push(`task-${index.toString(16).padStart(32, "0")}`);
      }
      await showListed(retainedExecution, ...adopted.map(blankTask));
      assert.equal(taskButtons().length, 128);
    }
    const unavailable = "That desktop task is no longer available.";
    assert.equal(await refuseCreate("task_unavailable", unavailable), generic, `task_unavailable, filled=${filled}`);
    assert.match(await refusePlanAgain("task_unavailable", unavailable), /could not be started/);
    for (const [code, text] of [["task_capacity", every], ["task_slot_reserved", full]]) {
      assert.equal(await refuseCreate(code, text), text, `${code}, filled=${filled}`);
      assert.equal(await refusePlanAgain(code, text), text);
    }
  }
  // One state owns the full-rail fact. The host status and Plan again's form
  // and review message show it while it holds; once a close completes they
  // stop claiming it, and a refusal that lands after a close shows the lasting
  // text. The host never replaces another status.
  const planAgainRefused = "That task could not be started. Review the setup and try again.";
  const planAgainTexts = () => [postTerminalReview.message, liveTask.attempts.start.form?.actionMessage].map((value) => wording(value));
  const beginClose = async () => {
    const closing = adopted.shift();
    const base = closes.length;
    probe.close(closing);
    await until(() => closes.length === base + 1);
    return () => closes[base].resolve({ task_id: closing, session_id: null, disposition: "closed" });
  };
  assert.equal(await refuseCreate("task_slot_reserved", full), full);
  assert.equal(await refusePlanAgain("task_slot_reserved", full), full);
  assert.deepEqual(planAgainTexts(), [full, full]);
  let completeClose = await beginClose();
  assert.equal(status.textContent, full, "the text stays until the task is gone");
  assert.deepEqual(planAgainTexts(), [full, full]);
  completeClose();
  await until(() => status.textContent !== full);
  assert.equal(status.hidden, true);
  assert.deepEqual(planAgainTexts(), [planAgainRefused, planAgainRefused],
    "Plan again's message stops claiming the rail is full once a slot frees");
  // A refusal that lands after a close completed since its request went out
  // is stale: it shows the lasting text and leaves the state clear.
  const lateCreate = creates.length;
  createButton().click();
  await until(() => creates.length === lateCreate + 1);
  completeClose = await beginClose();
  completeClose();
  await turns();
  creates[lateCreate].reject(new BridgeCommandError("task_slot_reserved", full));
  await turns();
  assert.equal(status.textContent, generic, "a late create refusal shows generic text");
  const latePlanAgain = planAgainStarts.length;
  globalThis.planReviewHarness.callbacks.onPlanAgain(postTerminalReview);
  await until(() => planAgainStarts.length === latePlanAgain + 1);
  completeClose = await beginClose();
  completeClose();
  await turns();
  planAgainStarts[latePlanAgain].reject(new BridgeCommandError("task_slot_reserved", full));
  await until(() => postTerminalReview.pending === null);
  assert.deepEqual(planAgainTexts(), [planAgainRefused, planAgainRefused],
    "a late Plan again refusal shows the lasting text");
  // Another status that replaced the notice stays when a slot frees.
  assert.equal(await refuseCreate("task_slot_reserved", full), full);
  assert.equal(await refuseCreate("task_unavailable", "x"), generic);
  completeClose = await beginClose();
  completeClose();
  await turns();
  assert.equal(status.textContent, generic);
  // A status that replaced the notice without freeing a slot stays when a slot frees later.
  assert.equal(await refuseCreate("task_slot_reserved", full), full);
  const delayedCreate = creates.length;
  createButton().click();
  await until(() => creates.length === delayedCreate + 1);
  creates[delayedCreate].notify({ state: "submitting", canCheck: false, message: cause("outcome_delayed") });
  assert.equal(status.textContent, wording(cause("outcome_delayed")));
  completeClose = await beginClose();
  completeClose();
  await turns();
  assert.equal(status.textContent, wording(cause("outcome_delayed")), "a freed slot leaves the replacing status");
  creates[delayedCreate].reject(new BridgeCommandError("task_unavailable", "x"));
  await turns();
  assert.equal(status.textContent, generic);
  // A successful create clears the state; the notice stays while it is out.
  assert.equal(await refuseCreate("task_slot_reserved", full), full);
  assert.equal(await refusePlanAgain("task_slot_reserved", full), full);
  const successBase = creates.length;
  createButton().click();
  await until(() => creates.length === successBase + 1);
  assert.equal(status.textContent, full, "the fact holds until the create succeeds");
  creates[successBase].resolve({ task_id: `task-${"9".repeat(32)}` });
  await turns();
  assert.equal(status.hidden, true);
  assert.deepEqual(planAgainTexts(), [planAgainRefused, planAgainRefused]);
  assert.equal(await refuseCreate("task_unavailable", "x"), generic);
  globalThis.taskHarness.deferTaskGSetup = false;
  for (const read of setupReads.slice(setupBase)) read.resolve(read.result);
  await showListed(retainedExecution);
  await turns();
}

// M2-B4: every navigation write is a move through navigation.js, so the
// task-list fallback and a create completed from Settings each renew the view
// token. The fallback is automatic, not the user's move: a create it overtook
// still opens its task.
{
  const create = async (taskId) => {
    const base = creates.length;
    createButton().click();
    await until(() => creates.length === base + 1);
    if (taskId !== undefined) {
      const previous = status.textContent;
      status.textContent = "Packaged popup gate passed";
      creates[base].notify({state:"settled", canCheck:false, message:null});
      assert.equal(status.textContent, "Packaged popup gate passed", "a quick Create owns no delay notice");
      status.textContent = previous;
      creates[base].resolve({ task_id: taskId });
      await until(() => probe.task(taskId));
      await turns();
    }
    return creates[base];
  };
  const currentCard = () => taskButtons().find((button) => button.ariaCurrent === "page")?.dataset.taskLabel;
  const [fallbackId, droppedId, lateId, settingsId, retryId] = ["b1", "b2", "b3", "b4", "b5"].map((pair) => `task-${pair.repeat(16)}`);
  const initialLists = lists.length;
  await create(fallbackId);
  await create(droppedId);
  assert.equal(lists.length, initialLists, "uncontested Create opens immediately without a list");
  const fallbackLabel = taskButtons()[1].dataset.taskLabel;
  const enumeration = await requestList();
  const overtaken = await create();
  const beforeFallback = globalThis.taskHarness.viewToken();
  enumeration.resolve({ tasks: [bystander, retainedExecution, blankTask(fallbackId)] });
  await until(() => !probe.task(droppedId));
  await turns();
  assert.equal(currentCard(), fallbackLabel, "a dropped selection falls back to the newest task");
  assert.notEqual(globalThis.taskHarness.viewToken(), beforeFallback, "the task-list fallback selection renews the view token");
  const retained = [bystander, retainedExecution, blankTask(fallbackId), blankTask(lateId)];
  overtaken.resolve({ task_id: lateId });
  await until(() => lists.length === initialLists + 2, "omission requires a fresh list before adopting Create");
  assert.equal(probe.task(lateId), undefined);
  lists.at(-1).resolve({ tasks: retained });
  await until(() => probe.task(lateId));
  await turns();
  assert.equal(currentCard(), taskButtons()[0].dataset.taskLabel,
    "a create overtaken only by the fallback still opens its task");
  settingsButton().click();
  const fromSettings = await create();
  const beforeCreate = globalThis.taskHarness.viewToken();
  fromSettings.resolve({ task_id: settingsId });
  await until(() => probe.task(settingsId));
  await turns();
  assert.equal(settingsButton().ariaCurrent, "false", "a create completed from Settings opens its task");
  assert.equal(currentCard(), taskButtons()[0].dataset.taskLabel);
  assert.notEqual(globalThis.taskHarness.viewToken(), beforeCreate, "a create completed from Settings renews the view token");

  // A confirmed Create after an unrelated Close can need a list. Failure
  // leaves a list action, without a second Create or a deferred page switch.
  const selected = currentCard();
  const pending = await create();
  const closeBase = closes.length;
  walk(app).find(element => element.ariaLabel === `Close ${fallbackLabel}`).click();
  await until(() => closes.length === closeBase + 1);
  closes.at(-1).resolve({ task_id: fallbackId, session_id: null, disposition: "closed" });
  await until(() => !probe.task(fallbackId));
  const listBase = lists.length;
  const callBase = calls.length;
  pending.notify({ state:"unavailable", canCheck:true, message:cause("outcome_unavailable") });
  assert.equal(status.hidden, false);
  pending.notify({ state:"settled", canCheck:false, message:null });
  pending.resolve({ task_id: retryId });
  await until(() => lists.length === listBase + 1);
  lists.at(-1).reject(new Error("task list unavailable"));
  await turns();
  assert.equal(probe.task(retryId), undefined);
  const guidance = byText("Task created. Could not confirm whether it is still open.");
  assert.ok(guidance);
  assert.equal(status.hidden, true, "settled Create clears uncertainty before membership retry");
  const retry = walk(app).find(element => element.classList.values.has("nami-task-rail__retry-list"));
  assert.equal(retry.textContent, "Retry task list");
  assert.equal(retry.hidden, false);
  assert.equal(retry.disabled, false);
  retry.click();
  await until(() => lists.length === listBase + 2);
  assert.equal(retry.disabled, true);
  assert.deepEqual(calls.slice(callBase), [["list"], ["list"]], "confirmation and retry only read membership");
  const staleRetry = lists.at(-1);
  void globalThis.taskHarness.refreshTasks();
  await until(() => lists.length === listBase + 3);
  lists.at(-1).resolve({ tasks: [bystander, retainedExecution, ...[lateId, settingsId, retryId].map(blankTask)] });
  await until(() => retry.hidden);
  staleRetry.reject(new Error("late list failure"));
  await turns();
  assert.ok(taskButton(probe.task(retryId).label));
  assert.equal(currentCard(), selected, "list retry does not replay Create navigation");
  assert.equal(retry.hidden, true);
  assert.equal(guidance.textContent, "");

  // The selected task closes while its replacement blank task is being created.
  // Either reply order leaves the new task selected, even after a membership check.
  let closing = settingsId;
  for (const closeFirst of [true, false]) {
    const created = `task-${(closeFirst ? "b6" : "b7").repeat(16)}`;
    const next = await create();
    const sent = closes.length;
    probe.close(closing);
    await until(() => closes.length === sent + 1);
    const finishClose = async () => {
      closes.at(-1).resolve({ task_id: closing, session_id: null, disposition: "closed" });
      await until(() => !probe.task(closing));
    };
    if (closeFirst) await finishClose();
    const before = lists.length;
    next.resolve({ task_id: created });
    if (closeFirst) {
      await until(() => lists.length === before + 1);
      lists.at(-1).resolve({ tasks: [bystander, retainedExecution, ...[lateId, retryId, created].map(blankTask)] });
    }
    await until(() => probe.task(created));
    await turns();
    if (!closeFirst) await finishClose();
    assert.equal(currentCard(), probe.task(created).label, "Close does not count as navigation away from Create");
    closing = created;
  }
  await showListed(retainedExecution);
  await turns();
}

const searchReturnBase = planWindows.length;
probe.select(TASK_G);
planOpens.at(-1).resolve(postTerminalReview.summary);
await until(() => planWindows.length === searchReturnBase + 1);
planWindows.at(-1).resolve(executionWindow(postTerminalReview.summary, 0, 7, failedResult));
await until(() => !liveTask.review.reviewLoading);
postTerminalReview = liveTask.review.review;
const searchUpdateBase = planViewUpdates.length;
const searchWindowBase = planWindows.length;
globalThis.planReviewHarness.callbacks.onViewChange(postTerminalReview, { searchQuery: "a" });
assert.equal(postTerminalReview.pending, "view");
globalThis.planReviewHarness.callbacks.onViewChange(postTerminalReview, { searchQuery: "ab" });
globalThis.planReviewHarness.callbacks.onViewChange(postTerminalReview, { searchQuery: "abc" });
assert.equal(planViewUpdates.length, searchUpdateBase + 1, "typing during a slow refresh does not overlap requests");
const firstSearch = planSummary({
  ...retainedSummary, disposition: "applied", view_revision: 5, search_query: "a",
});
planViewUpdates[searchUpdateBase].resolve(firstSearch);
await until(() => planWindows.length === searchWindowBase + 1);
planWindows.at(-1).resolve(planWindow(firstSearch));
await until(() => planViewUpdates.length === searchUpdateBase + 2);
assert.deepEqual(calls.at(-1), ["update-plan", TASK_G, 5, {
  searchQuery: "abc", filters: [], sortColumn: "size", sortDirection: "ascending",
  collapseNodeId: null, collapsed: null,
}], "only the latest queued query follows the completed refresh");
const finalSearch = planSummary({
  ...retainedSummary, disposition: "applied", view_revision: 6, search_query: "abc",
});
planViewUpdates[searchUpdateBase + 1].resolve(finalSearch);
await until(() => planWindows.length === searchWindowBase + 2);
planWindows.at(-1).resolve(planWindow(finalSearch));
await until(() => postTerminalReview.pending === null);
assert.equal(postTerminalReview.summary.search_query, "abc");

const retainedBeforeCapacityRefusal = taskButtons();
const createBase = creates.length;
createButton().click();
await until(() => creates.length === createBase + 1);
creates[createBase].reject(new Error("simulated task capacity refusal"));
await turns();
assert.equal(
  status.textContent,
  "A task could not be created. Close an unused task or wait, then try again.",
);
assertSameNodes(
  taskButtons(),
  retainedBeforeCapacityRefusal,
  "task creation refusal must retain every existing task card",
);

const stoppedTaskId = `task-${"8".repeat(32)}`;
const stoppedSessionId = "8".repeat(32);
const stoppedOpenBase = planOpens.length;
const stoppedWindowBase = planWindows.length;
const stoppedTask = await showListed({
  task_id: stoppedTaskId, session_id: stoppedSessionId,
  session_state: "active", session_released: false,
  task_kind: "sync-plan", request_id: "a".repeat(32),
  plan_request_id: "a".repeat(32), session_kind: "sync-execution",
});
await turns();
assert.equal(planOpens.length, stoppedOpenBase, "adoption reads no review for an unselected task");
probe.select(stoppedTask.id);
await until(() => planOpens.length === stoppedOpenBase + 1);
const stoppedSummary = planSummary({
  task_id: stoppedTaskId, selection_state: "committed",
  execution: { ...committedReview.execution, session_id: stoppedSessionId },
});
planOpens.at(-1).resolve(stoppedSummary);
await until(() => planWindows.length === stoppedWindowBase + 1);
planWindows.at(-1).resolve(planWindow(stoppedSummary));
await until(() => stoppedTask.review.review !== null);
const oldStoppedReview = stoppedTask.review.review;
const acceptedControlIndex = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(oldStoppedReview, "pause");
const acceptedOpenBase = planOpens.length;
const acceptedWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(stoppedTask);
await until(() => planOpens.length === acceptedOpenBase + 1);
planOpens.at(-1).resolve(oldStoppedReview.summary);
await until(() => planWindows.length === acceptedWindowBase + 1);
planWindows.at(-1).resolve(planWindow(oldStoppedReview.summary));
await until(() => stoppedTask.review.review !== oldStoppedReview);
const stoppedReview = stoppedTask.review.review;
assert.equal(stoppedReview.pending, "pause");
executionControls[acceptedControlIndex].resolve({
  code: "accepted", session_id: stoppedSessionId, before: "running",
  after: "pausing", detail: "Pause requested.", accepted: true,
});
await until(() => stoppedReview.pending === null);
assert.equal(stoppedTask.attempts.executionControlAttempt.accepted, true, "accepted control survives review replacement");
assert.equal(controlState(stoppedTask), "running",
  "the receipt leaves control state with the last snapshot");
const stoppedDrain = drains.get(stoppedTaskId);
assert.ok(stoppedDrain);
stoppedDrain.acceptRefusal(new (await import(bridgeUrl)).TerminalPresentationError());
assert.equal(stoppedTask.attempts.drain.drainUnavailable, false,
  "terminal presentation retry does not stop the live drain");
const controlCallsBeforeStop = calls.filter(([name]) => name === "control-execution").length;
let stoppedRecoveryCalls = 0;
stoppedDrain.acceptRefusal(new Error("lost updates"), () => {
  stoppedRecoveryCalls += 1;
  return true;
});
assert.equal(stoppedTask.attempts.drain.drainUnavailable, true);
assert.match(taskStatusDigest(stoppedTask).detail, /Retry updates/);
globalThis.planReviewHarness.callbacks.onControl(stoppedReview, "pause");
assert.equal(calls.filter(([name]) => name === "control-execution").length,
  controlCallsBeforeStop, "stopped drain never dispatches a control");
assert.doesNotMatch(taskStatusDigest(stoppedTask).detail, /uncertain/);
const stoppedRefreshOpenBase = planOpens.length;
const stoppedRefreshWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(stoppedTask);
await until(() => planOpens.length === stoppedRefreshOpenBase + 1);
planOpens.at(-1).resolve(stoppedReview.summary);
await until(() => planWindows.length === stoppedRefreshWindowBase + 1);
planWindows.at(-1).resolve(planWindow(stoppedReview.summary));
await until(() => stoppedTask.review.review !== stoppedReview);
assert.match(wording(stoppedTask.causes.error), /Retry updates/, "review refresh retains stopped-update guidance on the task card");
assert.equal(stoppedTask.review.review.message, stoppedReview.message);
globalThis.planReviewHarness.callbacks.onControl(stoppedTask.review.review, "cancel");
assert.equal(calls.filter(([name]) => name === "control-execution").length,
  controlCallsBeforeStop, "refreshed stopped review cannot dispatch a control");
const stoppedRetryButton = walk(app).find((element) =>
  element.ariaLabel === `Retry updates for ${stoppedTask.label}`);
assert.ok(stoppedRetryButton);
assert.equal(typeof stoppedTask.attempts.drain.recoveryRetry, "function");
assert.equal(stoppedTask.attempts.drain.recoverySessionId, stoppedTask.snapshot.sessionId);
assert.equal(closeRecovery(stoppedTask), null);
assert.equal(stoppedRetryButton.disabled, false);
stoppedRetryButton.click();
assert.equal(stoppedRecoveryCalls, 1);
assert.equal(stoppedTask.attempts.drain.drainUnavailable, true,
  "retry intent alone cannot restore control authority");
stoppedDrain.acceptRecovered(stoppedTaskId, stoppedSessionId);
assert.equal(stoppedTask.attempts.drain.drainUnavailable, false);
assert.equal(stoppedTask.attempts.drain.recoveryRetry, null);
assert.equal(stoppedTask.attempts.executionControlAttempt.accepted, true, "recovery preserves accepted control facts");
const recoveredOpenBase = planOpens.length;
const recoveredWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(stoppedTask);
await until(() => planOpens.length === recoveredOpenBase + 1);
planOpens.at(-1).resolve(stoppedTask.review.review.summary);
await until(() => planWindows.length === recoveredWindowBase + 1);
planWindows.at(-1).resolve(planWindow(stoppedTask.review.review.summary));
await until(() => !stoppedTask.review.reviewLoading);
const uncertainCloseIndex = closes.length;
walk(app).find((element) => element.ariaLabel === `Close ${stoppedTask.label}`).click();
await until(() => closes.length === uncertainCloseIndex + 1);
stoppedDrain.acceptRefusal(new Error("lost observation before Close receipt"), () => true);
assert.doesNotMatch(taskStatusDigest(stoppedTask).detail, /Retry updates/);
assert.match(taskStatusDigest(stoppedTask).detail, /Canceling and closing/);
assert.equal(walk(app).find((element) =>
  element.ariaLabel === `Retry updates for ${stoppedTask.label}`).hidden, true,
  "healthy pending Close retains its observation fence before the receipt");
let closeOutcomeChecks = 0;
const checkExactClose = () => {
  closeOutcomeChecks += 1;
  return Promise.resolve(null);
};
closes.at(-1).notify({ state: "unavailable", canCheck: true,
  message: EXECUTION_CHECK_SENTINEL, check: checkExactClose });
await until(() => closeRecovery(stoppedTask)?.canCheck === true);
assert.equal(walk(app).find((element) =>
  element.ariaLabel === `Retry updates for ${stoppedTask.label}`).hidden, true,
  "uncertain Close fences observation retry");
stoppedDrain.acceptRefusal(new Error("lost observation during uncertain Close"), () => true);
assert.equal(stoppedTask.attempts.drain.drainUnavailable, true);
assert.match(taskStatusDigest(stoppedTask).detail, /Use Close to check outcome/);
assert.doesNotMatch(taskStatusDigest(stoppedTask).detail, /Retry updates/,
  "Close recovery keeps priority over the hidden update-retry action");
walk(app).find((element) => element.ariaLabel === `Check Close outcome for ${stoppedTask.label}`).click();
await until(() => closeOutcomeChecks === 1);
assert.equal(closes.length, uncertainCloseIndex + 1, "Check does not resubmit Close");
closes.at(-1).resolve({ task_id: stoppedTaskId, session_id: stoppedSessionId, disposition: "closed" });
await turns();
assert.ok(taskButton(stoppedTask.label) === undefined);

const earlyStoppedTaskId = `task-${"9".repeat(32)}`;
const earlyStoppedSessionId = "9".repeat(32);
const earlyStoppedOpenBase = planOpens.length;
const earlyStoppedWindowBase = planWindows.length;
const earlyStoppedTask = await showListed({
  task_id: earlyStoppedTaskId, session_id: earlyStoppedSessionId,
  session_state: "active", session_released: false,
  task_kind: "sync-plan", request_id: "a".repeat(32),
  plan_request_id: "a".repeat(32), session_kind: "sync-execution",
});
probe.select(earlyStoppedTaskId);
await until(() => planOpens.length === earlyStoppedOpenBase + 1);
assert.equal(taskExecutionExists(earlyStoppedTask), true,
  "a re-listed execution session is started before its committed review loads");
const earlyStoppedDrain = drains.get(earlyStoppedTaskId);
earlyStoppedDrain.acceptRefusal(new Error("lost updates"), () => true);
assert.equal(earlyStoppedTask.attempts.drain.drainUnavailable, true,
  "an active drain refusal is retained before execution review loads");
assert.match(wording(earlyStoppedTask.causes.error), /Retry updates/);
const earlyStoppedSummary = planSummary({
  task_id: earlyStoppedTaskId, selection_state: "committed",
  execution: { ...committedReview.execution, session_id: earlyStoppedSessionId },
});
planOpens.at(-1).resolve(earlyStoppedSummary);
await until(() => planWindows.length === earlyStoppedWindowBase + 1);
planWindows.at(-1).resolve(planWindow(earlyStoppedSummary));
await until(() => earlyStoppedTask.review.review !== null);
assert.equal(taskExecutionExists(earlyStoppedTask), true);
assert.match(wording(earlyStoppedTask.causes.error), /Retry updates/);
assert.equal(earlyStoppedTask.review.review.message, null);
const controlCallsBeforeEarlyStop = calls.filter(([name]) => name === "control-execution").length;
globalThis.planReviewHarness.callbacks.onControl(earlyStoppedTask.review.review, "pause");
assert.equal(calls.filter(([name]) => name === "control-execution").length,
  controlCallsBeforeEarlyStop,
  "early drain refusal prevents control dispatch after committed review loads");
const failedCloseIndex = closes.length;
walk(app).find((element) => element.ariaLabel === `Close ${earlyStoppedTask.label}`).click();
await until(() => closes.length === failedCloseIndex + 1);
closes.at(-1).reject(new Error("temporary close failure"));
await until(() => closeFailed(earlyStoppedTask));
const independentCloseError = earlyStoppedTask.causes.error;
assert.equal(wording(independentCloseError), "Close was refused. Retry close.");
walk(app).find((element) =>
  element.ariaLabel === `Retry updates for ${earlyStoppedTask.label}`).click();
earlyStoppedDrain.acceptRecovered(earlyStoppedTaskId, earlyStoppedSessionId);
assert.equal(earlyStoppedTask.causes.error, independentCloseError,
  "observation recovery cannot erase a later Close failure");
earlyStoppedDrain.acceptRefusal(new Error("updates stopped again"), () => true);
assert.equal(earlyStoppedTask.causes.error, independentCloseError,
  "another drain refusal cannot replace Close feedback");
const pendingCloseIndex = closes.length;
walk(app).find((element) =>
  element.ariaLabel === `Retry close for ${earlyStoppedTask.label}`).click();
await until(() => closes.length === pendingCloseIndex + 1);
closes.at(-1).resolve({
  task_id: earlyStoppedTaskId, session_id: earlyStoppedSessionId, disposition: "pending",
});
await turns();
assert.equal(closePending(earlyStoppedTask), true);
const pendingRetry = walk(app).find((element) =>
  element.ariaLabel === `Retry updates for ${earlyStoppedTask.label}`);
assert.ok(pendingRetry && !pendingRetry.disabled && !pendingRetry.hidden,
  "pending Close leaves the task-level recovery action available");
pendingRetry.click();
earlyStoppedDrain.acceptRecovered(earlyStoppedTaskId, earlyStoppedSessionId);
assert.equal(closePending(earlyStoppedTask), true,
  "empty recovery alone cannot claim terminal Close");
earlyStoppedDrain.acceptUpdate(pageSnapshot(earlyStoppedTaskId, earlyStoppedSessionId, { session_state: "canceled" }));
earlyStoppedDrain.acceptRelease(earlyStoppedTaskId, earlyStoppedSessionId);
await until(() => closes.length === pendingCloseIndex + 2);
closes.at(-1).resolve({
  task_id: earlyStoppedTaskId, session_id: earlyStoppedSessionId, disposition: "closed",
});
await turns();
assert.ok(taskButton(earlyStoppedTask.label) === undefined);

const replacedSessionTaskId = `task-${"6".repeat(32)}`;
const replacedSessionId = "6".repeat(32);
const replacementSessionId = "4".repeat(32);
const replacedSessionOpenBase = planOpens.length;
const replacedSessionWindowBase = planWindows.length;
const replacedSessionTask = await showListed({
  task_id: replacedSessionTaskId, session_id: replacedSessionId,
  session_state: "active", session_released: false,
  task_kind: "sync-plan", request_id: "a".repeat(32),
  plan_request_id: "a".repeat(32), session_kind: "sync-execution",
});
probe.select(replacedSessionTaskId);
await until(() => planOpens.length === replacedSessionOpenBase + 1);
const replacedSessionSummary = planSummary({
  task_id: replacedSessionTaskId, selection_state: "committed",
  execution: { ...committedReview.execution, session_id: replacedSessionId },
});
planOpens.at(-1).resolve(replacedSessionSummary);
await until(() => planWindows.length === replacedSessionWindowBase + 1);
planWindows.at(-1).resolve(planWindow(replacedSessionSummary));
await until(() => replacedSessionTask.review.review !== null);
const oldSessionReview = replacedSessionTask.review.review;
const staleControlIndex = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(oldSessionReview, "cancel");
assert.equal(oldSessionReview.pending, "cancel");
const replacementOpenBase = planOpens.length;
const replacementWindowBase = planWindows.length;
await showListed({
  task_id: replacedSessionTaskId, session_id: replacementSessionId,
  session_state: "active", session_released: false,
  task_kind: "sync-plan", request_id: "a".repeat(32),
  plan_request_id: "a".repeat(32), session_kind: "sync-execution",
});
const beforeStaleReviewControl = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(oldSessionReview, "pause");
assert.equal(executionControls.length, beforeStaleReviewControl,
  "an old review cannot control a replacement session while it loads");
await until(() => planOpens.length === replacementOpenBase + 1);
const replacementSummary = planSummary({
  task_id: replacedSessionTaskId, selection_state: "committed",
  execution: { ...committedReview.execution, session_id: replacementSessionId },
});
planOpens.at(-1).resolve(replacementSummary);
await until(() => planWindows.length === replacementWindowBase + 1);
planWindows.at(-1).resolve(planWindow(replacementSummary));
await until(() => replacedSessionTask.review.review !== oldSessionReview);
const newSessionReview = replacedSessionTask.review.review;
assert.equal(newSessionReview.pending, null);
const newSessionMessage = newSessionReview.message;
executionControls[staleControlIndex].resolve({
  code: "not-found", session_id: replacedSessionId,
  before: "running", after: "running", detail: "Stale control refusal.", accepted: false,
});
await turns();
assert.equal(newSessionReview.message, newSessionMessage,
  "a prior session's control reply cannot overwrite replacement review feedback");
assert.equal(controlState(replacedSessionTask), "running");

const unknownReviewTaskId = `task-${"3".repeat(32)}`;
const unknownReviewSessionId = "3".repeat(32);
const unknownOpenBase = planOpens.length;
const unknownWindowBase = planWindows.length;
// A Plan session, not a running execution: an execution session now commits the selection.
const unknownReviewTask = await showListed({
  task_id: unknownReviewTaskId, session_id: unknownReviewSessionId,
  session_state: "completed", session_released: true,
  task_kind: "sync-plan", request_id: "a".repeat(32),
  plan_request_id: "a".repeat(32), session_kind: "sync-plan",
});
probe.select(unknownReviewTaskId);
await until(() => planOpens.length === unknownOpenBase + 1);
const unknownSummary = planSummary({
  task_id: unknownReviewTaskId, preflight_ready: true, preflight_refusal_count: 0, warning_count: 0,
});
planOpens.at(-1).resolve(unknownSummary);
await until(() => planWindows.length === unknownWindowBase + 1);
planWindows.at(-1).resolve(planWindow(unknownSummary));
await until(() => unknownReviewTask.review.review !== null);
for (const [disposition, notice, state] of [
  ["noop", null, "reviewing"], ["conflict", "selection_changed_elsewhere", "reviewing"],
  ["in-flight", "selection_committed", "committing"],
  ["in-flight", "selection_committed", "reviewing"],
]) {
  const review = unknownReviewTask.review.review;
  const sent = planSelections.length;
  probe.pages.plan.onScopeSelect(review, true);
  await until(() => planSelections.length === sent + 1);
  probe.select(TASK_B);
  const windows = planWindows.length;
  const returned = { ...unknownSummary, selection_state: state,
    selection_revision: disposition === "conflict" ? 1 : 0 };
  planSelections.at(-1).resolve({ ...returned, disposition,
    selection_state: disposition === "in-flight" ? "committing" : state });
  await until(() => unknownReviewTask.attempts.planSelection === null);
  assert.equal(planWindows.length, windows, "a hidden selection does not load rows");
  const opens = planOpens.length;
  probe.select(unknownReviewTask.id);
  await until(() => planOpens.length === opens + 1);
  planOpens.at(-1).resolve(returned);
  if (state !== "reviewing" || disposition === "conflict") {
    await until(() => planWindows.length === windows + 1);
    planWindows.at(-1).resolve(planWindow(returned));
  }
  await until(() => unknownReviewTask.review.review.summary === returned);
  assert.equal(unknownReviewTask.review.review.message?.code ?? null, notice, disposition);
  unknownReviewTask.review.review.summary = unknownSummary;
}
for (const gesture of ["onScopeSelect", "onHighlightedSelect", "onSelect"]) {
  const review = unknownReviewTask.review.review;
  const sent = planSelections.length;
  if (gesture === "onHighlightedSelect") {
    const node = review.window.rows[0].node_id;
    review.summary = {...review.summary, highlight_revision: 1, highlighted_count: 1,
      highlight_anchor_node_id: node, highlight_focus_node_id: node, highlight_focus_visible_index: 0};
    review.window = planWindow(review.summary);
    review.window.rows[0].highlighted = true;
    review.localNodeId = node;
    review.stagedRevision = review.summary.highlight_revision;
  }
  if (gesture === "onSelect") probe.pages.plan.onSelect(review, review.window.rows[0], true);
  else probe.pages.plan[gesture](review, true);
  await until(() => planSelections.length === sent + 1);
  probe.select(TASK_B);
  unknownReviewTask.review.review = null;
  const closeBase = closes.length;
  probe.close(unknownReviewTask.id);
  assert.equal(closes.length, closeBase, "evicting the review cannot release a selection hold");
  let checks = 0;
  planSelections.at(-1).notify({ state: "unavailable", canCheck: true,
    message: EXECUTION_CHECK_SENTINEL, check: async () => { checks += 1; } });
  assert.equal(renderedView(unknownReviewTask).closeBlockReason?.code, "close_check_review");
  probe.select(unknownReviewTask.id);
  probe.pages.plan.onCheckPlan(unknownReviewTask);
  assert.equal(checks, 1, "Check observes the original selection with no review");
  assert.equal(planSelections.length, sent + 1);
  const opens = planOpens.length;
  planSelections.at(-1).resolve({ ...unknownSummary, disposition: "applied" });
  await until(() => planOpens.length === opens + 1);
  assert.equal(renderedView(unknownReviewTask).closeBlockReason, null, "settlement releases Close");
  planOpens.at(-1).resolve(unknownSummary);
  const windows = planWindows.length;
  await until(() => planWindows.length === windows + 1);
  planWindows.at(-1).resolve(planWindow(unknownSummary));
  await until(() => unknownReviewTask.review.review !== null);
}
const unknownReview = unknownReviewTask.review.review;
const unknownSelectionBase = planSelections.length;
globalThis.planReviewHarness.callbacks.onSelect(unknownReview, unknownReview.window.rows[0], true);
await until(() => planSelections.length === unknownSelectionBase + 1);
const pendingReviewClose = walk(app).find((element) =>
  element.ariaLabel === "Wait for the current review action before closing this task.");
assert.equal(pendingReviewClose?.disabled, true,
  "in-flight review and Close use the same visible block reason");
const pendingReviewCloseBase = closes.length;
probe.close(unknownReviewTaskId);
await turns();
assert.equal(closes.length, pendingReviewCloseBase,
  "in-flight review cannot silently submit Close");
planSelections.at(-1).notify({ state: "fixed-unknown", canCheck: false,
  message: EXECUTION_FIXED_SENTINEL });
planSelections.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
await until(() => unknownReview.recovery?.state === "fixed-unknown");
assert.equal(unknownReview.pending, "outcome");
assert.equal(unknownReview.recovery.canCheck, false);
assert.equal(unknownReview.recovery.message, EXECUTION_FIXED_SENTINEL);
const unknownSelectionCount = planSelections.length;
globalThis.planReviewHarness.callbacks.onSelect(unknownReview, unknownReview.window.rows[0], false);
globalThis.planReviewHarness.callbacks.onHighlight(unknownReview, "replace", unknownReview.window.rows[0].node_id);
await turns();
assert.equal(planSelections.length, unknownSelectionCount,
  "fixed-unknown review intent blocks a second selection effect");
const unknownExecuteBase = planExecutions.length;
globalThis.planReviewHarness.callbacks.onExecute(unknownReview, executeInvoker);
assert.equal(planExecutions.length, unknownExecuteBase);
const unknownClose = taskButton(unknownReviewTask.label).parentNode.children.find(
  (element) => element.classList.values.has("nami-task-rail__close"));
assert.equal(unknownClose.disabled, false, "a fixed selection result permits explicit task cleanup");
const unknownReloadBase = planOpens.length;
const unknownReloadWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(unknownReviewTask);
await until(() => planOpens.length === unknownReloadBase + 1);
planOpens.at(-1).resolve(unknownSummary);
await until(() => planWindows.length === unknownReloadWindowBase + 1);
planWindows.at(-1).resolve(planWindow(unknownSummary));
await until(() => unknownReviewTask.review.review !== unknownReview);
assert.equal(unknownReviewTask.review.review.pending, "outcome",
  "a read-only review replacement retains the fixed-unknown intent fence");
assert.equal(unknownReviewTask.review.review.recovery.canCheck, false);
for (const label of ["Close", "Retry close for"]) {
  const review = unknownReviewTask.review.review;
  globalThis.planReviewHarness.callbacks.onSelect(review, review.window.rows[0], false);
  globalThis.planReviewHarness.callbacks.onExecute(review, executeInvoker);
  await turns();
  assert.equal(planSelections.length, unknownSelectionCount);
  assert.equal(planExecutions.length, unknownExecuteBase, "reload and refused Close cannot authorize Execute");
  assert.equal(unknownClose.ariaLabel, `${label} ${unknownReviewTask.label}`);
  assert.equal(unknownClose.disabled, false);
  const beforeClose = closes.length;
  unknownClose.click();
  await until(() => closes.length === beforeClose + 1);
  assert.deepEqual(calls.at(-1), ["close", unknownReviewTaskId, unknownReviewSessionId]);
  if (label === "Close") {
    closes.at(-1).reject(new Error("temporary close failure"));
    await until(() => closeFailed(unknownReviewTask));
    assert.equal(unknownReviewTask.review.review.recovery.message, EXECUTION_FIXED_SENTINEL);
  } else {
    closes.at(-1).resolve({ task_id: unknownReviewTaskId, session_id: unknownReviewSessionId, disposition: "closed" });
  }
}
await until(() => taskButton(unknownReviewTask.label) === undefined);

async function openActiveUnknownOutcomeTask(hex) {
  const taskId = `task-${hex.repeat(32)}`;
  const sessionId = hex.repeat(32);
  const openBase = planOpens.length;
  const windowBase = planWindows.length;
  const task = await showListed({
    task_id: taskId, session_id: sessionId, session_state: "active",
    session_released: false, task_kind: "sync-plan", request_id: "a".repeat(32),
    plan_request_id: "a".repeat(32), session_kind: "sync-execution",
  });
  probe.select(taskId);
  await until(() => planOpens.length === openBase + 1);
  const summary = planSummary({
    task_id: taskId, selection_state: "committed",
    execution: { ...planSummary().execution, session_id: sessionId },
  });
  planOpens.at(-1).resolve(summary);
  await until(() => planWindows.length === windowBase + 1);
  planWindows.at(-1).resolve(planWindow(summary));
  await until(() => task.review.review !== null);
  // Controls follow the live session's server capabilities.
  drains.get(taskId).acceptUpdate(pageSnapshot(taskId, sessionId, {
    lifecycle_state: "running", can_pause: true }));
  return task;
}

const highlightTask = await openActiveUnknownOutcomeTask("0");
const highlightReview = highlightTask.review.review;
const highlightBase = planHighlights.length;
globalThis.planReviewHarness.callbacks.onHighlight(
  highlightReview, "toggle", highlightReview.window.rows[0].node_id,
);
await until(() => planHighlights.length === highlightBase + 1);
planHighlights.at(-1).reject(new Error("highlight transport failed"));
await until(() => highlightReview.reload != null);
assert.equal(highlightReview.recovery?.state === "fixed-unknown", false);
assert.equal(highlightReview.pending, null);
assert.match(wording(highlightReview.reload?.message), /Select Reload view/);
// While Reload view shows, a lifecycle change does not replace its direction.
const highlightDrain = drains.get(highlightTask.id);
for (const lifecycle of ["paused", "running"]) {
  highlightDrain.acceptUpdate(pageSnapshot(highlightTask.id, highlightTask.snapshot.sessionId, {
    lifecycle_state: lifecycle, can_pause: lifecycle === "running" }));
  assert.equal(controlState(highlightTask), lifecycle);
  assert.match(wording(highlightReview.reload?.message), /Select Reload view/,
    `a ${lifecycle} lifecycle keeps the Reload view direction`);
}
// An earlier lifecycle message beside Reload view (a detail conflict leaves one) still follows the lifecycle.
const highlightDirection = highlightReview.message;
highlightReview.message = FOREGROUND_SENTINEL;
highlightDrain.acceptUpdate(pageSnapshot(highlightTask.id, highlightTask.snapshot.sessionId, {
  lifecycle_state: "paused" }));
assert.equal(highlightReview.message, FOREGROUND_SENTINEL, "lifecycle updates preserve the foreground notice");
highlightReview.message = highlightDirection;
highlightDrain.acceptUpdate(pageSnapshot(highlightTask.id, highlightTask.snapshot.sessionId, {
  lifecycle_state: "running", can_pause: true }));
assert.equal(highlightReview.message, highlightDirection);
await turns();
const highlightClose = walk(app).find((element) =>
  element.ariaLabel === `Close ${highlightTask.label}`);
assert.equal(highlightClose?.disabled, false, "presentation failure does not fence Close");
const highlightReloadBase = planOpens.length;
const highlightReloadWindowBase = planWindows.length;
globalThis.planReviewHarness.callbacks.onRetryOutcome(highlightReview);
await until(() => planOpens.length === highlightReloadBase + 1);
planOpens.at(-1).resolve(highlightReview.summary);
await until(() => planWindows.length === highlightReloadWindowBase + 1);
planWindows.at(-1).resolve(planWindow(highlightReview.summary));
await until(() => highlightTask.review.review !== highlightReview);
assert.equal(highlightTask.review.review.recovery?.state === "fixed-unknown", false);

const revealRecoveryReview = highlightTask.review.review;
const retainedRevealSummary = revealRecoveryReview.summary;
const retainedRevealWindow = revealRecoveryReview.window;
const retainedRevealScroll = revealRecoveryReview.moveScrollOffset;
const changedRevealSummary = { ...retainedRevealSummary,
  view_revision: retainedRevealSummary.view_revision + 1, search_query: "changed query" };
for (const failure of ["conflict", "view", "highlight", "unavailable"]) {
  const updateBase = planViewUpdates.length;
  const windowBase = planWindows.length;
  globalThis.planReviewHarness.callbacks.onRevealMove(revealRecoveryReview, `node-${"9".repeat(32)}`);
  await until(() => planViewUpdates.length === updateBase + 1);
  planViewUpdates.at(-1).resolve({ summary: changedRevealSummary,
    node_id: `node-${"8".repeat(32)}`, index: 400 });
  await until(() => planWindows.length === windowBase + 1);
  const candidate = planWindow(changedRevealSummary, 400);
  if (failure === "unavailable") planWindows.at(-1).reject(new Error("destination window unavailable"));
  else {
    if (failure === "conflict") candidate.disposition = "conflict";
    if (failure === "view") candidate.view_revision += 1;
    if (failure === "highlight") candidate.highlight_revision += 1;
    planWindows.at(-1).resolve(candidate);
  }
  await until(() => revealRecoveryReview.pending === null);
  assert.equal(revealRecoveryReview.summary, retainedRevealSummary, failure);
  assert.equal(revealRecoveryReview.window, retainedRevealWindow, failure);
  assert.equal(revealRecoveryReview.moveScrollOffset, retainedRevealScroll, failure);
  assert.equal(readsFor(revealRecoveryReview).foregroundReaders, 0, failure);
  assert.equal(Boolean(revealRecoveryReview.reload), true, failure);
  assert.match(wording(revealRecoveryReview.reload?.message), /Select Reload view to read the current review/, failure);
  assert.equal(revealRecoveryReview.message, null, failure);
  await turns();
  assert.equal(planViewUpdates.length, updateBase + 1, "failed reveal does not resubmit");
  assert.equal(planWindows.length, windowBase + 1, "failed reveal does not poll");
}
const revealRefreshOpenBase = planOpens.length;
const revealRefreshWindowBase = planWindows.length;
const revealCallsBeforeRefresh = calls.filter(([name]) => name === "reveal-move").length;
globalThis.planReviewHarness.callbacks.onRetryOutcome(revealRecoveryReview);
await until(() => planOpens.length === revealRefreshOpenBase + 1);
planOpens.at(-1).resolve(changedRevealSummary);
await until(() => planWindows.length === revealRefreshWindowBase + 1);
planWindows.at(-1).resolve(planWindow(changedRevealSummary));
await until(() => highlightTask.review.review !== revealRecoveryReview);
assert.equal(highlightTask.review.review.summary, changedRevealSummary);
assert.equal(Boolean(highlightTask.review.review.reload), false);
assert.equal(calls.filter(([name]) => name === "reveal-move").length, revealCallsBeforeRefresh,
  "Refresh reads authoritative state without replaying reveal");
const conflictRevealReview = highlightTask.review.review;
globalThis.planReviewHarness.callbacks.onRevealMove(conflictRevealReview, `node-${"9".repeat(32)}`);
const conflictRevealSummary = { ...changedRevealSummary, disposition: "conflict" };
planViewUpdates.at(-1).resolve({ summary: conflictRevealSummary, node_id: null, index: null });
await until(() => planWindows.length === revealRefreshWindowBase + 2);
assert.deepEqual(calls.at(-1), ["plan-window", highlightTask.id, changedRevealSummary.view_revision, 0, 256]);
planWindows.at(-1).resolve(planWindow(conflictRevealSummary));
await until(() => conflictRevealReview.pending === null);
assert.equal(conflictRevealReview.moveScrollOffset, 0, "conflict viewport follows the loaded offset");
assert.equal(conflictRevealReview.window.offset, 0);
assert.equal(wording(conflictRevealReview.message), "View changed. Click the move destination again.");

const unknownPauseTask = await openActiveUnknownOutcomeTask("1");
const pauseReview = unknownPauseTask.review.review;
const pauseBase = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(pauseReview, "pause");
await until(() => executionControls.length === pauseBase + 1);
const pauseRecovery = executionControls.at(-1).recovery;
assertSameNode(unknownPauseTask.attempts.executionControlAttempt.recovery, pauseRecovery,
  "execution control retains the supplied handle");
assertSameNode(pauseReview.recovery, pauseRecovery,
  "ordinary execution control shares that handle with its review");
executionControls.at(-1).notify({ state: "fixed-unknown", canCheck: false,
  message: EXECUTION_FIXED_SENTINEL });
executionControls.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
await until(() => pauseReview.recovery?.state === "fixed-unknown");
assert.equal(pauseReview.outcomeAction, "pause");
assert.equal(renderedView(unknownPauseTask).canCancelAfterFixedReviewOutcome, true);
globalThis.planReviewHarness.callbacks.onControl(pauseReview, "cancel");
await until(() => executionControls.length === pauseBase + 2);
assert.equal(pauseReview.pending, "outcome");
assert.equal(unknownPauseTask.attempts.executionControlAttempt.independent, true);
const cancelRecovery = executionControls.at(-1).recovery;
assertSameNode(unknownPauseTask.attempts.executionControlAttempt.recovery, cancelRecovery,
  "independent Cancel retains its own supplied handle");
assertSameNode(pauseReview.recovery, pauseRecovery,
  "independent Cancel preserves the original review handle");
let cancelObservationCalls = 0;
executionControls.at(-1).notify({ state: "unavailable", canCheck: true,
  message: EXECUTION_CHECK_SENTINEL, check: () => {
  cancelObservationCalls += 1;
  return Promise.resolve(null);
} });
await until(() => unknownPauseTask.attempts.executionControlAttempt.recovery?.canCheck === true);
assert.equal(pauseReview.recovery.canCheck, false, "independent Cancel cannot replace the original warning");
assert.equal(walk(app).find((element) => element.ariaLabel ===
  "Check the original Cancel outcome before closing this task.")?.disabled, true,
  "pending independent Cancel still fences task Close");
globalThis.planReviewHarness.callbacks.onControl(pauseReview, "cancel");
assert.equal(executionControls.length, pauseBase + 2, "pending Cancel cannot be resubmitted");
const cancelReloadBase = planOpens.length;
const cancelReloadWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(unknownPauseTask);
await until(() => planOpens.length === cancelReloadBase + 1);
planOpens.at(-1).resolve(pauseReview.summary);
await until(() => planWindows.length === cancelReloadWindowBase + 1);
planWindows.at(-1).resolve(planWindow(pauseReview.summary));
await until(() => unknownPauseTask.review.review !== pauseReview);
const reloadedPauseReview = unknownPauseTask.review.review;
assert.equal(reloadedPauseReview.pending, "outcome");
assertSameNode(reloadedPauseReview.recovery, pauseRecovery,
  "review replacement preserves the original Pause handle");
assert.equal(reloadedPauseReview.recovery.message, EXECUTION_FIXED_SENTINEL);
// Check observes the independent Cancel while the original Pause warning stays visible.
globalThis.planReviewHarness.callbacks.onRetryOutcome(reloadedPauseReview);
await until(() => cancelObservationCalls === 1);
assertSameNode(reloadedPauseReview.recovery, pauseRecovery);
globalThis.planReviewHarness.callbacks.onRetryOutcome(reloadedPauseReview);
await until(() => cancelObservationCalls === 2);
assert.equal(executionControls.length, pauseBase + 2, "Check observes without resubmitting Cancel");
executionControls.at(-1).resolve({
  code: "accepted", session_id: unknownPauseTask.snapshot.sessionId,
  before: "running", after: "canceling", detail: "Cancel requested.", accepted: true,
});
await until(() => unknownPauseTask.attempts.executionControlAttempt.pending === false);
assert.equal(unknownPauseTask.attempts.executionControlAttempt.accepted, true);
assert.equal(renderedView(unknownPauseTask).canCancelAfterFixedReviewOutcome, false);
assert.equal(reloadedPauseReview.recovery.message, EXECUTION_FIXED_SENTINEL);

const unknownCancelTask = await openActiveUnknownOutcomeTask("4");
const cancelReview = unknownCancelTask.review.review;
const originalCancelBase = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(cancelReview, "cancel");
await until(() => executionControls.length === originalCancelBase + 1);
executionControls.at(-1).notify({ state: "fixed-unknown", canCheck: false,
  message: EXECUTION_FIXED_SENTINEL });
executionControls.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
await until(() => cancelReview.recovery?.state === "fixed-unknown");
assert.equal(cancelReview.outcomeAction, "cancel");
assert.equal(renderedView(unknownCancelTask).canCancelAfterFixedReviewOutcome, false);
globalThis.planReviewHarness.callbacks.onControl(cancelReview, "cancel");
await turns();
assert.equal(executionControls.length, originalCancelBase + 1,
  "unknown original Cancel cannot be treated as an independent Cancel");

const pendingViewTask = await openActiveUnknownOutcomeTask("6");
const pendingViewReview = pendingViewTask.review.review;
const pendingViewBase = planViewUpdates.length;
globalThis.planReviewHarness.callbacks.onViewChange(pendingViewReview, { sortColumn: "size" });
await until(() => planViewUpdates.length === pendingViewBase + 1);
assert.equal(pendingViewReview.pending, "view");
const viewCloseBase = closes.length;
walk(app).find((element) => element.ariaLabel === `Close ${pendingViewTask.label}`).click();
await until(() => closes.length === viewCloseBase + 1);
assert.equal(closePending(pendingViewTask), true, "presentation work does not fence Close");
const closingFollowAnchors = planAnchors.length;
drains.get(pendingViewTask.id).acceptUpdate(pageSnapshot(pendingViewTask.id, pendingViewTask.snapshot.sessionId, {
    lifecycle_state: "running", active_item: { item_id: "f".repeat(32), item_type: "operation" },
  }));
globalThis.planReviewHarness.callbacks.onNavigateCurrent(pendingViewReview, false);
assert.equal(planAnchors.length, closingFollowAnchors, "Close custody refuses a fresh Follow read");
planViewUpdates.at(-1).resolve(planSummary({ ...pendingViewReview.summary,
  view_revision: pendingViewReview.summary.view_revision + 1 }));
await turns();
assert.equal(closePending(pendingViewTask), true, "late view result cannot clear Close ownership");
assert.equal(pendingViewReview.pending, "close");
closes.at(-1).resolve({ task_id: pendingViewTask.id,
  session_id: pendingViewTask.snapshot.sessionId, disposition: "closed" });
await until(() => taskButton(pendingViewTask.label) === undefined);

const pendingReleaseTask = await openActiveUnknownOutcomeTask("5");
const pendingReleaseDrain = drains.get(pendingReleaseTask.id);
let releaseChecks = 0;
pendingReleaseDrain.acceptReleaseDelay(pendingReleaseTask.id,
  pendingReleaseTask.snapshot.sessionId, fakeRecoveryHandle({ canCheck: true,
    message: RELEASE_CHECK_SENTINEL, check: () => {
    releaseChecks += 1;
    return Promise.resolve(null);
  } }));
assert.equal(pendingReleaseTask.attempts.drain.drainUnavailable, false,
  "healthy delayed release is not a drain refusal");
pendingReleaseDrain.acceptRecovered(pendingReleaseTask.id, pendingReleaseTask.snapshot.sessionId);
assert.equal(pendingReleaseTask.attempts.drain.releaseRecovery.message, RELEASE_CHECK_SENTINEL,
  "unrelated recovery cannot clear pending release feedback");
const releaseCheckButton = walk(app).find((element) =>
  element.ariaLabel === `Check release outcome for ${pendingReleaseTask.label}`);
assert.ok(releaseCheckButton && !releaseCheckButton.hidden);
releaseCheckButton.click();
await until(() => releaseChecks === 1);
assert.equal(pendingReleaseTask.snapshot.sessionReleased, false,
  "observation alone does not claim a release receipt");
pendingReleaseDrain.acceptRelease(pendingReleaseTask.id, pendingReleaseTask.snapshot.sessionId);
assert.equal(pendingReleaseTask.attempts.drain.releaseRecovery, null);
assert.equal(pendingReleaseTask.snapshot.sessionReleased, true);

// A pending lost control reply keeps Resume refused, so the lifecycle copy
// that replaces its messages names no Resume.
const lostReplyTask = await openActiveUnknownOutcomeTask("6");
let lostReplyReview = lostReplyTask.review.review;
const reloadBase = planOpens.length;
const lostWindowBase = planWindows.length;
probe.pages.plan.onReloadPlan(lostReplyTask);
await until(() => planOpens.length === reloadBase + 1);
const lostReplyBase = executionControls.length;
globalThis.planReviewHarness.callbacks.onControl(lostReplyReview, "pause");
await until(() => executionControls.length === lostReplyBase + 1);
executionControls.at(-1).notify({ state: "unavailable", canCheck: true,
  message: LOST_REPLY_SENTINEL, check: () => Promise.resolve(null) });
await until(() => lostReplyReview.recovery?.canCheck === true);
planOpens.at(-1).resolve(lostReplyReview.summary);
await until(() => planWindows.length === lostWindowBase + 1);
planWindows.at(-1).resolve(planWindow(lostReplyReview.summary));
await until(() => lostReplyTask.review.review !== lostReplyReview);
lostReplyReview = lostReplyTask.review.review;
drains.get(lostReplyTask.id).acceptUpdate(pageSnapshot(lostReplyTask.id, lostReplyTask.snapshot.sessionId, { lifecycle_state: "paused" }));
assert.equal(controlState(lostReplyTask), "paused");
assert.equal(lostReplyReview.pending, "pause", "the pending reply keeps Resume refused");
assert.equal(lostReplyTask.attempts.executionControlAttempt.recovery.message, LOST_REPLY_SENTINEL);
assert.equal(lostReplyTask.attempts.executionControlAttempt.message, undefined, "control attempts retain facts and recovery, not lifecycle text");
executionControls.at(-1).resolve({ code: "accepted", session_id: lostReplyTask.snapshot.sessionId,
  before: "running", after: "paused", detail: "Pause requested.", accepted: true });
await until(() => lostReplyReview.pending === null);
const lostReplyCloseBase = closes.length;
walk(app).find((element) => element.ariaLabel === `Close ${lostReplyTask.label}`).click();
await until(() => closes.length === lostReplyCloseBase + 1);
closes.at(-1).resolve({ task_id: lostReplyTask.id,
  session_id: lostReplyTask.snapshot.sessionId, disposition: "closed" });
await until(() => taskButton(lostReplyTask.label) === undefined);

// A control's request notice lasts until the observed lifecycle moves past it,
// whichever of the accepted reply and that lifecycle arrives first.
const { controlNotice } = await import(realModules.url("review_status.js"));
const acceptedControl = (task, before, after) => ({ code: "accepted", session_id: task.snapshot.sessionId,
  before, after, detail: "Control accepted.", accepted: true });
const moveLifecycle = (task, state) => drains.get(task.id).acceptUpdate(pageSnapshot(task.id, task.snapshot.sessionId, { lifecycle_state: state }));
async function closeControlOrderTask(task) {
  const closeBase = closes.length;
  walk(app).find((element) => element.ariaLabel === `Close ${task.label}`).click();
  await until(() => closes.length === closeBase + 1);
  closes.at(-1).resolve({ task_id: task.id, session_id: task.snapshot.sessionId, disposition: "closed" });
  await until(() => taskButton(task.label) === undefined);
}
// The host saw Pause and Resume between two Running snapshots. The original
// request still owns its result, but its delayed acceptance is not live status.
{
  const task = await openActiveUnknownOutcomeTask("6");
  const review = task.review.review;
  const sent = executionControls.length;
  probe.pages.plan.onControl(review, "pause");
  drains.get(task.id).acceptUpdate(pageSnapshot(task.id, task.snapshot.sessionId,
    {lifecycle_state:"running", lifecycle_changes:2, can_pause:true}));
  probe.pages.plan.onControl(review, "pause");
  assert.equal(executionControls.length, sent + 1, "a round trip cannot replay the pending Pause");
  executionControls.at(-1).resolve(acceptedControl(task, "running", "pausing"));
  await until(() => review.pending === null);
  assert.equal(controlNotice(task.attempts.executionControlAttempt), null,
    "the coalesced lifecycle retires an obsolete accepted notice");
  await closeControlOrderTask(task);
}
const orderTask = await openActiveUnknownOutcomeTask("6");
const orderReview = orderTask.review.review;
globalThis.planReviewHarness.callbacks.onControl(orderReview, "pause");
moveLifecycle(orderTask, "pausing");
assert.equal(controlNotice(orderTask.attempts.executionControlAttempt), "Pause requested…",
  "a pending request keeps its notice after the lifecycle moves");
executionControls.at(-1).resolve(acceptedControl(orderTask, "running", "pausing"));
await until(() => orderReview.pending === null);
assert.equal(controlNotice(orderTask.attempts.executionControlAttempt), null,
  "an accepted reply after its lifecycle moved leaves lifecycle guidance alone");
globalThis.planReviewHarness.callbacks.onControl(orderReview, "resume");
executionControls.at(-1).resolve(acceptedControl(orderTask, "pausing", "running"));
await until(() => orderReview.pending === null);
assert.equal(controlNotice(orderTask.attempts.executionControlAttempt), "Resume requested…",
  "an accepted request shows until its lifecycle moves");
moveLifecycle(orderTask, "running");
assert.equal(controlNotice(orderTask.attempts.executionControlAttempt), null,
  "the lifecycle after an accepted reply retires its notice");
await closeControlOrderTask(orderTask);
// A reply that lands after the observed lifecycle moved past its request is
// superseded by that lifecycle: neither a refusal nor a lost reply states one.
// A reply while the lifecycle stands still is stated (the live task above).
{
  const task = await openActiveUnknownOutcomeTask("6");
  const review = task.review.review;
  globalThis.planReviewHarness.callbacks.onControl(review, "pause");
  moveLifecycle(task, "pausing");
  executionControls.at(-1).resolve({ code: "not-found", session_id: task.snapshot.sessionId,
    before: "running", after: "pausing", detail: "Stale pause refusal.", accepted: false });
  await until(() => review.pending === null);
  assert.equal(task.attempts.executionControlAttempt.refusal, null,
    "a refusal after the lifecycle moved past its request states nothing");
  globalThis.planReviewHarness.callbacks.onControl(review, "resume");
  moveLifecycle(task, "running");
  executionControls.at(-1).reject(new Error("simulated lost reply after the lifecycle moved"));
  await until(() => review.pending === null);
  assert.equal(task.attempts.executionControlAttempt.refusal, null,
    "a lost reply after the lifecycle moved past its request states no refusal");
  await closeControlOrderTask(task);
}
// A terminal lifecycle that arrives while the session is still active ends the
// session without moving its controls, so a later reply is still stated.
for (const [lifecycle, settle, expected] of [
  ["completed", (task) => executionControls.at(-1).resolve({ code: "not-found", session_id: task.snapshot.sessionId,
    before: "completed", after: null, detail: "Session already completed.", accepted: false }),
  "Session already completed."],
  ["canceled", () => executionControls.at(-1).reject(new Error("simulated control error after a terminal lifecycle")),
    "Pause refused. Follow live status."],
]) {
  const task = await openActiveUnknownOutcomeTask("6");
  const review = task.review.review;
  globalThis.planReviewHarness.callbacks.onControl(review, "pause");
  drains.get(task.id).acceptUpdate(pageSnapshot(task.id, task.snapshot.sessionId,
    { lifecycle_state: lifecycle, session_progress: null, can_stop: false }));
  assert.equal(taskSessionState(task), "active", `${lifecycle}: the record has not arrived`);
  settle(task);
  await until(() => review.pending === null);
  assert.equal(controlNotice(task.attempts.executionControlAttempt), expected,
    `${lifecycle}: a reply after a terminal lifecycle is still stated`);
  await closeControlOrderTask(task);
}
// The last live lifecycle decides: a live move followed by a terminal one still
// supersedes the reply, while a live move back to the request's state does not.
for (const [moves, expected] of [[["pausing", "completed"], null], [["paused", "running"], "Stale pause refusal."]]) {
  const task = await openActiveUnknownOutcomeTask("6");
  const review = task.review.review;
  globalThis.planReviewHarness.callbacks.onControl(review, "pause");
  for (const lifecycle of moves) {
    const terminal = ["completed", "failed", "canceled"].includes(lifecycle);
    drains.get(task.id).acceptUpdate(pageSnapshot(task.id, task.snapshot.sessionId,
      terminal ? { lifecycle_state: lifecycle, session_progress: null, can_stop: false } : { lifecycle_state: lifecycle }));
  }
  assert.equal(taskSessionState(task), "active", `${moves}: the record has not arrived`);
  executionControls.at(-1).resolve({ code: "not-found", session_id: task.snapshot.sessionId,
    before: moves.at(-1), after: null, detail: "Stale pause refusal.", accepted: false });
  await until(() => review.pending === null);
  assert.equal(controlNotice(task.attempts.executionControlAttempt), expected,
    `${moves}: the last live lifecycle decides whether the reply is stated`);
  await closeControlOrderTask(task);
}
for (const action of ["pause", "resume"]) {
  const task = await openActiveUnknownOutcomeTask("6");
  if (action === "resume") moveLifecycle(task, "paused");
  const review = task.review.review;
  probe.pages.plan.onControl(review, action);
  if (action === "resume") task.review.review = null;
  executionControls.at(-1).notify({ state: "fixed-unknown", canCheck: false, message: ORDER_FIXED_SENTINEL });
  executionControls.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
  await until(() => renderedView(task).canCancelAfterFixedReviewOutcome);
  probe.pages.plan.onControl(task.review.review, "cancel");
  assert.equal(task.attempts.executionControlAttempt.independent, true);
  executionControls.at(-1).resolve({ accepted: false, detail: "Cancel refused." });
  await until(() => !task.attempts.executionControlAttempt.pending);
  moveLifecycle(task, action === "pause" ? "paused" : "running");
  assert.equal(task.attempts.executionControlAttempt, null);
  assert.equal(task.attempts.reviewOutcome.actionName, action);
  const session = task.snapshot.sessionId;
  const execution = drains.get(task.id);
  execution.acceptUpdate(pageSnapshot(task.id, session, { session_state: "completed", session_progress: null }));
  assert.equal(task.attempts.reviewOutcome, null, "completion retires the original control after a refused Cancel");
  await showListed({ task_id: task.id, session_id: "d".repeat(32), session_kind: "verify",
    session_state: "active", session_released: false, task_kind: "sync-plan",
    plan_request_id: task.snapshot.planRequestId, request_id: "b".repeat(32), execution_session_id: session });
  assert.equal(renderedView(task).closeBlockReason, null, "Verify cannot inherit the old control's hold");
  globalThis.taskHarness.selector.onSelect("verify");
  const sent = integrityControls.length;
  globalThis.inventoryReviewHarness.callbacks.onControl(null, "cancel");
  assert.equal(integrityControls.length, sent + 1, "Verify accepts controls before its review loads");
  execution.acceptUpdate(pageSnapshot(task.id, session, { session_state: "completed", session_progress: null }));
  assert.equal(renderedView(task).closeBlockReason?.code, "close_wait_inventory",
    "a late execution record cannot release Verify's pending command");
  integrityControls.at(-1).resolve({ accepted: false, detail: "Cancel refused." });
  await until(() => renderedView(task).closeBlockReason === null);
  await closeControlOrderTask(task);
}
for (const order of ["reply-first", "lifecycle-first", "round-trip", "fixed-cancel"]) {
  const task = await openActiveUnknownOutcomeTask("6");
  const review = task.review.review;
  globalThis.planReviewHarness.callbacks.onControl(review, "pause");
  executionControls.at(-1).notify({ state: "fixed-unknown", canCheck: false, message: ORDER_FIXED_SENTINEL });
  executionControls.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
  await until(() => review.recovery?.state === "fixed-unknown");
  assert.equal(renderedView(task).canCancelAfterFixedReviewOutcome, true, order);
  globalThis.planReviewHarness.callbacks.onControl(review, "cancel");
  assert.equal(task.attempts.executionControlAttempt.independent, true, order);
  if (order === "fixed-cancel") {
    const sent = executionControls.length;
    executionControls.at(-1).notify({ state: "fixed-unknown", canCheck: false, message: ORDER_FIXED_SENTINEL });
    executionControls.at(-1).reject(new OutcomeUnavailableErrorType(null, false));
    await until(() => !task.attempts.executionControlAttempt.pending);
    globalThis.planReviewHarness.callbacks.onControl(review, "cancel");
    assert.equal(executionControls.length, sent, "a fixed independent Cancel cannot be repeated");
    assert.equal(renderedView(task).closeBlockReason, null, "both fixed controls identify the same session");
    await closeControlOrderTask(task);
    continue;
  }
  // The lost Pause taking effect moves the lifecycle while Cancel stays
  // available (can_stop), so only the accepted attempt fences another Cancel.
  if (order === "lifecycle-first") moveLifecycle(task, "pausing");
  if (order === "round-trip") drains.get(task.id).acceptUpdate(pageSnapshot(task.id, task.snapshot.sessionId,
    {lifecycle_state:"running", lifecycle_changes:2, can_pause:true}));
  executionControls.at(-1).resolve(acceptedControl(task, "running", "canceling"));
  await until(() => task.attempts.executionControlAttempt.pending === false);
  if (order === "reply-first") {
    assert.equal(controlNotice(task.attempts.executionControlAttempt), "Cancel requested…", order);
    moveLifecycle(task, "pausing");
  }
  assert.equal(task.attempts.executionControlAttempt.superseded, true, order);
  assert.equal(task.snapshot.snapshot.can_stop, true, `${order}: the lifecycle alone would allow Cancel`);
  assert.equal(renderedView(task).canCancelAfterFixedReviewOutcome, false, `${order}: accepted Cancel still fences another`);
  assert.equal(controlNotice(task.attempts.executionControlAttempt), null,
    `${order}: independent Cancel's notice leaves once its lifecycle moved`);
  await closeControlOrderTask(task);
}

// Previous run opened from the Sync page of a linked run, which is released while
// History shows: Back to task opens the Integrity page, whose own link takes the
// focus; the link the run was opened with is no longer shown.
{
  const { planReviewHarness: plan, inventoryReviewHarness: integrity, taskHarness: harness } = globalThis;
  const linkShown = ({ element, previousRun }) => walk(app).includes(previousRun) && element.hidden !== true;
  const task = await openActiveUnknownOutcomeTask("6");
  const execution = { task_id: task.id, session_id: task.snapshot.sessionId, session_kind: "sync-execution",
    session_state: "active", session_released: false, task_kind: "sync-plan",
    plan_request_id: task.snapshot.planRequestId, request_id: task.snapshot.planRequestId };
  task.review.workPane = "verify";
  await showListed(execution);
  assert.deepEqual([linkShown(plan), linkShown(integrity)], [true, false], "a linked run shows on the Sync page");
  plan.previousRun.focus();
  plan.callbacks.onPreviousRun("9".repeat(32));
  assert.deepEqual([probe.page, harness.historyPage.origin], ["history", task.id]);
  await showListed({ ...execution, session_state: "completed", session_released: true });
  assert.equal(probe.page, "history");
  harness.history.showTask(task.id);
  assert.deepEqual([probe.page, probe.selected], ["task", task.id]);
  assert.deepEqual([linkShown(plan), linkShown(integrity)], [false, true], "released, it shows on the Integrity page");
  assert.ok(harness.focused === integrity.previousRun, "the link on the page now shown takes the focus");
  await closeControlOrderTask(task);
}

{
  const { BridgeCommandError } = await import(bridgeUrl);
  const session = "3".repeat(32);
  const id = `task-${session}`;
  planSetups.add(id);
  const task = await showListed({ task_id: id, session_id: session, session_kind: "sync-plan",
    session_state: "completed", session_released: true, task_kind: "sync-plan",
    request_id: session, plan_request_id: session });
  probe.select(id);
  const summary = planSummary({ task_id: id, request_id: session });
  planOpens.at(-1).resolve(summary);
  await turns();
  planWindows.at(-1).resolve(planWindow(summary));
  await until(() => task.review.review !== null);
  const refuse = async (code) => {
    const before = closes.length;
    probe.close(id);
    assert.equal(closes.length, before + 1, "Retry close remains usable");
    closes.at(-1).reject(new BridgeCommandError(code, code));
    await turns();
  };
  const controls = () => [task.review.review.pending, renderedView(task).canPlanAgain, renderedView(task).canEditSetup];
  await refuse("bridge_busy");
  planOpens.at(-1).resolve(summary);
  await turns();
  assert.deepEqual(controls(), [null, true, true], "busy before Close leaves the task usable");
  await refuse("save_refused");
  planOpens.at(-1).resolve(summary);
  await turns();
  assert.deepEqual(controls(), [null, true, true], "a refused save leaves the task usable");
  assert.equal(task.causes.error?.code, "save_refused");
  const opens = planOpens.length;
  await refuse("task_unavailable");
  assert.deepEqual(controls(), ["close", false, false], "a released session failed after retirement");
  await refuse("bridge_busy");
  assert.deepEqual(controls(), ["close", false, false], "a busy retry cannot undo retirement");
  const details = executionDetails.length;
  globalThis.planReviewHarness.callbacks.onExecutionDetail(task.review.review, detailRow);
  assert.equal(executionDetails.length, details, "a retired task cannot read more details");
  const form = task.attempts.start.form;
  probe.select(id);
  await turns();
  assert.notEqual(task.attempts.start.form, form, "selecting a retired task still reads Setup");
  assert.equal(planOpens.length, opens, "a retired task cannot reopen its Plan");
  assert.equal(renderedView(task).unclosedNotice?.code, "close_refused");
  await refuse("save_uncertain");
  assert.equal(renderedView(task).unclosedNotice?.code, "save_uncertain");
  assert.equal(renderedView(task).closeBlockReason?.code, "save_uncertain");
  planSetups.delete(id);
}

const closeRaceTaskId = `task-${"2".repeat(32)}`;
const closeRaceSessionId = "2".repeat(32);
const closeRaceTask = await showListed({
  task_id: closeRaceTaskId, session_id: closeRaceSessionId,
  session_state: "active", session_released: false,
  task_kind: "inventory", request_id: "a".repeat(32),
  plan_request_id: null, session_kind: "inventory",
});
await until(() => drains.has(closeRaceTaskId));
{
  const { BridgeCommandError } = await import(bridgeUrl);
  probe.select(closeRaceTaskId);
  await turns();
  probe.close(closeRaceTaskId);
  closes.at(-1).reject(new BridgeCommandError("task_unavailable", "cancel refused"));
  await turns();
  assert.equal(renderedView(closeRaceTask).unclosedNotice, null, "a refused live Cancel has not retired the task");
  assert.equal(renderedView(closeRaceTask).setup?.closePending, false);
}
const closeRaceBase = closes.length;
probe.close(closeRaceTaskId);
await until(() => closes.length === closeRaceBase + 1);
drains.get(closeRaceTaskId).acceptUpdate(pageSnapshot(closeRaceTaskId, closeRaceSessionId, { session_state: "canceled" }));
await turns();
assert.equal(closes.length, closeRaceBase + 1,
  "terminal state before the first Close receipt does not submit a second Close");
closes[closeRaceBase].resolve({
  task_id: closeRaceTaskId, session_id: closeRaceSessionId, disposition: "pending",
});
await turns();
assert.equal(closes.length, closeRaceBase + 1, "pending Close waits for terminal release");
drains.get(closeRaceTaskId).acceptRelease(closeRaceTaskId, closeRaceSessionId);
await until(() => closes.length === closeRaceBase + 2);
assert.equal(closePending(closeRaceTask), true,
  "the known pending receipt and terminal state admit one Close continuation");
closes[closeRaceBase + 1].resolve({
  task_id: closeRaceTaskId, session_id: closeRaceSessionId, disposition: "pending",
});
await turns();
drains.get(closeRaceTaskId).acceptUpdate(pageSnapshot(closeRaceTaskId, closeRaceSessionId, { session_state: "canceled" }));
await turns();
assert.equal(closes.length, closeRaceBase + 2,
  "a pending continuation cannot create an automatic Close loop");
assert.equal(closePending(closeRaceTask), true,
  "continued pending Close remains visible for explicit resolution");
assert.equal(closeManualReady(closeRaceTask), true);
assert.match(wording(closeRaceTask.causes.closeMessage), /Select Retry close/);
probe.close(closeRaceTaskId);
await until(() => closes.length === closeRaceBase + 3);
closes[closeRaceBase + 2].resolve({
  task_id: closeRaceTaskId, session_id: closeRaceSessionId, disposition: "closed",
});
await turns();
probe.close(closeRaceTaskId);
await turns();
assert.equal(closes.length, closeRaceBase + 3,
  "a settled task cannot receive another Close effect");

// The execution promise rejects after its recovery handle has been retained.
// A fresh review must leave that handle, its guidance, and the effect fences intact.
const uncertainExecutionTaskId = `task-${"9".repeat(32)}`;
const uncertainExecutionSessionId = "9".repeat(32);
const uncertainOpenBase = planOpens.length;
const uncertainWindowBase = planWindows.length;
const uncertainExecutionTask = await showListed({
  task_id: uncertainExecutionTaskId, session_id: uncertainExecutionSessionId,
  session_state: "completed", session_released: true,
  task_kind: "sync-plan", request_id: "9".repeat(32),
  plan_request_id: "9".repeat(32), session_kind: "sync-plan",
});
probe.select(uncertainExecutionTaskId);
await until(() => planOpens.length === uncertainOpenBase + 1);
const uncertainSummary = planSummary({
  task_id: uncertainExecutionTaskId, request_id: "9".repeat(32),
  preflight_ready: true, preflight_refusal_count: 0, warning_count: 0,
});
planOpens.at(-1).resolve(uncertainSummary);
await until(() => planWindows.length === uncertainWindowBase + 1);
planWindows.at(-1).resolve(planWindow(uncertainSummary));
await until(() => uncertainExecutionTask.review.review?.summary === uncertainSummary);
const uncertainExecutionReview = uncertainExecutionTask.review.review;
const uncertainExecutionBase = planExecutions.length;
globalThis.planReviewHarness.callbacks.onExecute(uncertainExecutionReview, executeInvoker);
await until(() => planExecutions.length === uncertainExecutionBase + 1);
const uncertainExecution = planExecutions.at(-1);
const originalRecovery = uncertainExecution.recovery;
uncertainExecution.notify({ state: "unavailable", canCheck: true,
  message: EXECUTION_CHECK_SENTINEL, check: () => Promise.resolve(null) });
assert.equal(uncertainExecutionTask.attempts.executionAttempt.recovery, originalRecovery);
originalRecovery.state = "fixed-unknown";
originalRecovery.canCheck = false;
originalRecovery.message = OWNER_SENTINEL;
const uncertainListBase = lists.length;
uncertainExecution.reject(new StartPlanUncertainErrorType());
await until(() => uncertainExecutionTask.attempts.executionAttempt?.state === "uncertain");
assert.equal(lists.length, uncertainListBase + 1, "an uncertain start reads the task list");
lists.at(-1).reject(new Error("list read failed"));
await turns();
assert.equal(uncertainExecutionTask.attempts.executionAttempt.recovery, originalRecovery);
assert.equal(uncertainExecutionReview.pending, "outcome");
assert.equal(taskExecutionExists(uncertainExecutionTask), false, "an uncertain start is not an accepted execution");
assert.equal(uncertainExecutionReview.summary.selection_state, "reviewing",
  "an uncertain start fences selection by its attempt, not by committing it");
const fencedSelectionBase = planSelections.length;
globalThis.planReviewHarness.callbacks.onSelect(
  uncertainExecutionReview, uncertainExecutionReview.window.rows[0], false,
);
assert.equal(planSelections.length, fencedSelectionBase);
globalThis.planReviewHarness.callbacks.onExecute(uncertainExecutionReview, executeInvoker);
assert.equal(planExecutions.length, uncertainExecutionBase + 1);
const fencedClose = taskButton(uncertainExecutionTask.label).parentNode.children.find(
  (element) => element.classList.values.has("nami-task-rail__close"));
assert.equal(fencedClose?.disabled, true);
assert.equal(fencedClose.ariaLabel, wording(renderedView(uncertainExecutionTask).closeBlockReason));
const closeBase = closes.length;
fencedClose.click();
assert.equal(closes.length, closeBase);
probe.pages.plan.onReloadPlan(uncertainExecutionTask);
await until(() => planOpens.length === uncertainOpenBase + 2);
planOpens.at(-1).resolve(uncertainSummary);
await until(() => planWindows.length === uncertainWindowBase + 2);
planWindows.at(-1).resolve(planWindow(uncertainSummary));
await until(() => uncertainExecutionTask.review.review !== uncertainExecutionReview);
assert.equal(uncertainExecutionTask.attempts.executionAttempt.recovery, originalRecovery);
assert.equal(originalRecovery.message, OWNER_SENTINEL);
globalThis.planReviewHarness.callbacks.onExecute(uncertainExecutionTask.review.review, executeInvoker);
assert.equal(planExecutions.length, uncertainExecutionBase + 1);
assert.equal(fencedClose.disabled, true);

const failedTaskId = `task-${"3".repeat(32)}`;
const failedPlanSession = "3".repeat(32);
const failedExecutionSession = "c".repeat(32);
const failedOpenBase = planOpens.length;
const failedWindowBase = planWindows.length;
const failedTask = await showListed({
  task_id: failedTaskId, session_id: failedPlanSession,
  session_state: "completed", session_released: true,
  task_kind: "sync-plan", request_id: "3".repeat(32),
  plan_request_id: "3".repeat(32), session_kind: "sync-plan",
});
probe.select(failedTaskId);
await until(() => planOpens.length === failedOpenBase + 1);
const failedPlanSummary = planSummary({ task_id: failedTaskId,
  request_id: "3".repeat(32), preflight_ready: true,
  preflight_refusal_count: 0, warning_count: 0 });
planOpens.at(-1).resolve(failedPlanSummary);
await until(() => planWindows.length === failedWindowBase + 1);
planWindows.at(-1).resolve(planWindow(failedPlanSummary));
await until(() => failedTask.review.review !== null);
const failedPlanDrain = drains.get(failedTaskId);
failedPlanDrain.acceptUpdate(pageSnapshot(failedTaskId, failedPlanSession, {
    revision: 40, session_state: "completed",
  }));
// A database-maintenance refusal is definitive: its fixed guidance shows,
// nothing stays pending, and Execute stays available (the next submit below).
const refusedExecuteBase = planExecutions.length;
globalThis.planReviewHarness.callbacks.onExecute(failedTask.review.review, executeInvoker);
await until(() => planExecutions.length === refusedExecuteBase + 1);
planExecutions.at(-1).reject(Object.assign(new Error("database-maintenance-sentinel"),
  { code: "database_maintenance" }));
await until(() => wording(failedTask.review.review.message) === ERROR_MESSAGES.database_maintenance);
assert.equal(failedTask.attempts.executionAttempt, null);
assert.equal(failedTask.review.review.pending, null);
const failedExecuteBase = planExecutions.length;
globalThis.planReviewHarness.callbacks.onExecute(failedTask.review.review, executeInvoker);
await until(() => planExecutions.length === failedExecuteBase + 1);
planExecutions.at(-1).resolve({ task_id: failedTaskId, session_id: failedExecutionSession });
await until(() => failedTask.snapshot.sessionId === failedExecutionSession);
const failedExecutionDrain = drains.get(failedTaskId);
const terminalFailureResult = executionResult({ headline: "failed", filesystem: "failed" });
failedExecutionDrain.acceptUpdate(pageSnapshot(failedTaskId, failedExecutionSession, {
  session_state: "failed", terminal_result: terminalFailureResult,
}));
assert.equal(taskSessionState(failedTask), "failed",
  "the new execution's lower revision cannot suppress its failed terminal record");
assert.equal(failedTask.snapshot.snapshot.terminal_result, terminalFailureResult);
assert.equal(taskStatusDigest(failedTask).title, "Execution failed");

for (const [index, refusal, expected] of [
  [10, { origin: "preflight", codes: ["insufficient_space", "root_unavailable"] },
    ["Execution preflight refused.", "insufficient free space", "Reconnect its drive"]],
  [11, { origin: "commitment", codes: [] }, ["Execution commitment is invalid."]],
  [12, { origin: "other", codes: [] }, ["Execution did not start."]],
  [13, { origin: "ledger-replaced", codes: [] }, ["The ledger was replaced (restored or reset)"]],
]) {
  const refusalTaskId = `task-${index.toString(16).repeat(32)}`;
  const refusalSession = "d".repeat(32);
  const openBase = planOpens.length;
  const windowBase = planWindows.length;
  const task = await showListed({
    task_id: refusalTaskId, session_id: refusalSession, session_state: "refused",
    session_released: true, task_kind: "sync-plan", request_id: "d".repeat(32),
    plan_request_id: "d".repeat(32), session_kind: "sync-execution",
  });
  const summary = planSummary({ task_id: refusalTaskId, request_id: "d".repeat(32),
    selection_state: "committed", execution: {
      ...planSummary().execution, session_id: refusalSession, result: refusedResult,
      refusal, ended_at: "2026-09-23T02:00:00+00:00",
    } });
  probe.select(refusalTaskId);
  await until(() => planOpens.length === openBase + 1);
  planOpens.at(-1).resolve(summary);
  await until(() => planWindows.length === windowBase + 1);
  planWindows.at(-1).resolve(planWindow(summary));
  await until(() => task.review.review !== null);
  for (const message of expected) assert.ok(wording(task.review.review.message).includes(message));
  assert.ok(wording(task.review.review.message).includes("Plan Again"));
  assert.equal(task.review.review.summary.selection_state, "committed");
  const retainedMessage = task.review.review.message;
  probe.pages.plan.onReloadPlan(task);
  await until(() => planOpens.length === openBase + 2);
  planOpens.at(-1).resolve(summary);
  await until(() => planWindows.length === windowBase + 2);
  planWindows.at(-1).resolve(planWindow(summary));
  await until(() => !task.review.reviewLoading);
  assert.deepEqual(task.review.review.message, retainedMessage, "reload preserves refusal origin and guidance");
}

// Exercise the same checkbox dispatch as the mounted Plan tree.
const {selectPaintedRow} = await bridgeModules.load("data_table.js");
const placementTaskId = `task-${"f0".repeat(16)}`;
const placementOpenBase = planOpens.length;
const placementWindowBase = planWindows.length;
const placementTask = await showListed({
  task_id: placementTaskId, session_id: "e1".repeat(16),
  session_state: "completed", session_released: true,
  task_kind: "sync-plan", request_id: "e2".repeat(16),
  plan_request_id: "e2".repeat(16), session_kind: "sync-plan",
});
const placementNode = (index) => `node-${index.toString(16).padStart(32, "0")}`;
const placementSummary = planSummary({ task_id: placementTaskId, request_id: "e2".repeat(16),
  visible_row_count: 1000 });
probe.select(placementTaskId);
await until(() => planOpens.length === placementOpenBase + 1);
planOpens.at(-1).resolve(placementSummary);
await until(() => planWindows.length === placementWindowBase + 1);
planWindows.at(-1).resolve(placementWindow(placementSummary, 0));
await until(() => placementTask.review.review !== null);
const placementReview = placementTask.review.review;
function placementWindow(summary, offset, marked = []) {
  const window = planWindow(summary, offset);
  const row = window.rows[0];
  window.total = summary.visible_row_count;
  window.rows = Array.from({length: 256}, (_, index) => ({
    ...row, node_id: placementNode(offset + index), visible_index: offset + index,
    highlighted: marked.includes(offset + index), row_kind: "operation", notice: null,
    operation_id: placementNode(offset + index).slice(5), operation_kind: "copy", presentation_kind: "copy",
    selection: "selected", selected_operation_count: 1, selectable_operation_count: 1, operation_count: 1,
  }));
  return window;
}
const navigationCallbacks = globalThis.planReviewHarness.callbacks;
const focusPlanRow = (index, from) => navigationCallbacks.onHighlight(
  placementReview, "replace", placementNode(index), true, index, from);
const checkPlanRow = (index) => selectPaintedRow(
  navigationCallbacks, placementReview, placementReview.window, placementNode(index), false);
function navigationSummary(previous, index, anchor = index, count = 1) {
  return { ...previous, disposition: "applied", highlight_revision: previous.highlight_revision + 1,
    highlight_anchor_node_id: placementNode(anchor), highlight_focus_node_id: placementNode(index),
    highlight_focus_visible_index: index, highlighted_count: count };
}
let answeredHighlights = planHighlights.length;
let windowsBeforeReply;
async function replyHighlight(gesture, target, previous, reply) {
  await until(() => planHighlights.length === answeredHighlights + 1);
  assert.deepEqual(calls.at(-1), ["highlight-plan", placementTaskId, previous.view_revision,
    previous.highlight_revision, gesture, placementNode(target)]);
  windowsBeforeReply = planWindows.length;
  planHighlights[answeredHighlights++].resolve(reply);
}
async function paintRange(summary, marked, offset = 0) {
  await until(() => planWindows.length === windowsBeforeReply + 1);
  assert.deepEqual(calls.at(-1), ["plan-window", placementTaskId, summary.view_revision, offset, 256]);
  const page = placementWindow(summary, offset, marked);
  planWindows.at(-1).resolve(page);
  await placementReview.highlightQueue;
  assert.equal(placementReview.summary, summary);
  assert.equal(placementReview.window, page);
  assert.equal(placementReview.stagedRevision, summary.highlight_revision);
  assert.equal(readsFor(placementReview).foregroundReaders, 0);
}

// A burst never touches host highlights. Only the settled row requests detail.
{
  const before = planDetails.length;
  const windows = planWindows.length;
  for (let index = 100; index <= 116; index += 1) {
    focusPlanRow(index, index - 1);
    assert.equal(placementReview.localNodeId, placementNode(index));
    await advanceClock(10);
  }
  navigationCallbacks.onNavigationInterrupt(placementReview);
  await advanceClock(89);
  assert.equal(planDetails.length, before);
  await advanceClock(1);
  assert.equal(planDetails.length, before + 1);
  assert.deepEqual(calls.at(-1), ["plan-detail", placementTaskId, 0, placementNode(116)]);
  assert.equal(planWindows.length, windows);
  assert.equal(planHighlights.length, answeredHighlights);
}

// BUG-0395. Click, Down, Shift+Down. Only the last local row seeds the range.
navigationCallbacks.onHighlight(placementReview, "replace", placementNode(100));
focusPlanRow(101, 100);
navigationCallbacks.onHighlight(placementReview, "extend", placementNode(102), true, 102, 101);
const firstSeed = navigationSummary(placementSummary, 101);
await replyHighlight("replace", 101, placementSummary, firstSeed);
const firstRange = navigationSummary(firstSeed, 102, 101, 2);
await replyHighlight("extend", 102, firstSeed, firstRange);
assert.equal(placementReview.stagedRevision, null, "neither mutation alone can confirm marks");
await paintRange(firstRange, [101, 102]);
assert.equal(placementReview.localNodeId, placementNode(102));
assert.equal(placementReview.message, null);

// Ctrl and Ctrl+Shift extend a staged set directly. The host owns the disjoint membership.
navigationCallbacks.onHighlight(placementReview, "toggle", placementNode(110), false, undefined, 102, placementNode(102));
const toggled = navigationSummary(firstRange, 110, 110, 3);
await replyHighlight("toggle", 110, firstRange, toggled);
await paintRange(toggled, [101, 102, 110]);
navigationCallbacks.onHighlight(placementReview, "add-range", placementNode(112), false, undefined, 110, placementNode(110));
const disjoint = navigationSummary(toggled, 112, 110, 5);
await replyHighlight("add-range", 112, toggled, disjoint);
await paintRange(disjoint, [101, 102, 110, 111, 112]);

// Leave the range, scroll, then select a row still marked by the server.
{
  const before = planWindows.length;
  const selections = planSelections.length;
  focusPlanRow(111, 112);
  assert.equal(placementReview.stagedRevision, null);
  navigationCallbacks.onWindow(placementReview, 96);
  await until(() => planWindows.length === before + 1);
  const reread = placementWindow(disjoint, 96, [101, 102, 110, 111, 112]);
  planWindows.at(-1).resolve(reread);
  await until(() => placementReview.window === reread);
  assert.equal(placementReview.localNodeId, placementNode(111));
  assert.equal(placementReview.stagedRevision, null);
  const details = planDetails.length;
  checkPlanRow(111);
  await until(() => planSelections.length === selections + 1);
  assert.deepEqual(calls.at(-1), ["select-plan", placementTaskId, 0, 0, placementNode(111), false]);
  const selected = {...disjoint, selection_revision: 1};
  planSelections.at(-1).resolve(selected);
  await until(() => planWindows.length === before + 2);
  planWindows.at(-1).resolve(placementWindow(selected, 96, [101, 102, 110, 111, 112]));
  await until(() => placementReview.pending === null);
  assert.equal(planDetails.length, details + 1, "Space before debounce still reads the landed row");
  assert.equal(placementReview.stagedRevision, null, "a selection cannot restore the abandoned set");
  assert.equal(planSelections.length, selections + 1);
}

// Ctrl after departure seeds a fresh set even with old marks in the page.
const afterSelection = placementReview.summary;
navigationCallbacks.onHighlight(placementReview, "toggle", placementNode(120), false, undefined, 111, placementNode(111));
const nextSeed = navigationSummary(afterSelection, 111);
await replyHighlight("replace", 111, afterSelection, nextSeed);
const nextRange = navigationSummary(nextSeed, 120, 120, 2);
await replyHighlight("toggle", 120, nextSeed, nextRange);
await paintRange(nextRange, [111, 120], 96);

// Space during a pending Shift uses the displayed revision. A conflict never retries it.
{
  const selections = planSelections.length;
  const windows = planWindows.length;
  navigationCallbacks.onHighlight(placementReview, "extend", placementNode(121), true, 121, 120);
  await until(() => planHighlights.length === answeredHighlights + 1);
  checkPlanRow(120);
  const later = navigationSummary(nextRange, 121, 120, 2);
  await replyHighlight("extend", 121, nextRange, later);
  await until(() => planSelections.length === selections + 1);
  assert.deepEqual(calls.at(-1), ["select-highlighted", placementTaskId, 0, nextRange.highlight_revision, 1, false]);
  const refused = {...later, disposition: "conflict"};
  planSelections.at(-1).resolve(refused);
  await until(() => planWindows.length === windows + 1);
  planWindows.at(-1).resolve(placementWindow(refused, 96, [120, 121]));
  await until(() => placementReview.pending === null);
  assert.match(wording(placementReview.message), /Highlight the intended items again/);
  assert.equal(planSelections.length, selections + 1);
}

// Ctrl after Escape starts with only the clicked row. An active row alone
// does not count as a local highlight.
{
  const displayed = placementReview.summary;
  navigationCallbacks.onHighlight(placementReview, "clear", null);
  navigationCallbacks.onHighlight(placementReview, "toggle", placementNode(119), false, undefined, 120, placementNode(120));
  const clicked = navigationSummary(displayed, 119);
  await replyHighlight("replace", 119, displayed, clicked);
  await paintRange(clicked, [119], 96);
}

// Focusing a different checkbox moves the origin of a new Shift-click.
{
  const displayed = placementReview.summary;
  navigationCallbacks.onHighlight(placementReview, "extend", placementNode(124), false, undefined, 123, placementNode(123));
  const seeded = navigationSummary(displayed, 123);
  await replyHighlight("replace", 123, displayed, seeded);
  const extended = navigationSummary(seeded, 124, 123, 2);
  await replyHighlight("extend", 124, seeded, extended);
  await paintRange(extended, [123, 124], 96);
}

// Detached origin: after Escape the table keeps its active row, outside this page.
{
  const displayed = placementReview.summary;
  const windows = planWindows.length;
  navigationCallbacks.onHighlight(placementReview, "clear", null);
  await turns();
  assert.equal(placementReview.stagedRevision, null);
  assert.equal(placementReview.localNodeId, null);
  assert.equal(planHighlights.length, answeredHighlights);
  assert.equal(planWindows.length, windows);
  navigationCallbacks.onHighlight(placementReview, "extend", placementNode(96), true, 96, 95);
  await until(() => planWindows.length === windows + 1);
  assert.equal(calls.at(-1)[0], "plan-window");
  planWindows.at(-1).resolve(placementWindow(displayed, calls.at(-1)[3]));
  const seeded = navigationSummary(displayed, 95);
  await replyHighlight("replace", 95, displayed, seeded);
  const extended = navigationSummary(seeded, 96, 95, 2);
  await replyHighlight("extend", 96, seeded, extended);
  await paintRange(extended, [95, 96], 96);
}

// Shift reaches across a page boundary through one lookup and one confirmed range paint.
{
  const previous = placementReview.summary;
  const before = planWindows.length;
  navigationCallbacks.onHighlight(placementReview, "extend", null, true, 95, 96);
  await until(() => planWindows.length === before + 1);
  assert.deepEqual(calls.at(-1), ["plan-window", placementTaskId, 0, 63, 256]);
  planWindows.at(-1).resolve(placementWindow(previous, 63, [95, 96]));
  const moved = navigationSummary(previous, 95);
  await replyHighlight("extend", 95, previous, moved);
  await paintRange(moved, [95], 63);
  assert.equal(placementReview.keyboardRevealWindow, placementReview.window);
}

// A loaded step supersedes an admitted extension. Its late receipt cannot restore the range.
{
  const previous = placementReview.summary;
  const before = planWindows.length;
  navigationCallbacks.onHighlight(placementReview, "extend", placementNode(96), true, 96, 95);
  await until(() => planHighlights.length === answeredHighlights + 1);
  focusPlanRow(100, 95);
  const retired = navigationSummary(previous, 96, 95, 2);
  await replyHighlight("extend", 96, previous, retired);
  await placementReview.highlightQueue;
  assert.equal(placementReview.localNodeId, placementNode(100));
  assert.equal(placementReview.stagedRevision, null);
  assert.equal(planWindows.length, before, "a superseded reply cannot start a read");
  assert.equal(planHighlights.length, answeredHighlights);

  // The next range uses the retired revision only to replace its membership.
  navigationCallbacks.onHighlight(placementReview, "extend", placementNode(101), true, 101, 100);
  const seeded = navigationSummary(retired, 100);
  await replyHighlight("replace", 100, retired, seeded);
  const moved = navigationSummary(seeded, 101, 100, 2);
  await replyHighlight("extend", 101, seeded, moved);
  await until(() => planWindows.length === before + 1);
  planWindows.at(-1).resolve(placementWindow(navigationSummary(moved, 102), 63, [102]));
  await placementReview.highlightQueue;
  assert.equal(placementReview.stagedRevision, null, "a mismatched report and page cannot stage selection");
  assert.equal(placementReview.summary, previous);
  assert.equal(placementReview.reload?.message.code, "highlight_unavailable");
}

const auxiliaryTaskId = "task-" + "6".repeat(32);
const originalExecutionId = "7".repeat(32);
const auxiliarySessionId = "8".repeat(32);
const auxiliaryPlanId = "9".repeat(32);
const auxiliaryRequestId = "c".repeat(32);
const auxiliaryOpenBase = planOpens.length;
const auxiliaryWindowBase = planWindows.length;
const auxiliaryTask = await showListed({
  task_id: auxiliaryTaskId, session_id: auxiliarySessionId, session_state: "active",
  session_released: false, task_kind: "sync-plan", request_id: auxiliaryRequestId,
  plan_request_id: auxiliaryPlanId, session_kind: "verify", execution_session_id: originalExecutionId,
});
// The rail remains visible when its task pages are hidden.
const updateRail = step => drains.get(auxiliaryTaskId).acceptUpdate(pageSnapshot(auxiliaryTaskId, auxiliarySessionId, {
  lifecycle_state: "running", phase: "verify", session_progress: "continuation",
  presentation: { value: step * 2, determinate: true, indeterminate: false, items_done: step, items_total: 50,
    throughput_bytes_per_second: null, eta_seconds: null },
}));
let railDone = 0;
updateRail(railDone);
for (const page of ["draft", "settings", "history", "locations", "database"]) {
  if (page === "draft") {
    probe.select(TASK_B);
    globalThis.planReviewHarness.callbacks.onEditSetup(probe.task(TASK_B), null);
    await turns();
  } else if (page === "settings") probe.settings();
  else if (page === "history") probe.history();
  else globalThis.taskHarness.recordPages.onSelect(page);
  const detail = () => walk(taskButton(auxiliaryTask.label)).find(
    node => node.classList.values.has("nami-task-card__status")).textContent;
  const previous = detail();
  const heard = calls.length;
  for (let step = 1; step <= 5; step += 1) updateRail(++railDone);
  await advanceClock(249);
  assert.equal(detail(), previous, page);
  await advanceClock(1);
  assert.equal(detail(), railDone + " of 50.", page);
  assert.equal(probe.page, page);
  assert.equal(calls.length, heard, "hidden reviews do not read or Follow");
}
updateRail(++railDone);
assert.equal(executionPaints.size, 1);
probe.select(auxiliaryTaskId);
assert.equal(executionPaints.size, 0, "navigation has already painted the rail");
await until(() => planOpens.length === auxiliaryOpenBase + 1);
const auxiliaryPlan = planSummary({
  task_id: auxiliaryTaskId, request_id: auxiliaryPlanId, selection_state: "committed",
  execution: { ...committedReview.execution, session_id: originalExecutionId },
});
planOpens[auxiliaryOpenBase].resolve(auxiliaryPlan);
await until(() => planWindows.length === auxiliaryWindowBase + 1);
planWindows[auxiliaryWindowBase].resolve(planWindow(auxiliaryPlan));
await until(() => auxiliaryTask.review.review !== null);
assert.equal(auxiliaryTask.snapshot.requestId, auxiliaryRequestId);
assert.equal(auxiliaryTask.snapshot.planRequestId, auxiliaryPlanId);
assert.equal(auxiliaryTask.snapshot.executionSessionId, originalExecutionId);
assert.equal(originalExecutionFact(auxiliaryTask).planRequestId, auxiliaryPlanId,
  "reconstruction observes original execution facts under the retained Plan identity");
assert.equal(originalExecutionFact(auxiliaryTask).execution.session_id, originalExecutionId);
assert.equal(auxiliaryTask.review.reviewSessionId, originalExecutionId);
assert.equal(auxiliaryTask.review.review.summary.request_id, auxiliaryPlanId);
assert.equal(selectTaskExecution(auxiliaryTask).execution.session_id, originalExecutionId);
const reportedExecution = (result) => taskWith(auxiliaryTask, {originalExecutionFact: {
  ...originalExecutionFact(auxiliaryTask),
  execution: {...originalExecutionFact(auxiliaryTask).execution, result}}});
assert.equal(selectTaskExecution(reportedExecution({disposition: "run", canceled: false, headline: "failed"})).sessionState,
  "failed", "a later session reads the execution session's state from its reported result");
assert.equal(taskStatusDigest(auxiliaryTask).title, "Verifying");
drains.get(auxiliaryTaskId).acceptRefusal(new Error("auxiliary updates stopped"));
const auxiliaryError = auxiliaryTask.causes.error;
assert.equal(auxiliaryError.code, "task_updates_stopped_close");
const auxiliaryReloadBase = planOpens.length;
const auxiliaryReloadWindowBase = planWindows.length;
const auxiliaryOriginalFact = originalExecutionFact(auxiliaryTask);
probe.pages.plan.onReloadPlan(auxiliaryTask);
await until(() => planOpens.length === auxiliaryReloadBase + 1);
planOpens[auxiliaryReloadBase].resolve(auxiliaryPlan);
await until(() => planWindows.length === auxiliaryReloadWindowBase + 1);
planWindows[auxiliaryReloadWindowBase].resolve(planWindow(auxiliaryPlan));
await until(() => !auxiliaryTask.review.reviewLoading);
assert.equal(auxiliaryTask.causes.error, auxiliaryError,
  "an original Plan reload cannot clear current auxiliary recovery feedback");
assert.equal(originalExecutionFact(auxiliaryTask), auxiliaryOriginalFact,
  "an equal-revision reload does not replace original execution facts with auxiliary activity");
const planDisposeBase = globalThis.planReviewHarness.disposeCount;
const planParent = globalThis.planReviewHarness.element.parentNode;
{
  // app.js owns the task function view model; the title strip's selector renders it.
  const taskFunctions = globalThis.taskHarness.taskFunctionOptions;
  const option = (id, label, available, current, reason = null) => ({ id, label, available, current, reason });
  // Reasons on the Plan page's normal view; routing cases at the end of this probe.
  const unrun = taskFixture({ taskKind: "sync-plan", workPane: "plan", executionExists: false, executionSessionId: null });
  assert.deepEqual(taskFunctions(unrun),
    [option("plan", "Sync", true, true), option("verify", "Integrity", false, false, "This plan has not run yet")]);
  const running = taskWith(unrun, { executionExists: true, executionSessionId: "1".repeat(32),
    sessionKind: "sync-execution", sessionState: "active", sessionReleased: false, linkedVerificationStarted: false });
  assert.deepEqual(taskFunctions(running)[1],
    option("verify", "Integrity", false, false, "This plan is still running"));
  for (const sessionState of ["completed", "canceled", "failed"]) {
    assert.deepEqual(taskFunctions(taskWith(running, { sessionState }))[1],
      option("verify", "Integrity", false, false, "Available once this run is released"),
      `a ${sessionState} run waits for release`);
  }
  assert.equal(taskFunctions(taskWith(running, { linkedVerificationStarted: true }))[1].available, true);
  assert.equal(taskFunctions(taskWith(running, { sessionReleased: true }))[1].available, true);
  assert.deepEqual(taskFunctions(auxiliaryTask),
    [option("plan", "Sync", true, true), option("verify", "Integrity", true, false)]);
  // An inventory-only task keeps Sync, unavailable with its reason.
  const inventoryOnly = taskFixture({ taskKind: "inventory", sessionKind: "inventory", sessionReleased: true,
    workPane: "plan", form: null });
  assert.deepEqual(taskFunctions(inventoryOnly),
    [option("plan", "Sync", false, false, "This task has no sync plan"), option("verify", "Integrity", true, true)],
    "an inventory-only task's Sync is unavailable with its reason");
  // The shell renders that model into the one strip selector while a review page shows.
  assert.equal(titleSelector.hidden, false, "a task review page shows the title strip's selector");
  assert.deepEqual(globalThis.taskHarness.selector.options, taskFunctions(auxiliaryTask));
}
// A choice goes through the pane switch; the strip's selector is the same
// element on either page, so focus on it survives the page swap.
const selectorElement = globalThis.taskHarness.selector.element;
const pagesSelector = globalThis.taskHarness.recordPages.element;
assert.deepEqual(titleSelector.children, [selectorElement, pagesSelector, globalThis.setupSelector],
  "the shell renders each selector once, in the strip");
assert.deepEqual([selectorElement.hidden, pagesSelector.hidden, globalThis.setupSelector.hidden], [false, true, true],
  "only the task's selector shows on a task review page");
document.activeElement = selectorElement;
globalThis.taskHarness.selector.onSelect("verify");
assert.equal(document.activeElement, selectorElement, "a focused selector stays focused on the page it opens");
assert.deepEqual(titleSelector.children, [selectorElement, pagesSelector, globalThis.setupSelector]);
assert.equal(titleSelector.hidden, false, "the Integrity page shows the selector too");
assert.deepEqual(globalThis.taskHarness.selector.options.map((option) => [option.id, option.current]),
  [["plan", false], ["verify", true]], "the selector marks the function now shown");
document.activeElement = settings;
assert.equal(auxiliaryTask.review.workPane, "verify");
assert.equal(globalThis.inventoryReviewHarness.reviewRenders.at(-1), auxiliaryTask);
assert.equal(globalThis.planReviewHarness.element.parentNode, planParent,
  "Verify keeps the same-task Plan viewport mounted");
assert.equal(globalThis.planReviewHarness.element.hidden, true);
const inventoryParent = globalThis.inventoryReviewHarness.element.parentNode;
globalThis.taskHarness.selector.onSelect("plan");
assert.equal(document.activeElement, settings, "a switch from elsewhere leaves focus alone");
delete document.activeElement;
assert.equal(auxiliaryTask.review.workPane, "plan");
assert.equal(globalThis.planReviewHarness.element.parentNode, planParent);
assert.equal(globalThis.planReviewHarness.element.hidden, false);
assert.equal(globalThis.inventoryReviewHarness.element.parentNode, inventoryParent,
  "Plan keeps the same-task Verify viewport mounted");
assert.equal(globalThis.inventoryReviewHarness.element.hidden, true);
assert.equal(globalThis.planReviewHarness.disposeCount, planDisposeBase,
  "same-task Plan and Verify navigation preserves the Plan renderer state");
await turns();
drains.get(auxiliaryTaskId).acceptUpdate(pageSnapshot(auxiliaryTaskId, auxiliarySessionId, {
  lifecycle_state: "running", active_item: { item_id: "f".repeat(32), item_type: "operation" },
}));
const auxiliaryAnchorBase = planAnchors.length;
globalThis.planReviewHarness.callbacks.onNavigateCurrent(auxiliaryTask.review.review, false);
await turns();
assert.equal(planAnchors.length, auxiliaryAnchorBase,
  "current auxiliary operation cannot become an original Plan follow target");
// Fast NOOP execution follows one latest cursor per paint tick and lands on
// the final operation even when terminal delivery precedes the next tick.
const noopTaskId = "task-" + "01".repeat(16);
const noopSessionId = "02".repeat(16);
const noopRequestId = "03".repeat(16);
const noopOperation = (index) => index.toString(16).padStart(32, "0");
const noopSummary = planSummary({task_id: noopTaskId, request_id: noopRequestId,
  selection_state: "committed", visible_row_count: 2048,
  execution: {...committedReview.execution, session_id: noopSessionId}});
const noopWindow = (offset, result = null, sessionId = noopSessionId) => ({
  ...executionWindow(noopSummary, offset, result === null ? 1 : 2, result),
  rows: Array.from({length: Math.min(5, 2048 - offset)}, (_, index) => ({
    ...executionWindow(noopSummary, offset, result === null ? 1 : 2, result).rows[0],
    node_id: `node-${noopOperation(offset + index)}`, operation_id: noopOperation(offset + index),
    visible_index: offset + index, operation_kind: "noop", presentation_kind: "noop",
  })),
  execution: {...executionWindow(noopSummary, offset, result === null ? 1 : 2, result).execution,
    session_id: sessionId},
});
const noopOpenBase = planOpens.length;
const noopInitialWindowBase = planWindows.length;
const noopTask = await showListed({task_id: noopTaskId,
  session_id: noopSessionId, session_state: "active", session_released: false,
  task_kind: "sync-plan", session_kind: "sync-execution", request_id: noopRequestId,
  plan_request_id: noopRequestId});
probe.select(noopTaskId);
await until(() => planOpens.length === noopOpenBase + 1);
planOpens.at(-1).resolve(noopSummary);
await until(() => planWindows.length === noopInitialWindowBase + 1);
planWindows.at(-1).resolve(noopWindow(0));
await until(() => noopTask.review.review !== null && !noopTask.review.reviewLoading);
const noopDrain = drains.get(noopTaskId);
noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId, {phase: "execute"}));
await until(() => planWindows.length === noopInitialWindowBase + 2);
planWindows.at(-1).resolve(noopWindow(0));
await until(() => !noopTask.review.executionWindowRefreshRunning);
noopTask.review.review.follow.enabled = true;
deferAnchor = true;
const enabledBurstPaintBase = reviewRenders.length;
const enabledBurstAnchorBase = planAnchors.length;
const enabledBurstWindowBase = planWindows.length;
for (let index = 1; index <= 20; index += 1) {
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase: "execute", last_settled_operation_id: noopOperation(index)}));
}
assert.equal(reviewRenders.length, enabledBurstPaintBase, "enabled Follow does not repaint each fast NOOP");
assert.equal(planAnchors.length, enabledBurstAnchorBase, "enabled Follow waits for the presentation tick before locating NOOPs");
assert.equal(planWindows.length, enabledBurstWindowBase, "enabled Follow does not request per-NOOP windows");
flushExecutionPaint();
await until(() => planAnchors.length === enabledBurstAnchorBase + 1);
assert.deepEqual(calls.at(-1), ["plan-operation-anchor", noopTaskId, noopSessionId,
  noopSummary.view_revision, noopOperation(20)], "one tick locates only the latest settled NOOP");
assert.equal(planWindows.length, enabledBurstWindowBase,
  "ordinary paint admits Follow before an old-viewport refresh can start");
planAnchors.at(-1).resolve({disposition: "current", index: 1023});
await until(() => planWindows.length === enabledBurstWindowBase + 1);
planWindows.at(-1).resolve(noopWindow(1019));
await until(() => noopTask.review.review.followRead == null);
if (noopTask.review.executionWindowRefreshRunning) {
  await until(() => planWindows.length === enabledBurstWindowBase + 2);
  planWindows.at(-1).resolve(noopWindow(1019));
  await until(() => !noopTask.review.executionWindowRefreshRunning);
}
assert.equal(noopTask.review.review.follow.scrollOffset, 1019);
assert.equal(planAnchors.length, enabledBurstAnchorBase + 1, "the NOOP burst has one automatic anchor lookup");
assert.equal(planWindows.length, enabledBurstWindowBase + 1,
  "Follow's authoritative window satisfies unchanged dirty demand without a duplicate refresh");
assert.equal(noopTask.review.executionWindowDirty, false);
assert.equal(noopTask.review.planReads.foregroundReaders, 0);
assert.ok(reviewRenders.length <= enabledBurstPaintBase + 4, "the NOOP burst paints only bounded tick/read settlements");

// A cached target does not take the read lane: its dirty overlay must still
// refresh on this tick without a later event or a forced scroll.
noopTask.review.review.follow.scrollOffset = null;
const cachedTickWindows = planWindows.length;
const cachedTickAnchors = planAnchors.length;
noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
  {phase: "execute", last_settled_operation_id: noopOperation(20)}));
flushExecutionPaint();
await until(() => planWindows.length === cachedTickWindows + 1);
assert.equal(planAnchors.length, cachedTickAnchors);
planWindows.at(-1).resolve(noopWindow(1019));
await until(() => !noopTask.review.executionWindowRefreshRunning);
assert.equal(noopTask.review.executionWindowDirty, false, "cached Follow cannot strand dirty demand");
assert.equal(noopTask.review.review.follow.scrollOffset, null, "cached automatic Follow preserves within-window scroll");

// An open item can remain focused when Follow scrolls the window away.
{
  const review = noopTask.review.review;
  const previous = review.summary;
  const open = noopWindow(7);
  open.rows.length = 1;
  const row = open.rows[0];
  row.operation_kind = "copy";
  row.execution.evidence = {state:"recorded-copy", content:{digest:"b".repeat(32)}};
  const priorFocus = review.localNodeId;
  const priorDetail = review.planDetail;
  review.localNodeId = row.node_id;
  review.planDetail = {nodeId: row.node_id, viewRevision:previous.view_revision};
  globalThis.planReviewHarness.details.expanded = true;
  const base = planWindows.length;
  globalThis.taskHarness.watchChecksums(null);
  globalThis.taskHarness.watchChecksums(noopTask);
  const anchors = planAnchors.length;
  noopTask.review.cadence.automaticReadAt = clock + 10000;
  await advanceClock(10500);
  assert.equal(planAnchors.length, anchors + 1);
  planAnchors.at(-1).resolve({disposition:"current", view_revision:previous.view_revision, node_id:row.node_id, index:7});
  await turns();
  assert.equal(planWindows.length, base + 2);
  assert.deepEqual(calls.at(-1).slice(-2), [7, 1]);
  planWindows[base].resolve(noopWindow(1019));
  planWindows[base + 1].resolve(open);
  await until(() => !noopTask.review.executionWindowRefreshRunning);
  await until(() => review.planDetail.liveRow != null);
  assert.equal(review.planDetail.liveRow.execution.evidence.content.digest, "b".repeat(32));
  assert.equal(review.window.offset, 1019);
  assert.equal(review.follow.scrollOffset, null);
  globalThis.planReviewHarness.details.expanded = false;
  review.localNodeId = priorFocus;
  review.planDetail = priorDetail;
}

{
  noopTask.review.cadence.automaticReviewAt = clock;
  noopTask.review.cadence.automaticReadAt = clock;
  const anchors = planAnchors.length;
  const paints = reviewRenders.length;
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1500)}));
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1501)}));
  await advanceClock(249);
  assert.equal(reviewRenders.length, paints, "Plan progress waits through 249ms");
  await advanceClock(1);
  assert.ok(reviewRenders.length > paints, "Plan progress paints locally at 250ms");
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1501)}));
  await advanceClock(249);
  assert.equal(planAnchors.length, anchors, "Plan different-window demand waits through 499ms");
  await advanceClock(1);
  assert.equal(planAnchors.length, anchors + 1);
  assert.equal(calls.at(-1).at(-1), noopOperation(1501));
  // The latest target is unchanged. The late window dispatch, not
  // the original anchor lookup, starts the next full-read interval.
  await advanceClock(300);
  planAnchors.at(-1).resolve({disposition:"current", index:1501});
  await turns();
  planWindows.at(-1).resolve(noopWindow(1497));
  await turns();
  const windows = planWindows.length;
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1500)}));
  await advanceClock(249);
  assert.equal(planWindows.length, windows, "Plan loaded refresh waits through 249ms");
  await advanceClock(1);
  assert.equal(planWindows.length, windows, "loaded Plan paints at 250ms without a full read");
  assert.equal(noopTask.review.review.follow.anchorIndex, 1500, "exact loaded Plan cursor lands locally at 250ms");
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1500)}));
  await advanceClock(249);
  assert.equal(planWindows.length, windows, "late automatic window dispatch retains its own 500ms budget");
  await advanceClock(1);
  assert.equal(planWindows.length, windows + 1);
  assert.equal(planAnchors.length, anchors + 1);
  planWindows.at(-1).resolve(noopWindow(1497));
  await turns();

  // A read tick with no newer local facts paints only its eventual receipt.
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1500)}));
  await advanceClock(250);
  const paintedLocal = reviewRenders.length;
  const beforeReadOnlyTick = planWindows.length;
  await advanceClock(250);
  assert.equal(planWindows.length, beforeReadOnlyTick + 1);
  assert.equal(reviewRenders.length, paintedLocal, "read dispatch does not repaint unchanged local facts");
  planWindows.at(-1).resolve(noopWindow(1497));
  await turns();
  assert.equal(reviewRenders.length, paintedLocal + 1, "read receipt paints its new rows once");

  const heldReaderRelease = noopTask.review.planReads.beginForeground();
  const heldWindows = planWindows.length;
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1500)}));
  await advanceClock(500);
  assert.equal(planWindows.length, heldWindows, "foreground custody blocks the automatic full read");
  assert.equal(noopTask.review.executionWindowDirty, true, "blocked read retains latest demand");
  heldReaderRelease();
  await advanceClock(499);
  assert.equal(planWindows.length, heldWindows, "foreground release preserves the bounded opportunity clock");
  await advanceClock(1);
  assert.equal(planWindows.length, heldWindows + 1);
  planWindows.at(-1).resolve(noopWindow(1497));
  await turns();

  // Hold an obsolete target past the next read opportunity. The latest
  // evidence still refreshes, but neither missed target owes a jump.
  const delayedAnchors = planAnchors.length;
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1800)}));
  await advanceClock(500);
  assert.equal(planAnchors.length, delayedAnchors + 1);
  const paintsWhileReading = reviewRenders.length;
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(200)}));
  await advanceClock(300);
  assert.ok(reviewRenders.length > paintsWhileReading, "a slow anchor read cannot delay local progress painting");
  await advanceClock(200);
  const stalledWindows = planWindows.length;
  noopTask.review.review.follow.scrollOffset = null;
  planAnchors.at(-1).resolve({disposition:"current", index:1800});
  await turns();
  await advanceClock(500);
  assert.equal(planAnchors.length, delayedAnchors + 1, "a busy tick schedules no successor anchor");
  assert.equal(planWindows.length, stalledWindows + 1);
  assert.deepEqual(calls.at(-1), ["plan-window", noopTaskId, noopSummary.view_revision, 1497, 256]);
  planWindows.at(-1).resolve(noopWindow(1497));
  await advanceClock(1000);
  assert.equal(planAnchors.length, delayedAnchors + 1);
  assert.equal(noopTask.review.review.follow.scrollOffset, null);
  assert.equal(noopTask.review.executionWindowDirty, false);

  const failuresBefore = planAnchors.length;
  noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
    {phase:"execute", last_settled_operation_id:noopOperation(1900)}));
  await advanceClock(500);
  assert.equal(planAnchors.length, failuresBefore + 1);
  planAnchors.at(-1).reject(new Error("unavailable"));
  await turns();
  const replayWindows = planWindows.length;
  await advanceClock(500);
  assert.equal(planWindows.length, replayWindows + 1, "failed Plan Follow releases background demand once");
  planWindows.at(-1).resolve(noopWindow(1497));
  await turns();
  await advanceClock(2000);
  assert.equal(planAnchors.length, failuresBefore + 1, "Plan background replay does not manufacture Follow retries");
  assert.equal(noopTask.review.executionWindowDirty, false);
}

const terminalNoopResult = executionResult({headline: "all-noop"});
// Pause crosses the read deadline immediately. A gesture skips the
// relocation, while the paused result window still refreshes.
{
  const review = noopTask.review.review;
  const publish = (lifecycle, index) => noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId, {phase: "execute", lifecycle_state: lifecycle,
      last_settled_operation_id: noopOperation(index)}));
  const anchors = planAnchors.length;
  const windows = planWindows.length;
  globalThis.planReviewHarness.traveling = true;
  publish("paused", 1600);
  assert.equal(planAnchors.length, anchors, "no automatic jump during a gesture at pause");
  await until(() => planWindows.length === windows + 1);
  planWindows.at(-1).resolve(noopWindow(1497));
  globalThis.planReviewHarness.traveling = false;
  await advanceClock(1000);
  assert.equal(planAnchors.length, anchors, "ending travel cannot retry the paused landing");
  assert.equal(review.follow.scrollOffset, null);
  assert.equal(noopTask.review.executionWindowDirty, false);
  globalThis.planReviewHarness.callbacks.onNavigateCurrent(review, false);
  assert.equal(planAnchors.length, anchors + 1, "Go remains available while paused");
  planAnchors.at(-1).resolve({ disposition:"current", index:1600 });
  await until(() => planWindows.length === windows + 2);
  planWindows.at(-1).resolve(noopWindow(1596));
  await until(() => review.followRead == null);
  assert.equal(review.follow.scrollOffset, 1596);
  assert.equal(review.follow.scrollExplicit, true);
  review.follow.scrollOffset = null;
  publish("running", 1600);
  await until(() => planWindows.length === windows + 3);
  planWindows.at(-1).resolve(noopWindow(1596));
  await turns();
  publish("paused", 1700);
  assert.equal(planAnchors.length, anchors + 2, "idle pause can relocate immediately");
  planAnchors.at(-1).resolve({ disposition:"current", index:1700 });
  await until(() => planWindows.length === windows + 4);
  planWindows.at(-1).resolve(noopWindow(1696));
  await until(() => review.followRead == null);
  assert.deepEqual([review.follow.scrollOffset, review.follow.scrollExplicit], [1696, false]);
  review.follow.scrollOffset = null;
  publish("running", 1700);
  await until(() => planWindows.length === windows + 5);
  planWindows.at(-1).resolve(noopWindow(1696));
  await turns();
}
const terminalNoopAnchorBase = planAnchors.length;
const terminalNoopWindowBase = planWindows.length;
noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
  {phase: "execute", lifecycle_state: "running", last_settled_operation_id: noopOperation(2047)}));
assert.equal(executionPaints.size, 1);
noopDrain.acceptUpdate(pageSnapshot(noopTaskId, noopSessionId,
  {session_state: "completed", last_settled_operation_id: noopOperation(2047),
    terminal_result: terminalNoopResult}));
assert.equal(executionPaints.size, 0, "terminal delivery retires the outstanding ordinary paint");
await until(() => planAnchors.length === terminalNoopAnchorBase + 1);
assert.deepEqual(calls.at(-1), ["plan-operation-anchor", noopTaskId, noopSessionId,
  noopSummary.view_revision, noopOperation(2047)], "terminal delivery follows the final NOOP identity");
planAnchors.at(-1).resolve({disposition: "current", index: 2047});
await until(() => planWindows.length === terminalNoopWindowBase + 1);
planWindows.at(-1).resolve(noopWindow(2043, terminalNoopResult));
await until(() => noopTask.review.review.followRead == null);
if (noopTask.review.executionWindowRefreshRunning) {
  await until(() => planWindows.length === terminalNoopWindowBase + 2);
  planWindows.at(-1).resolve(noopWindow(2043, terminalNoopResult));
  await until(() => !noopTask.review.executionWindowRefreshRunning);
}
assert.equal(noopTask.review.review.follow.scrollOffset, 2043, "terminal all-NOOP execution lands on its last row");
assert.equal(noopTask.review.review.window.offset, 2043);
assert.equal(noopTask.review.review.window.rows.at(-1).operation_id, noopOperation(2047),
  "the final adopted window contains the last processed row");
assert.equal(noopTask.snapshot.executionPresentation.activeItem, null);

// A release reload cannot override a newer manual viewport gesture.
const noopReleaseOpenBase = planOpens.length;
const noopReleaseWindowBase = planWindows.length;
const noopReleaseAnchorBase = planAnchors.length;
noopDrain.acceptRelease(noopTaskId, noopSessionId);
await until(() => planOpens.length === noopReleaseOpenBase + 1);
globalThis.planReviewHarness.callbacks.onFollowOverride(noopTask.review.review);
globalThis.planReviewHarness.callbacks.onWindow(noopTask.review.review, 256, () => true);
await until(() => planWindows.length === noopReleaseWindowBase + 1);
planWindows.at(-1).resolve(noopWindow(256, terminalNoopResult));
await until(() => noopTask.review.review.window.offset === 256);
planOpens.at(-1).resolve({...noopSummary, execution: {...noopSummary.execution, result: terminalNoopResult}});
await until(() => planWindows.length === noopReleaseWindowBase + 2);
planWindows.at(-1).resolve(noopWindow(0, terminalNoopResult));
await until(() => !noopTask.review.reviewLoading);
if (noopTask.review.executionWindowRefreshRunning) {
  await until(() => planWindows.length === noopReleaseWindowBase + 3);
  planWindows.at(-1).resolve(noopWindow(256, terminalNoopResult));
  await until(() => !noopTask.review.executionWindowRefreshRunning);
}
assert.equal(noopTask.review.review.window.offset, 256, "release reload preserves newer user viewport navigation");
assert.equal(noopTask.review.review.follow.enabled, false);
assert.equal(planAnchors.length, noopReleaseAnchorBase, "release reload does not re-enable automatic landing");

// A late location and a terminal update each race a user's viewport.
// Holding the anchor across release must leave final evidence readable.
for (const scenario of ["gesture", "release"]) {
  const session = (scenario === "gesture" ? "41" : "42").repeat(16);
  const id = `task-${session}`;
  const summary = {...noopSummary, task_id:id, execution:{...noopSummary.execution, session_id:session}};
  const task = await showListed({ task_id:id, session_id:session, session_state:"active", session_released:false,
    task_kind:"sync-plan", session_kind:"sync-execution", request_id:session, plan_request_id:noopRequestId });
  const drain = drains.get(id);
  const windows = planWindows.length;
  const anchors = planAnchors.length;
  const selections = planSelections.length;
  probe.select(id);
  planOpens.at(-1).resolve(summary);
  await until(() => planWindows.length === windows + 1);
  planWindows.at(-1).resolve(noopWindow(0, null, session));
  await until(() => !task.review.reviewLoading);
  const review = task.review.review;
  review.activeNodeId = review.window.rows[0].node_id;
  const current = review.activeNodeId;
  const focus = document.activeElement = selectorElement;
  drain.acceptUpdate(pageSnapshot(id, session, {phase:"execute",
    lifecycle_state:"running", last_settled_operation_id:noopOperation(700)}));
  await until(() => planAnchors.length === anchors + 1);
  const anchor = planAnchors.at(-1);
  drain.acceptUpdate(pageSnapshot(id, session, {phase:"execute",
    lifecycle_state:"running", last_settled_operation_id:noopOperation(800)}));
  if (scenario === "gesture") {
    globalThis.planReviewHarness.traveling = true;
    globalThis.planReviewHarness.callbacks.onFollowOverride(review, 256, 260);
    globalThis.planReviewHarness.callbacks.onWindow(review, 256);
    anchor.resolve({disposition:"current", index:700});
    await until(() => planWindows.length === windows + 2);
    assert.deepEqual(calls.at(-1), ["plan-window", id, summary.view_revision, 256, 256]);
    planWindows.at(-1).resolve(noopWindow(256, null, session));
    await until(() => !task.review.planReads.busy);
    assert.equal(review.window.offset, 256);
    assert.equal(review.follow.enabled, false);
    // Start the terminal gesture with Follow on so the gesture alone
    // suppresses the automatic jump.
    review.follow.enabled = true;
  }
  const terminalWindows = planWindows.length;
  drain.acceptUpdate(pageSnapshot(id, session, {session_state:"completed", last_settled_operation_id:noopOperation(2047),
      terminal_result:terminalNoopResult}));
  const offset = review.window.offset;
  if (scenario === "release") {
    const opens = planOpens.length;
    drain.acceptRelease(id, session);
    await until(() => planOpens.length === opens + 1);
    planOpens.at(-1).resolve({...summary, execution:{...summary.execution, result:terminalNoopResult}});
  }
  await until(() => planWindows.length === terminalWindows + 1);
  assert.deepEqual(calls.filter(([name]) => name === "plan-window").at(-1),
    ["plan-window", id, summary.view_revision, offset, 256], "terminal evidence follows the user's viewport");
  if (scenario === "release") {
    assert.deepEqual(calls.at(-1), ["plan-anchor", id, summary.view_revision, current]);
    planAnchors.at(-1).resolve({disposition:"current", node_id:current, index:0});
  }
  planWindows.at(-1).resolve(noopWindow(offset, terminalNoopResult, session));
  globalThis.planReviewHarness.traveling = false;
  await turns();
  assert.equal(task.snapshot.executionSnapshot.terminal_result, terminalNoopResult, "the terminal snapshot never waits for a jump");
  if (scenario === "release") {
    anchor.resolve({disposition:"current", index:700});
    await until(() => planWindows.length === terminalWindows + 2);
    assert.deepEqual(calls.at(-1), ["plan-window", id, summary.view_revision, offset, 256],
      "foreground retirement refreshes only the current viewport");
    planWindows.at(-1).resolve(noopWindow(offset, terminalNoopResult, session));
    await until(() => !task.review.executionWindowRefreshRunning);
  }
  await advanceClock(1000);
  const targets = () => calls.filter(([name, task]) => name === "plan-operation-anchor" && task === id)
    .map(call => call.at(-1));
  assert.deepEqual(targets(), [noopOperation(700)], "no missed automatic jump is retried");
  assert.equal(task.review.review.follow.scrollOffset, null);
  assert.equal(task.review.review.activeNodeId, current);
  assert.equal(task.review.review.window.execution.result, terminalNoopResult);
  assert.equal(planSelections.length, selections);
  assert.equal(document.activeElement, focus);
  delete document.activeElement;
  const beforeGo = planWindows.length;
  globalThis.planReviewHarness.callbacks.onNavigateCurrent(task.review.review, false);
  assert.deepEqual(targets(), [noopOperation(700), noopOperation(2047)], "Go remains available for the final Plan target");
  planAnchors.at(-1).resolve({disposition:"current", index:2047});
  await until(() => planWindows.length === beforeGo + 1);
  planWindows.at(-1).resolve(noopWindow(2043, terminalNoopResult, session));
  await until(() => task.review.review.followRead == null);
  assert.deepEqual([task.review.review.follow.scrollOffset, task.review.review.follow.scrollExplicit], [2043, true]);
}
deferAnchor = false;

const limitSession = "7a".repeat(16);
const limitTask = await showListed({
  task_id: "task-" + limitSession, session_id: limitSession, session_state: "active",
  session_released: false, task_kind: "sync-plan", request_id: limitSession,
  plan_request_id: limitSession, session_kind: "sync-plan",
});
probe.select(limitTask.id);
const previousOpen = planOpens.at(-1);
const limitOpenCount = planOpens.length;
const limitDrain = drains.get(limitTask.id);
const limitResult = executionResult({headline: "refused", disposition: "unrun", filesystem: "refused",
  review_refusal: {reason: "review_fact_limit_exceeded", tree_kind: "plan", population: "domain",
    axis: "rows", row_limit: 120000, byte_limit: null}});
limitDrain.acceptUpdate(pageSnapshot(limitTask.id, limitSession, {session_state: "refused", terminal_result: limitResult}));
previousOpen.reject(new Error("late response to an active planning read"));
await turns();
limitDrain.acceptRelease(limitTask.id, limitSession);
taskButton(limitTask.label).click();
globalThis.taskHarness.readPlan(limitTask);
await turns();
assert.equal(planOpens.length, limitOpenCount, "a typed refusal has no Plan to reload or retry");
assert.equal(limitTask.causes.error, null, "the obsolete open failure cannot replace the typed refusal");
assert.equal(taskStatusDigest(limitTask).title, "Plan limit exceeded");
assert.match(taskStatusDigest(limitTask).detail, /120,000 plan items/);
{
  // The same race with a reply that succeeds: the load the refusal retired
  // checks ownership before asking for a window.
  const raceSession = "7b".repeat(16);
  const raceTask = await showListed({
    task_id: "task-" + raceSession, session_id: raceSession, session_state: "active",
    session_released: false, task_kind: "sync-plan", request_id: raceSession,
    plan_request_id: raceSession, session_kind: "sync-plan", execution_session_id: null,
  });
  probe.select(raceTask.id);
  const raceOpen = planOpens.at(-1);
  const raceOpens = planOpens.length;
  // A forced load asked for during the load is remembered (U6); the refusal drops it.
  globalThis.taskHarness.readPlan(raceTask);
  drains.get(raceTask.id).acceptUpdate(pageSnapshot(raceTask.id, raceSession, {session_state: "refused", terminal_result: limitResult}));
  const raceWindows = planWindows.length;
  raceOpen.resolve(planSummary({task_id: raceTask.id, request_id: raceSession}));
  await turns();
  assert.equal(planWindows.length, raceWindows, "a load the typed refusal retired cannot read on");
  assert.equal(raceTask.review.review, null);
  assert.equal(planOpens.length, raceOpens, "a refused review serves no load remembered before the refusal");
}

{
  // Adopting many built plans reads a Plan review only for the selected task.
  const planned = Array.from({length: 12}, (_, index) => {
    const id = `5e${index.toString(16).padStart(2, "0")}`.repeat(8);
    return { task_id: `task-${id}`, session_id: id, session_state: "completed", session_released: true,
      task_kind: "sync-plan", request_id: id, plan_request_id: id, session_kind: "sync-plan", execution_session_id: null };
  });
  const openBase = planOpens.length;
  const windowBase = planWindows.length;
  const listBase = lists.length;
  const reviewReads = () => calls.filter(([name]) => ["open-plan", "plan-window"].includes(name));
  const readBase = reviewReads().length;
  await requestList();
  await until(() => lists.length === listBase + 1);
  lists.at(-1).resolve({ tasks: [bystander, ...planned] });
  await until(() => taskButtons().length === planned.length + 1);
  await turns();
  const selected = planned.at(-1).task_id;
  assert.equal(planOpens.length, openBase + 1, "adoption opens one Plan review, the selected task's");
  assert.deepEqual(calls.filter(([name]) => name === "open-plan").at(-1), ["open-plan", selected]);
  const selectedSummary = planSummary({ task_id: selected, request_id: planned.at(-1).request_id });
  planOpens.at(-1).resolve(selectedSummary);
  await until(() => planWindows.length === windowBase + 1);
  planWindows.at(-1).resolve(planWindow(selectedSummary));
  await until(() => reviewRenders.at(-1)?.review.review?.summary === selectedSummary);
  assert.equal(reviewReads().length, readBase + 2, "N adopted tasks cost one open and one window read");
  const plannedCards = planned.map((summary) => taskButton(probe.task(summary.task_id).label));
  const unread = plannedCards.filter((card) => card.ariaCurrent !== "page");
  assert.equal(unread.length, planned.length - 1);
  for (const card of unread) {
    assert.deepEqual([card.dataset.status, card.children[0].textContent, card.children[1].textContent],
      ["plan", "Plan ready", "Select the task to review the plan."],
      "every unselected built plan reads Plan ready with a select prompt and no counts");
  }
  assert.equal(walk(app).filter((element) => ["Completed", "Completed."].includes(element.textContent)).length, 0,
    "no unread review becomes a Completed outcome");
  assert.equal(plannedCards.flatMap(walk).filter((element) => / items, .* required\.$/.test(element.textContent ?? "")).length, 0,
    "the rail never publishes a page's counts");

  // A later enumeration retries no unread review; selecting a task reads it.
  await requestList();
  await until(() => lists.length === listBase + 2);
  lists.at(-1).resolve({ tasks: [bystander, ...planned] });
  await turns();
  assert.equal(reviewReads().length, readBase + 2, "refresh does not read unselected reviews");
  const second = planned[0].task_id;
  probe.select(second);
  await until(() => planOpens.length === openBase + 2);
  assert.deepEqual(calls.filter(([name]) => name === "open-plan").at(-1), ["open-plan", second]);
  assert.equal(reviewReads().length, readBase + 3, "selecting a task reads only its review");
  const secondSummary = planSummary({ task_id: second, request_id: planned[0].request_id });
  planOpens.at(-1).resolve(secondSummary);
  await until(() => planWindows.length === windowBase + 2);
  planWindows.at(-1).resolve(planWindow(secondSummary));
  await until(() => reviewRenders.at(-1)?.review.review?.summary === secondSummary);
  probe.select(selected);
  planOpens.at(-1).resolve(selectedSummary);
  await turns();
  assert.equal(reviewReads().length, readBase + 5, "return checks its revision without fetching matching rows");

  // Closing the selected task selects the newest one, which reads its review.
  const closeBase = closes.length;
  probe.close(selected);
  await until(() => closes.length === closeBase + 1);
  closes.at(-1).resolve({ task_id: selected, session_id: planned.at(-1).session_id, disposition: "closed" });
  await until(() => planOpens.length === openBase + 4);
  assert.deepEqual(calls.filter(([name]) => name === "open-plan").at(-1), ["open-plan", planned.at(-2).task_id]);
  assert.equal(taskButtons().find((card) => card.ariaCurrent === "page").children[1].textContent, "Loading the plan…",
    "the selected card is never told to select itself");
  planOpens.at(-1).reject(new Error("simulated plan open failure after Close"));
  await until(() => byText("Plan unavailable. Select Reload view to retry.") !== undefined);
  const failedTask = reviewRenders.at(-1);
  assert.equal(failedTask.id, planned.at(-2).task_id);

  // A read review whose reload fails stays shown and offers its own Reload view.
  probe.select(second);
  await turns();
  assert.equal(taskButton(failedTask.label).children[1].textContent, "Plan unavailable. Select the task to retry.",
    "an unselected card never directs to the page's Reload view");
  const secondTask = reviewRenders.at(-1);
  const secondReview = secondTask.review.review;
  assert.equal(secondReview.summary, secondSummary);
  assert.equal(planOpens.length, openBase + 5, "selecting a read review checks its summary");
  planOpens.at(-1).reject(new Error("simulated read-review reload failure"));
  await until(() => secondTask.review.reviewLoading === false);
  assert.equal(secondTask.review.review, secondReview);
  // U9: the read review's Reload view is the one message; no plan_unavailable beside it.
  assert.equal(secondTask.causes.error, null);
  assert.match(wording(secondReview.reload?.message), /Select Reload view/, "the read review's page offers the named control");
  settingsButton().click();
  await turns();
  // U9: the failure lives on the page's Reload view; the card keeps the review's own text.
  assert.equal(taskButton(secondTask.label).children[1].textContent, "Review the plan before execution.",
    "a card states no load failure beside a read review");
  // U10: returning to the review retries its stored failure, once.
  probe.select(second);
  await until(() => planOpens.length === openBase + 6);
  assert.equal(secondTask.causes.error, null);
  planOpens.at(-1).resolve(secondSummary);
  await until(() => planWindows.length === windowBase + 3);
  planWindows.at(-1).resolve(planWindow(secondSummary));
  await until(() => secondTask.review.review !== secondReview && secondTask.review.reviewLoading === false);
  assert.equal(secondTask.review.review.reload, null);
  assert.equal(secondTask.causes.error, null);

  // Selecting a task whose first read failed reads it again.
  probe.select(failedTask.id);
  await until(() => planOpens.length === openBase + 7);
  assert.deepEqual(calls.filter(([name]) => name === "open-plan").at(-1), ["open-plan", failedTask.id]);
  assert.equal(failedTask.causes.error, null, "the retry replaces the stale failure while it reads");
  planOpens.at(-1).reject(new Error("settle the reread before the next scenario"));
  await turns();
}

{
  // Execute is accepted, then the review refresh fails: the page keeps the
  // pre-execution summary, but never offers or requests that execution again,
  // never says it did not start, and Reload view recovers the current review.
  const id = "5f".repeat(16);
  const staleId = `task-${id}`;
  const executionId = "6e".repeat(16);
  await showListed({ task_id: staleId, session_id: id, session_state: "completed",
    session_released: true, task_kind: "sync-plan", request_id: id, plan_request_id: id, session_kind: "sync-plan" });
  probe.select(staleId);
  await until(() => calls.filter(([name]) => name === "open-plan").at(-1)?.[1] === staleId);
  const ready = planSummary({ task_id: staleId, request_id: id, preflight_ready: true,
    preflight_refusal_count: 0, warning_count: 0 });
  const readyWindowBase = planWindows.length;
  planOpens.at(-1).resolve(ready);
  await until(() => planWindows.length === readyWindowBase + 1);
  planWindows.at(-1).resolve(planWindow(ready));
  await until(() => reviewRenders.at(-1)?.review.review?.summary === ready && !reviewRenders.at(-1).review.reviewLoading);
  const staleTask = reviewRenders.at(-1);
  const staleReview = staleTask.review.review;
  const card = () => taskButton(staleTask.label).children.slice(0, 2).map((element) => element.textContent);
  const executeBase = calls.filter(([name]) => name === "execute-plan").length;
  const executeCalls = () => calls.filter(([name]) => name === "execute-plan").length - executeBase;

  globalThis.planReviewHarness.callbacks.onExecute(staleReview, executeInvoker);
  await until(() => executeCalls() === 1);
  const openBase = planOpens.length;
  planExecutions.at(-1).resolve({ task_id: staleId, session_id: executionId });
  await until(() => planOpens.length === openBase + 1);
  planOpens.at(-1).reject(new Error("post-execution refresh failed"));
  await until(() => !staleTask.review.reviewLoading);
  assert.equal(staleTask.review.review, staleReview);
  assert.equal(staleReview.summary.execution.session_id, null, "the failed refresh leaves the pre-execution summary");
  assert.equal(taskExecutionExists(staleTask), true);
  const selectionBase = planSelections.length;
  globalThis.planReviewHarness.callbacks.onSelect(staleReview, staleReview.window.rows[0], false);
  globalThis.planReviewHarness.callbacks.onScopeSelect(staleReview, false);
  globalThis.planReviewHarness.callbacks.onHighlightedSelect(staleReview, false);
  await turns();
  assert.equal(planSelections.length, selectionBase, "a running execution's selection sends no request");
  assert.doesNotMatch(wording(staleReview.message) ?? "", /refused/);
  assert.equal(selectionCommitted(staleTask), true,
    "the accepted start commits the shown selection, whatever the failed refresh left");
  globalThis.planReviewHarness.callbacks.onExecute(staleReview, executeInvoker);
  await turns();
  assert.equal(executeCalls(), 1, "an accepted execution is never requested again");
  assert.equal(staleTask.attempts.executionAttempt, null);
  assert.doesNotMatch(wording(staleReview.message) ?? "", /did not start/);
  assert.equal(wording(staleReview.reload?.message), "View response unavailable. Select Reload view to retry.",
    "the running execution's stale review offers Reload view");
  assert.deepEqual(card(), ["Execution in progress", "Execution in progress."]);

  // The execution finishes and its release refresh fails too.
  const drain = drains.get(staleId);
  drain.acceptUpdate(pageSnapshot(staleId, executionId, { session_state: "completed", terminal_result: {
      headline: "success", filesystem: "completed", integrity: "verified", recording: "ok", audit: "ok",
      disposition: "ran", canceled: false, phases: [], error: null } }));
  const releaseOpenBase = planOpens.length;
  drain.acceptRelease(staleId, executionId);
  await until(() => planOpens.length === releaseOpenBase + 1);
  planOpens.at(-1).reject(new Error("release refresh failed"));
  await until(() => !staleTask.review.reviewLoading);
  // U9: the page's Reload view stays the one message; the card keeps the execution's outcome.
  assert.equal(staleTask.causes.error, null);
  assert.equal(wording(staleReview.reload?.message), "View response unavailable. Select Reload view to retry.");
  assert.deepEqual(card(), ["Execution completed", "Execution completed."]);
  settingsButton().click();
  await turns();
  // U10: returning to the review retries the stored failure once; here it fails again.
  const returnOpenBase = planOpens.length;
  probe.select(staleId);
  await until(() => planOpens.length === returnOpenBase + 1);
  planOpens.at(-1).reject(new Error("return retry failed"));
  await until(() => !staleTask.review.reviewLoading);
  await turns();
  assert.equal(planOpens.length, returnOpenBase + 1);
  assert.equal(staleTask.review.review, staleReview);
  assert.equal(staleTask.causes.error, null);
  globalThis.planReviewHarness.callbacks.onExecute(staleReview, executeInvoker);
  await turns();
  assert.equal(executeCalls(), 1, "a finished execution is never requested again");
  assert.doesNotMatch(wording(staleReview.message) ?? "", /did not start/);

  // Reload view reads the committed review.
  const reloadOpenBase = planOpens.length;
  globalThis.planReviewHarness.callbacks.onRetryOutcome(staleReview);
  await until(() => planOpens.length === reloadOpenBase + 1);
  const committed = planSummary({ ...ready, selection_state: "committed", view_revision: 1 });
  const reloadWindowBase = planWindows.length;
  planOpens.at(-1).resolve(committed);
  await until(() => planWindows.length === reloadWindowBase + 1);
  planWindows.at(-1).resolve(planWindow(committed));
  await until(() => staleTask.review.review !== staleReview && !staleTask.review.reviewLoading);
  assert.equal(staleTask.review.review.summary.selection_state, "committed");
  assert.equal(staleTask.review.review.reload, null);
  assert.equal(staleTask.causes.error, null);
  assert.deepEqual(card(), ["Execution completed", "Execution completed."]);
}

{
  // A rail refresh can be the first to see the accepted execution. It commits
  // the shown selection too, so a failed review read leaves none editable.
  const id = "4e".repeat(16);
  const railId = `task-${id}`;
  const executionId = "3d".repeat(16);
  const openBase = planOpens.length;
  const windowBase = planWindows.length;
  const railTask = await showListed({ task_id: railId, session_id: id, session_state: "completed",
    session_released: true, task_kind: "sync-plan", request_id: id, plan_request_id: id, session_kind: "sync-plan" });
  probe.select(railId);
  await until(() => planOpens.length === openBase + 1);
  const ready = planSummary({ task_id: railId, request_id: id, preflight_ready: true,
    preflight_refusal_count: 0, warning_count: 0 });
  planOpens.at(-1).resolve(ready);
  await until(() => planWindows.length === windowBase + 1);
  planWindows.at(-1).resolve(planWindow(ready));
  await until(() => railTask.review.review?.summary === ready && !railTask.review.reviewLoading);
  const railReview = railTask.review.review;
  await showListed({ task_id: railId, session_id: executionId, session_state: "active",
    session_released: false, task_kind: "sync-plan", request_id: "2c".repeat(16), plan_request_id: id,
    session_kind: "sync-execution" });
  await until(() => planOpens.length === openBase + 2);
  planOpens.at(-1).reject(new Error("rail refresh read failed"));
  await until(() => !railTask.review.reviewLoading);
  assert.equal(taskExecutionExists(railTask), true);
  assert.equal(railTask.review.review, railReview);
  assert.equal(wording(railReview.reload?.message), "View response unavailable. Select Reload view to retry.",
    "the running execution's pre-execution review offers Reload view");
  const selectionBase = planSelections.length;
  globalThis.planReviewHarness.callbacks.onSelect(railReview, railReview.window.rows[0], false);
  globalThis.planReviewHarness.callbacks.onScopeSelect(railReview, false);
  await turns();
  assert.equal(planSelections.length, selectionBase, "a running execution's selection sends no request");
  assert.doesNotMatch(wording(railReview.message) ?? "", /refused/);
  assert.equal(selectionCommitted(railTask), true, "the rail's accepted execution commits the shown selection");
}

{
  // A task re-listed mid-execution (after a renderer restart the page lists
  // the host's tasks again) is executing before any Plan review is read. An
  // unselected one reads no review, yet its card, Integrity routing and
  // selection gate follow the execution, not planning.
  const planId = "7e".repeat(16);
  const relisted = (taskId, sessionId, state) => ({ task_id: taskId, execution_session_id: sessionId,
    session_id: sessionId, session_state: state, session_released: state !== "active", task_kind: "sync-plan",
    request_id: sessionId, plan_request_id: planId, session_kind: "sync-execution" });
  const openBase = planOpens.length;
  const active = relisted(`task-${"7a".repeat(16)}`, "7c".repeat(16), "active");
  const complete = relisted(`task-${"7b".repeat(16)}`, "7d".repeat(16), "completed");
  const running = await showListed(active, complete);
  const released = probe.task(complete.task_id);
  assert.equal(planOpens.length, openBase, "unselected re-listed tasks read no Plan review");
  assert.equal(running.review.review, null);
  assert.deepEqual(taskButton(running.label).children.slice(0, 2).map((element) => element.textContent),
    ["Execution in progress", "Execution in progress."], "a re-listed running execution reads as executing, not planning");
  assert.equal(taskStatusDigest(running).state, "executing");
  assert.equal(taskExecutionExists(running), true, "its execution session alone marks it started");
  assert.equal(selectionCommitted(taskWith(running, { review: { summary: { selection_state: "reviewing" } } })), true,
    "its selection stays locked even while a reviewing summary is shown");
  probe.select(released.id);
  assert.equal(released.review.review, null);
  assert.deepEqual(globalThis.taskHarness.selector.options[1],
    { id: "verify", label: "Integrity", available: true, current: false, reason: null },
    "a re-listed released execution opens Integrity before its Plan review is read");
  const live = pageSnapshot(running.id, active.session_id, { lifecycle_state: "running" });
  drains.get(running.id).acceptUpdate(live);
  const terminal = await requestList();
  terminal.resolve({ tasks: [bystander, complete, { ...active, session_state: "failed" }] });
  await turns();
  assert.equal(taskSessionState(running), "failed");
  assert.equal(taskButton(running.label).children[0].textContent, "Execution failed",
    "a terminal listing supersedes a retained active snapshot on the same session");
  assert.equal(selectTaskExecution(running).sessionState, "failed", "the pane agrees with the rail");
}

{
  // A Plan read, the execution's own listing or a later Verify listing can
  // identify the original execution. A committed selection alone cannot.
  const okResult = { headline: "success", filesystem: "completed", integrity: "verified", recording: "ok", audit: "ok",
    disposition: "ran", canceled: false, error: null,
    phases: [{ phase: "execute", status: "completed", items_done: 1, items_total: 1 }], bytes_done: "1", bytes_total: "1",
    recording_degraded_items: 0, recording_issues: [], omitted_detail_count: 0, presentation_omitted_detail_count: 0,
    review_refusal: null };
  const spareId = `task-${"5e".repeat(16)}`;
  let caseIndex = 0;
  async function openAdmissionPlan(overrides = {}, planState = "completed") {
    caseIndex += 1;
    const id = `${(0x60 + caseIndex).toString(16)}`.repeat(16);
    const taskId = `task-${id}`;
    const openBase = planOpens.length;
    const windowBase = planWindows.length;
    planSetups.add(taskId);
    const task = await showListed({ task_id: taskId, session_id: id, session_state: planState,
      session_released: planState !== "active", task_kind: "sync-plan", request_id: id, plan_request_id: id,
      session_kind: "sync-plan" }, { task_id: spareId, session_id: "5e".repeat(16), session_state: "completed",
      session_released: true, task_kind: "inventory", request_id: "5e".repeat(16), plan_request_id: null,
      session_kind: "inventory", execution_session_id: null });
    probe.select(taskId);
    await until(() => planOpens.length === openBase + 1);
    const ready = planSummary({ task_id: taskId, request_id: id, preflight_ready: true, preflight_refusal_count: 0,
      warning_count: 0, view_revision: 1, ...overrides });
    planOpens.at(-1).resolve(ready);
    await until(() => planWindows.length === windowBase + 1);
    planWindows.at(-1).resolve(planWindow(ready));
    await until(() => task.review.review?.summary === ready);
    if (planState === "active") {
      drains.get(taskId).acceptUpdate(pageSnapshot(taskId, id, { session_state: "completed" }));
      await turns();
    }
    return { task, taskId, id, ready, executionSession: `${id.slice(0, 2)}6c`.repeat(8) };
  }
  async function unresolvedAdmission(outcome, planState) {
    const admission = await openAdmissionPlan({}, planState);
    const { task } = admission;
    const executionBase = planExecutions.length;
    globalThis.planReviewHarness.callbacks.onExecute(task.review.review, executeInvoker);
    await until(() => planExecutions.length === executionBase + 1);
    const execution = planExecutions.at(-1);
    const recovery = execution.recovery;
    let checks = 0;
    execution.notify({ state: "unavailable", canCheck: true, message: cause("outcome_unavailable"),
      check: () => { checks += 1; return Promise.resolve(null); } });
    if (outcome === "uncertain") {
      recovery.state = "fixed-unknown";
      recovery.canCheck = false;
      recovery.message = cause("outcome_unconfirmed");
      const listBase = lists.length;
      execution.reject(new StartPlanUncertainErrorType());
      await until(() => task.attempts.executionAttempt?.state === "uncertain");
      assert.equal(lists.length, listBase + 1, "an uncertain start reads the task list");
      lists.at(-1).reject(new Error("list read failed"));
    }
    await turns();
    assert.equal(taskAdmissionUnresolved(task), true, `${outcome}: the admission is unresolved before any evidence`);
    assert.equal(taskStatusDigest(task).title, "Plan ready");
    assert.equal(renderedView(task).closeBlockReason?.code,
      outcome === "uncertain" ? "outcome_unconfirmed" : "close_execution_in_flight");
    return { ...admission, executionBase, checks: () => checks };
  }
  const committedFor = (admission, result = null) => planSummary({ task_id: admission.taskId,
    request_id: admission.id, selection_state: "committed", preflight_ready: true, preflight_refusal_count: 0,
    warning_count: 0, view_revision: 5, execution: { ...admission.ready.execution, execution_revision: 1,
      session_id: admission.executionSession, result } });
  {
    const admission = await openAdmissionPlan();
    const { task } = admission;
    const sent = planSelections.length;
    probe.pages.plan.onScopeSelect(task.review.review, true);
    await until(() => planSelections.length === sent + 1);
    probe.select(spareId);
    const committed = committedFor(admission);
    planSelections.at(-1).resolve({ ...committed, disposition: "frozen" });
    await until(() => task.attempts.planSelection === null);
    const opens = planOpens.length;
    const windows = planWindows.length;
    probe.select(task.id);
    await until(() => planOpens.length === opens + 1);
    planOpens.at(-1).resolve(committed);
    await until(() => planWindows.length === windows + 1);
    planWindows.at(-1).resolve(planWindow(committed));
    await until(() => task.review.review.summary === committed);
    assert.equal(taskExecutionExists(task), true);
    assert.equal(task.review.review.message?.code, "selection_committed");
    lists.at(-1).reject(new Error("session listing delayed"));
    await turns();
  }
  {
    const { task, executionBase, checks, ready } = await unresolvedAdmission("lost reply");
    const attempt = planExecutions.at(-1);
    attempt.notify({ state: "unavailable", canCheck: true, message: cause("outcome_unavailable") });
    probe.pages.plan.onCheckPlan(task);
    assert.equal(checks(), 1);
    assert.equal(planExecutions.length, executionBase + 1);
    probe.select(spareId);
    attempt.resolve({ disposition: "preflight-refused",
      refusal: { origin: "preflight", codes: ["insufficient_space"] } });
    await turns();
    assert.equal(renderedView(task).closeBlockReason, null, "a hidden Execute refusal releases Close");
    const opens = planOpens.length;
    probe.select(task.id);
    await until(() => planOpens.length === opens + 1);
    const reopened = { ...ready };
    planOpens.at(-1).resolve(reopened);
    await until(() => task.review.review.summary === reopened);
    assert.equal(task.review.review.message?.code, "execution_refused");
  }
  // The settled facts: the execution exists, no admission is left, its Check
  // outcome and Close fence are gone, the card words the execution, and no
  // Execute or Check request was sent.
  function settled(admission, label, card = "Execution in progress", close = null) {
    const { task } = admission;
    assert.equal(taskExecutionExists(task), true, `${label}: the execution exists`);
    assert.equal(taskAdmissionUnresolved(task), false, `${label}: the admission settled`);
    assert.equal(task.attempts.executionAttempt, null, `${label}: no Execute attempt remains`);
    assert.notEqual(task.review.review.pending, "execute", `${label}: the review no longer waits on Execute`);
    assert.notEqual(task.review.review.pending, "outcome", `${label}: the review no longer waits on the outcome`);
    assert.equal(task.review.review.message, null, `${label}: no admission message remains`);
    assert.equal(taskButton(task.label).children[0].textContent, card, `${label}: the card`);
    assert.equal(renderedView(task).closeBlockReason?.code ?? null, close, `${label}: no admission fences Close`);
    globalThis.planReviewHarness.callbacks.onExecute(task.review.review, executeInvoker);
    assert.equal(planExecutions.length, admission.executionBase + 1, `${label}: no second Execute is sent`);
    assert.equal(admission.checks(), 0, `${label}: no Check outcome is sent`);
  }
  const integrity = () => globalThis.taskHarness.selector.options[1];
  const listedSession = (admission, kind, sessionId, state) => ({
    task_id: admission.taskId, session_id: sessionId, session_state: state,
    session_released: false, task_kind: "sync-plan", request_id: sessionId, plan_request_id: admission.id,
    session_kind: kind, execution_session_id: admission.executionSession,
  });
  async function relist(admission, kind = "sync-execution", sessionId = admission.executionSession) {
    const summary = listedSession(admission, kind, sessionId, "active");
    if (admission.task.attempts.executionAttempt?.state !== "uncertain") return showListed(summary);
    const base = lists.length;
    probe.select(admission.taskId);
    assert.equal(lists.length, base + 1, "selecting an uncertain task reads the task list");
    lists.at(-1).resolve({ tasks: [bystander, summary] });
    await turns();
  }

  {
    // pathB2: the Plan session's release forces a Plan read that names the
    // execution, then its window read fails.
    const admission = await unresolvedAdmission("lost reply", "active");
    const listBase = lists.length;
    const readBase = planOpens.length;
    const windowBase = planWindows.length;
    drains.get(admission.taskId).acceptRelease(admission.taskId, admission.id);
    await until(() => planOpens.length === readBase + 1);
    planOpens.at(-1).resolve(committedFor(admission));
    await until(() => planWindows.length === windowBase + 1);
    planWindows.at(-1).reject(new Error("window read failed"));
    await until(() => !admission.task.review.reviewLoading);
    assert.equal(admission.task.snapshot.executionSessionId, admission.executionSession);
    // The task is still listed on its released Plan session: Close and Plan
    // again wait while the page reads the task list.
    assert.equal(lists.length, listBase + 1, "pathB2: recording the execution reads the task list");
    settled(admission, "pathB2", "Execution in progress", "execution_refresh_delayed");
    assert.equal(wording(admission.task.review.review.reload?.message),
      "View response unavailable. Select Reload view to retry.", "pathB2: the failed window read offers Reload view");
    assert.equal(integrity(admission).available, true, "pathB2: Integrity opens on the released Plan session");
    const rereadBase = planOpens.length;
    const rereadWindowBase = planWindows.length;
    probe.pages.plan.onReloadPlan(admission.task);
    await until(() => planOpens.length === rereadBase + 1);
    const committed = committedFor(admission);
    planOpens.at(-1).resolve(committed);
    await until(() => planWindows.length === rereadWindowBase + 1);
    planWindows.at(-1).resolve(planWindow(committed));
    await until(() => admission.task.review.review.summary === committed);
    assert.equal(admission.task.review.review.follow.enabled, true, "pathC: the committed Plan read follows the execution");
    settled(admission, "pathC", "Execution in progress", "execution_refresh_delayed");
    // The finished Plan session's own snapshot no longer feeds the card.
    const { title, state, detail, progress } = taskStatusDigest(admission.task);
    assert.deepEqual({ title, state, detail, progress }, { title: "Execution in progress", state: "executing",
      detail: "Execution in progress.", progress: { value: 0, determinate: false, indeterminate: true, phase: null, lifecycle: null } },
    "pathC: the card");
    // A later read reports the run finished: the card words the execution's
    // reported state, not the finished Plan session's.
    const finishedBase = planOpens.length;
    const finishedWindowBase = planWindows.length;
    probe.pages.plan.onReloadPlan(admission.task);
    await until(() => planOpens.length === finishedBase + 1);
    const reported = committedFor(admission, okResult);
    const finished = { ...reported, execution: { ...reported.execution, execution_revision: 2,
      failed_operation_count: 0, disk_capacity_failure_count: 0, has_successful_copied_files: true } };
    planOpens.at(-1).resolve(finished);
    await until(() => planWindows.length === finishedWindowBase + 1);
    planWindows.at(-1).resolve(planWindow(finished));
    await until(() => admission.task.review.review.summary === finished);
    const finishedCard = taskStatusDigest(admission.task);
    assert.deepEqual([finishedCard.title, finishedCard.progress.indeterminate], ["Execution completed", false],
      "pathC: the card words the reported run, which no longer animates");
    // A failed list read leaves Close and Plan again waiting, and says how to
    // retry; selecting the task reads the list again, which moves the task.
    const closeBase = calls.filter((call) => call[0] === "close").length;
    probe.close(admission.taskId);
    await turns();
    assert.equal(calls.filter((call) => call[0] === "close").length, closeBase, "no Close targets the stale Plan session");
    // Another task's Close lands while the read is out: the overtaken read
    // reads again, and Close keeps waiting for the read that lands.
    const bystanderId = spareId;
    const bystanderCloses = closes.length;
    probe.close(bystanderId);
    await until(() => closes.length === bystanderCloses + 1);
    closes.at(-1).resolve({ disposition: "closed" });
    await turns();
    lists.at(-1).resolve({ tasks: [bystander] });
    await until(() => lists.length === listBase + 2);
    await turns();
    assert.equal(renderedView(admission.task).closeBlockReason?.code, "execution_refresh_delayed",
      "an overtaken list read still waits for the read that lands");    lists.at(-1).reject(new Error("list read failed"));
    await turns();
    assert.equal(renderedView(admission.task).closeBlockReason?.code, "execution_refresh_retry");
    assert.equal(renderedView(admission.task).canPlanAgain, false, "Plan again waits for the move");
    probe.select(admission.taskId);
    assert.equal(lists.length, listBase + 3, "selecting the task reads the task list again");
    lists.at(-1).resolve({ tasks: [bystander, { task_id: admission.taskId, task_kind: "sync-plan",
      plan_request_id: admission.id, session_id: admission.executionSession, request_id: admission.executionSession,
      session_kind: "sync-execution", execution_session_id: admission.executionSession,
      session_state: "completed", session_released: true }] });
    await until(() => admission.task.snapshot.sessionId === admission.executionSession);
    await turns();
    assert.equal(renderedView(admission.task).closeBlockReason, null, "the moved task offers Close");
    probe.close(admission.taskId);
    // The bystander's Close is the first one since closeBase.
    await until(() => calls.filter((call) => call[0] === "close").length === closeBase + 2);
    assert.deepEqual(calls.filter((call) => call[0] === "close").at(-1), ["close", admission.taskId, admission.executionSession],
      "Close targets the execution session the list moved the task to");
    // A later move to its linked Verify session, with no admission left,
    // reads no Plan.
    const verifyBase = planOpens.length;
    await relist(admission, "verify", `${admission.id.slice(0, 2)}4d`.repeat(8));
    await turns();
    assert.equal(planOpens.length, verifyBase, "a session move with no admission reads no Plan");
  }

  for (const outcome of ["lost reply", "uncertain"]) {
    // pend-relist / uncertain relist: the list re-adopts the execution session,
    // which settles the admission before its Plan read; a lost reply's read is
    // committed, an uncertain start's read fails and offers Reload view.
    const admission = await unresolvedAdmission(outcome);
    // A notice may disappear or be replaced while the original admission is unresolved.
    admission.task.review.review.message = null;
    const attempt = admission.task.attempts.executionAttempt;
    attempt.recovery.message = outcome === "lost reply" ? null : cause("view_delayed");
    const closeBase = closes.length;
    probe.close(admission.taskId);
    assert.equal(closes.length, closeBase, "notice wording cannot release Close");
    assert.equal(admission.task.attempts.executionAttempt, attempt);
    assert.equal(taskAdmissionUnresolved(admission.task), true);
    const readBase = planOpens.length;
    const windowBase = planWindows.length;
    await relist(admission);
    await until(() => planOpens.length === readBase + 1);
    settled(admission, `${outcome} re-listed`);
    assert.deepEqual(integrity(admission),
      { id: "verify", label: "Integrity", available: false, current: false, reason: "This plan is still running" });
    if (outcome === "lost reply") {
      const committed = committedFor(admission);
      planOpens.at(-1).resolve(committed);
      await until(() => planWindows.length === windowBase + 1);
      planWindows.at(-1).resolve(planWindow(committed));
      await until(() => admission.task.review.review.summary === committed);
    } else {
      planOpens.at(-1).reject(new Error("plan read failed"));
      await until(() => !admission.task.review.reviewLoading);
      assert.equal(wording(admission.task.review.review.reload?.message),
        "View response unavailable. Select Reload view to retry.", "the failed Plan read offers Reload view");
    }
    settled(admission, `${outcome} after its Plan read`);
    if (outcome === "uncertain") {
      const sent = executionControls.length;
      probe.pages.plan.onControl(admission.task.review.review, "pause");
      assert.equal(executionControls.length, sent + 1, "a failed review cannot block the current session's control");
      executionControls.at(-1).resolve(acceptedControl(admission.task, "running", "pausing"));
      await turns();
    }
  }

  for (const outcome of ["lost reply", "uncertain"]) {
    // r3 linked verification: re-listed on its execution session, the run
    // reaches its verify phase, ends and is released; Integrity follows it.
    const admission = await unresolvedAdmission(outcome);
    const readBase = planOpens.length;
    await relist(admission);
    await until(() => planOpens.length === readBase + 1);
    planOpens.at(-1).reject(new Error("plan read failed"));
    await until(() => !admission.task.review.reviewLoading);
    const drain = drains.get(admission.taskId);
    drain.acceptUpdate(pageSnapshot(admission.taskId, admission.executionSession, { lifecycle_state: "running", phase: "verify" }));
    await turns();
    assert.equal(admission.task.review.workPane, "verify", `${outcome} linked: the pane follows the verification`);
    settled(admission, `${outcome} linked verification`, "Verifying");
    assert.deepEqual(integrity(admission),
      { id: "verify", label: "Integrity", available: true, current: true, reason: null });
    drain.acceptUpdate(pageSnapshot(admission.taskId, admission.executionSession, { session_state: "completed" }));
    drain.acceptRelease(admission.taskId, admission.executionSession);
    await turns();
    assert.equal(integrity(admission).available, true, `${outcome} linked: the released run opens Integrity`);
    assert.equal(renderedView(admission.task).closeBlockReason, null);
    await until(() => !admission.task.review.inventoryLoading);
    const inventoryLoad = admission.task.review.inventoryLoad;
    probe.select(admission.taskId);
    assert.notEqual(admission.task.review.inventoryLoad, inventoryLoad,
      `${outcome} linked: selecting the released run reads its Integrity`);
  }

  for (const [state, read] of [["active", "busy"], ["active", "failed"], ["completed", "none"]]) {
    const admission = await unresolvedAdmission("lost reply");
    const { task, taskId, executionSession, executionBase } = admission;
    const verify = `${admission.id.slice(0, 2)}4d`.repeat(8);
    const oldDrain = drains.get(taskId);
    const list = await requestList();
    const reads = planOpens.length;
    if (read !== "none") {
      probe.pages.plan.onReloadPlan(task);
      await until(() => planOpens.length === reads + 1);
      if (read === "failed") {
        planOpens[reads].reject(new Error("Plan unavailable before Verify"));
        await until(() => !task.review.reviewLoading);
      }
    }
    const expectedReads = planOpens.length;
    list.resolve({ tasks: [bystander, listedSession(admission, "verify", verify, state)] });
    await turns();
    assert.equal(task.snapshot.executionSessionId, executionSession,
      "the Verify list identifies the execution immediately, even before release");
    const title = state === "active" ? "Verifying" : "Verification completed";
    settled(admission, `Verify with ${read} Plan read`, title);
    assert.equal(integrity().available, true);
    assert.equal(planOpens.length, expectedReads, `Verify with ${read} Plan read does not force another read`);
    const drain = drains.get(taskId);
    assert.notEqual(drain, oldDrain);
    if (state === "completed") {
      const terminal = task.snapshot.snapshot;
      drain.acceptUpdate(pageSnapshot(taskId, verify, { lifecycle_state: "running" }));
      assert.equal(task.snapshot.snapshot, terminal, "an old active drain cannot revive terminal Verify progress");
    }
    if (read === "busy") planOpens[reads].reject(new Error("Plan unavailable after Verify"));
    oldDrain.acceptUpdate(pageSnapshot(taskId, admission.id, { lifecycle_state: "paused" }));
    oldDrain.acceptRelease(taskId, admission.id);
    await turns();
    planExecutions[executionBase].resolve({ task_id: taskId, session_id: executionSession, request_id: executionSession });
    await turns();
    assert.equal(drains.get(taskId), drain, "the delayed original reply cannot replace Verify's drain");
    assert.equal(task.snapshot.sessionId, verify);
    assert.equal(task.snapshot.sessionReleased, false);
    assert.equal(taskSessionState(task), state);
    assert.equal(planOpens.length, expectedReads, `after Verify with ${read} Plan read, no admission evidence read`);
    settled(admission, "late Execute reply", title);
    probe.close(taskId);
    assert.deepEqual(calls.at(-1), ["close", taskId, verify]);
  }

  for (const removed of [false, true]) {
    // A list requested before the dialog opened can supersede confirmation.
    const admission = await openAdmissionPlan({ requires_destructive_confirmation: true, destructive_operation_count: 1 });
    const { task, taskId, executionSession } = admission;
    const list = await requestList();
    const base = planExecutions.length;
    probe.pages.plan.onExecute(task.review.review, executeInvoker);
    const dialog = confirmationRequests.at(-1);
    assert.equal(task.review.review.pending, "confirmation");
    assert.equal(dialog.dismissals, 0);
    list.resolve({ tasks: removed ? [bystander] : [bystander,
      listedSession(admission, "sync-execution", executionSession, "active")] });
    await turns();
    assert.equal(dialog.dismissals, 1, "a superseded confirmation retires once");
    if (removed) assert.equal(probe.task(taskId), undefined);
    else {
      assert.equal(task.review.review.pending, null);
      assert.equal(renderedView(task).closeBlockReason, null);
    }
    dialog.onConfirm();
    await turns();
    assert.equal(planExecutions.length, base, "an obsolete confirmation cannot submit Execute");
  }

  {
    // A direct caller committed this selection without handing the task a session.
    const listsBefore = lists.length;
    const { task, taskId, id } = await openAdmissionPlan({ selection_state: "committed" });
    await turns();
    assert.equal(selectionCommitted(task), true);
    assert.equal(taskExecutionExists(task), false, "direct commitment does not create desktop custody");
    assert.equal(integrity().available, false);
    assert.equal(lists.length, listsBefore + 1, "direct commitment triggers no list beyond the fixture listing");
    assert.equal(renderedView(task).closeBlockReason, null);
    const counts = [planSelections.length, planExecutions.length];
    probe.pages.plan.onSelect(task.review.review, task.review.review.window.rows[0], false);
    probe.pages.plan.onExecute(task.review.review, executeInvoker);
    await turns();
    assert.deepEqual([planSelections.length, planExecutions.length], counts);
    probe.close(taskId);
    assert.deepEqual(calls.at(-1), ["close", taskId, id]);
  }

  {
    // A forced Plan read (a stale window refresh, or Reload view) that finds
    // no execution still projects the original attempt on the fresh review.
    const admission = await unresolvedAdmission("uncertain");
    const { task } = admission;
    const readBase = planOpens.length;
    const windowBase = planWindows.length;
    probe.pages.plan.onReloadPlan(task);
    await until(() => planOpens.length === readBase + 1);
    planOpens.at(-1).resolve(admission.ready);
    await until(() => planWindows.length === windowBase + 1);
    planWindows.at(-1).resolve(planWindow(admission.ready));
    await until(() => !task.review.reviewLoading);
    assert.equal(task.review.review.pending, "outcome", "the fresh review follows the unresolved attempt");
    assert.equal(taskAdmissionUnresolved(task), true, "a read naming no execution leaves the admission unresolved");
    const highlights = () => calls.filter((call) => call[0] === "highlight-plan").length;
    const highlightBase = highlights();
    const selectionBase = planSelections.length;
    const row = task.review.review.window.rows[0];
    globalThis.planReviewHarness.callbacks.onHighlight(task.review.review, "replace", row.node_id);
    await turns();
    globalThis.planReviewHarness.callbacks.onSelect(task.review.review, row, false);
    globalThis.planReviewHarness.callbacks.onExecute(task.review.review, executeInvoker);
    await turns();
    assert.deepEqual([highlights(), planSelections.length, planExecutions.length, admission.checks()],
      [highlightBase, selectionBase, admission.executionBase + 1, 0],
      "an open attempt sends no highlight, selection, Execute or Check");
    assert.equal(renderedView(task).closeBlockReason?.code, "outcome_unconfirmed");
  }

  // The host answered the original Execute before the page calls it uncertain,
  // so only a list requested after that answer says whether a session exists.
  for (const outcome of ["started", "not started", "committed elsewhere", "unread", "save_uncertain"]) {
    const admission = await openAdmissionPlan();
    const { task, taskId, id } = admission;
    const early = await requestList();
    const executionBase = planExecutions.length;
    probe.pages.plan.onExecute(task.review.review, executeInvoker);
    await until(() => planExecutions.length === executionBase + 1);
    const listBase = lists.length;
    const readBase = planOpens.length;
    const windowBase = planWindows.length;
    planExecutions.at(-1).reject(new StartPlanUncertainErrorType());
    await until(() => task.attempts.executionAttempt?.state === "uncertain");
    assert.equal(lists.length, listBase + 1, `${outcome}: an uncertain start reads the task list unasked`);
    const planListed = { task_id: taskId, session_id: id, session_state: "completed", session_released: true,
      task_kind: "sync-plan", request_id: id, plan_request_id: id, session_kind: "sync-plan", execution_session_id: null };
    early.resolve({ tasks: [bystander, planListed] });
    await until(() => lists.length === listBase + 2);
    assert.equal(task.attempts.executionAttempt?.state, "uncertain", `${outcome}: an earlier list settles nothing`);
    lists[listBase].reject(new Error("list read failed"));
    await turns();
    lists.at(-1).reject(new Error("list read failed"));
    await turns();
    assert.equal(renderedView(task).closeBlockReason?.code, "outcome_unconfirmed", `${outcome}: a failed list settles nothing`);
    assert.equal(planOpens.length, readBase);
    probe.select(taskId);
    assert.equal(lists.length, listBase + 3, `${outcome}: selecting the task reads the list again`);
    assert.equal(planOpens.length, readBase, "an uncertain return waits for the list before opening Plan");
    lists.at(-1).resolve({ tasks: [bystander, outcome === "started"
      ? listedSession(admission, "sync-execution", admission.executionSession, "active") : planListed] });
    await until(() => planOpens.length === readBase + 1);
    assert.equal(taskAdmissionUnresolved(task), outcome !== "started", "only a listed session settles the attempt");
    if (outcome === "started") {
      assert.equal(task.snapshot.sessionId, admission.executionSession, "the task follows its execution");
      assert.equal(taskButton(task.label).children[0].textContent, "Execution in progress");
    }
    if (outcome === "unread") {
      planOpens.at(-1).reject(new Error("plan read failed"));
      await until(() => !task.review.reviewLoading);
      await turns();
      assert.notEqual(task.review.review.message?.code, "execution_not_started",
        "a failed Plan read cannot say Execution did not start");
      assert.ok(taskAdmissionUnresolved(task));
      continue;
    }
    const read = outcome === "not started" ? { ...admission.ready } : outcome === "started" ? committedFor(admission)
      : { ...admission.ready, selection_state: outcome === "save_uncertain" ? outcome : "committed" };
    planOpens.at(-1).resolve(read);
    await until(() => planWindows.length === windowBase + 1);
    assert.equal(task.review.review.message, null, `${outcome}: nothing is claimed before the Plan read lands`);
    planWindows.at(-1).resolve(planWindow(read));
    await until(() => task.review.review.summary === read && !task.review.reviewLoading);
    await turns();
    if (outcome === "save_uncertain") {
      assert.equal(renderedView(task).closeBlockReason?.code, outcome);
      assert.equal(renderedView(task).canPlanAgain, false);
    } else {
      assert.equal(renderedView(task).closeBlockReason, null, `${outcome}: Close is offered again`);
      assert.equal(task.review.review.pending, null);
    }
    assert.equal(task.review.review.message?.code ?? null, outcome === "not started" ? "execution_not_started" : null,
      `${outcome}: only an editable selection says Execution did not start`);
    probe.pages.plan.onExecute(task.review.review, executeInvoker);
    await turns();
    assert.equal(planExecutions.length, executionBase + (outcome === "not started" ? 2 : 1),
      `${outcome}: Execute returns only when nothing started`);
    if (outcome === "not started") planExecutions.at(-1).resolve({ disposition: "conflict" });
    await turns();
  }

  {
    const { task } = await openAdmissionPlan();
    const count = planExecutions.length;
    probe.pages.plan.onExecute(task.review.review, executeInvoker);
    await until(() => planExecutions.length === count + 1);
    planExecutions.at(-1).reject(Object.assign(new Error(), { code: "save_uncertain" }));
    await until(() => renderedView(task).closeBlockReason?.code === "save_uncertain");
    probe.pages.plan.onExecute(task.review.review, executeInvoker);
    await turns();
    assert.equal(planExecutions.length, count + 1);
  }

  {
    // r3-reviewing-names: a Plan read whose summary still says reviewing but
    // already names a finished execution; the page treats it as executed.
    const id = "5d".repeat(16);
    const taskId = `task-${id}`;
    const openBase = planOpens.length;
    const windowBase = planWindows.length;
    const task = await showListed({ task_id: taskId, session_id: id, session_state: "completed",
      session_released: true, task_kind: "sync-plan", request_id: id, plan_request_id: id, session_kind: "sync-plan" });
    probe.select(taskId);
    await until(() => planOpens.length === openBase + 1);
    const named = planSummary({ task_id: taskId, request_id: id, preflight_ready: true, preflight_refusal_count: 0,
      warning_count: 0, view_revision: 1 });
    const reviewingNames = { ...named, execution: { ...named.execution, execution_revision: 1,
      session_id: "5d6c".repeat(8), result: okResult, failed_operation_count: 0, disk_capacity_failure_count: 0,
      has_successful_copied_files: true } };
    planOpens.at(-1).resolve(reviewingNames);
    await until(() => planWindows.length === windowBase + 1);
    planWindows.at(-1).resolve(planWindow(reviewingNames));
    await until(() => task.review.review?.summary === reviewingNames);
    assert.equal(taskExecutionExists(task), true, "a reviewing summary that names an execution is executed");
    assert.equal(taskStatusDigest(task).title, "Execution completed", "the card words the named execution");
    assert.equal(task.review.review.follow.enabled, true, "the named execution's review follows it");
    const executionBase = planExecutions.length;
    const selectionBase = planSelections.length;
    globalThis.planReviewHarness.callbacks.onExecute(task.review.review, executeInvoker);
    globalThis.planReviewHarness.callbacks.onSelect(task.review.review, task.review.review.window.rows[0], false);
    await turns();
    assert.deepEqual([planExecutions.length, planSelections.length], [executionBase, selectionBase],
      "the named execution is neither requested again nor reselected");
    assert.equal(integrity({ task }).available, true);
  }
}
{
  // A start that is not accepted commits nothing: the selection stays the
  // backend's "reviewing" and editable.
  for (const [index, outcome] of [["preflight-refused", { disposition: "preflight-refused",
    refusal: { origin: "preflight", codes: ["insufficient_space"] } }], ["conflict", { disposition: "conflict" }]].entries()) {
    const [name, response] = outcome;
    const id = `${index + 1}b`.repeat(16);
    const taskId = `task-${id}`;
    const openBase = planOpens.length;
    const windowBase = planWindows.length;
    const task = await showListed({ task_id: taskId, session_id: id, session_state: "completed",
      session_released: true, task_kind: "sync-plan", request_id: id, plan_request_id: id, session_kind: "sync-plan" });
    probe.select(taskId);
    await until(() => planOpens.length === openBase + 1);
    const ready = planSummary({ task_id: taskId, request_id: id, preflight_ready: true,
      preflight_refusal_count: 0, warning_count: 0 });
    planOpens.at(-1).resolve(ready);
    await until(() => planWindows.length === windowBase + 1);
    planWindows.at(-1).resolve(planWindow(ready));
    await until(() => task.review.review?.summary === ready && !task.review.reviewLoading);
    const executeBase = planExecutions.length;
    globalThis.planReviewHarness.callbacks.onExecute(task.review.review, executeInvoker);
    await until(() => planExecutions.length === executeBase + 1);
    planExecutions.at(-1).resolve(response);
    await until(() => task.attempts.executionAttempt === null);
    if (name === "conflict") {
      await until(() => planOpens.length === openBase + 2);
      planOpens.at(-1).resolve(ready);
      await until(() => planWindows.length === windowBase + 2);
      planWindows.at(-1).resolve(planWindow(ready));
      await until(() => !task.review.reviewLoading);
    }
    assert.equal(taskExecutionExists(task), false, `${name}: no execution was accepted`);
    assert.equal(task.review.review.summary.selection_state, "reviewing", `${name}: the selection is not committed`);
    const selectionBase = planSelections.length;
    globalThis.planReviewHarness.callbacks.onSelect(task.review.review, task.review.review.window.rows[0], false);
    await until(() => planSelections.length === selectionBase + 1);
    planSelections.at(-1).resolve({ ...ready, disposition: "applied", selection_revision: 1 });
    await until(() => planWindows.length === windowBase + (name === "conflict" ? 3 : 2));
    planWindows.at(-1).resolve(planWindow(ready));
    await until(() => task.review.review.pending === null);
    assert.equal(task.review.review.summary.selection_revision, 1, `${name}: the selection stays editable`);
  }
}

{
  // Every routing branch: the selector's current function is the function the
  // shown page displays, and it is available. Uses the real panels.js routing
  // and app.js view model in a separate work panel.
  const { createWorkPanel } = await panelModules.load("panels.js");
  const taskFunctions = globalThis.taskHarness.taskFunctionOptions;
  const work = createWorkPanel({}, { onWindow() {} }, new HTMLElement("div"), {});
  const plan = globalThis.planReviewHarness;
  const inventory = globalThis.inventoryReviewHarness;
  work.render(taskFixture({taskId:"setup", taskKind:null, form:{}, review:null, reviewLoading:false, executionExists:false}), {setup:{}});
  globalThis.setupSuspended = false;
  work.renderSettings();
  assert.ok(globalThis.setupSuspended, "Settings ends the Setup editor's visit");
  const shown = (harness) => harness.element.parentNode !== null && harness.element.hidden !== true;
  const run = { taskKind: "sync-plan", executionExists: true, executionSessionId: "1".repeat(32),
    sessionId: "1".repeat(32), sessionKind: "sync-execution", sessionState: "completed", sessionReleased: true,
    linkedVerificationStarted: false, review: null, reviewLoading: false, form: null, workPane: "plan" };
  const cases = [
    ["released run, Verify requested: Integrity page", { ...run, workPane: "verify" }, "inventory", "verify"],
    ["auxiliary Verify session: Integrity page", { ...run, sessionKind: "verify", workPane: "verify" }, "inventory", "verify"],
    ["released run, Plan requested: normal Plan view", run, "plan", "plan"],
    ["active run: normal Plan view", { ...run, sessionState: "active", sessionReleased: false }, "plan", "plan"],
    ["linked Verify while copying: linked-verify view",
      { ...run, sessionState: "active", sessionReleased: false, linkedVerificationStarted: true, workPane: "verify" },
      "plan", "verify"],
    ["restore before the Plan read, unreleased: linked-verify view",
      { ...run, executionExists: false, sessionState: "active", sessionReleased: false,
        linkedVerificationStarted: true, workPane: "verify" }, "plan", "verify"],
    ["restore before the Plan read, released: normal Plan view",
      { ...run, executionExists: false, linkedVerificationStarted: true, workPane: "verify" }, "plan", "plan"],
    ["unexecuted reviewed plan", { ...run, executionExists: false, executionSessionId: null, sessionKind: "sync-plan",
      review: {} }, "plan", "plan"],
    ["starting Plan", { taskKind: null, form: { attempt: { kind: "sync-plan" } }, review: null, reviewLoading: false,
      executionExists: false, workPane: "plan" }, "plan", "plan"],
    ["Plan review without a task kind", { taskKind: null, form: null, review: {}, reviewLoading: false,
      executionExists: false, workPane: "plan" }, "plan", "plan"],
    ["inventory-only task", { taskKind: "inventory", inventoryReview: {}, form: null, review: null,
      sessionReleased: true, workPane: "plan" }, "inventory", "verify"],
    ["starting inventory", { taskKind: null, form: { attempt: { kind: "inventory" } }, review: null,
      workPane: "plan" }, "inventory", "verify"],
  ];
  for (const [index, [name, value, page, expected]] of cases.entries()) {
    const task = taskFixture({ taskId: `task-route-${index}`, label: name, ...value });
    work.render(task);
    const harness = page === "plan" ? plan : inventory;
    assert.equal(shown(harness), true, `${name}: ${page} page shown`);
    assert.equal(shown(page === "plan" ? inventory : plan), false, `${name}: only one page shown`);
    assert.equal(harness.reviewRenders.at(-1), task, `${name}: shown page rendered last`);
    assert.equal(work.reviewShown, true, `${name}: a task review page is shown`);
    const current = taskFunctions(task).filter((option) => option.current);
    assert.deepEqual(current.map((option) => [option.id, option.available]), [[expected, true]],
      `${name}: the shown function is the one available current option`);
  }
}
process.stdout.write("ok");
