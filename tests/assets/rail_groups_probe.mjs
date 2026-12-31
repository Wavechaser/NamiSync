// M2-B10b: the rail's task groups and filter. A task's group follows its
// card's colour (task_status.js cardTone, taskGroup): of the tasks that ended,
// only a green card, or the gray one of a user's cancel, is Finished. The
// filter hides cards and never removes one.
// argv[3]: every way a session can end, with the host's own answer whether it is
// settled (tests/workflows/_settled_outcomes.py).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { FakeElement, importAsset, installFakeDom } from "./fake_dom.mjs";
import { liveSnapshot, taskFixture, taskWith, terminalSnapshot } from "./task_fixture.mjs";

const document = installFakeDom();
const assets = new Map();
const { TASK_GROUPS, cardTone, closeFinishedRule, railDigest, taskGroup, taskStatusDigest } = await importAsset(process.argv[2], "task_status.js", assets);
const { createTaskRecord, endedChecks, observeDrain, observeExecution, mismatchCleared, observeRelease, observeSession, observeVisibility, scanUnread } = await importAsset(process.argv[2], "task_record.js", assets);
const { createTaskRail } = await importAsset(process.argv[2], "rail.js", assets);
const { cause } = await importAsset(process.argv[2], "causes.js", assets);

const SESSION = "5".repeat(32), PLAN = "2".repeat(32);
const walk = (node) => [node, ...node.children.flatMap(walk)];
const callbacks = Object.fromEntries(["onCreate", "onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings",
  "onPauseAll", "onResumeAll", "onStopAll", "onCloseFinished"].map((name) => [name, () => {}]));

const FORM = { source: null, target: null, attempt: null, canPlanAgain: false, setup: { can_edit: false } };
const task = (fields = {}) => taskFixture({ taskId: "task", label: "Task", taskKind: null, sessionKind: null, sessionId: null,
  sessionState: null, sessionReleased: false, review: null, inventoryReview: null, error: null, inventoryError: null,
  startMessage: null, close: null, executionExists: false, executionAttempt: null, workPane: "plan", planRequestId: null,
  snapshot: null, form: FORM, ...fields });
const kindOf = (kind) => ["sync-plan", "sync-execution"].includes(kind) ? "sync-plan"
  : ["comparison", "storage"].includes(kind) ? kind : "inventory";
const live = (kind, state, fields = {}, snapshot = {}) => task({ taskKind: kindOf(kind), sessionKind: kind, sessionId: SESSION,
  sessionState: "active", planRequestId: PLAN, executionExists: kind === "sync-execution",
  snapshot: liveSnapshot(SESSION, state, snapshot), ...fields });
const result = (fields) => ({ ...terminalSnapshot("task", SESSION, 3).terminal_result, ...fields });
const ended = (kind, state, value = {}, fields = {}) => task({ taskKind: kindOf(kind), sessionKind: kind, sessionId: SESSION,
  sessionState: state, sessionReleased: true, planRequestId: PLAN, executionExists: kind === "sync-execution",
  snapshot: { ...terminalSnapshot("task", SESSION, 3), session_state: state, lifecycle_state: state, terminal_result: result(value) },
  ...fields });
const start = (attempt) => ({ form: { ...FORM, attempt: { kind: "sync-plan", running: true, dispatched: false, recovery: null, ...attempt } } });
const plan = { review: { summary: { source_path: "a", target_path: "b", selection_state: "reviewing" } } };
const lost = { drainUnavailable: true, recoveryRetry: () => {} };
const UNKNOWN = { closeBlockReason: cause("outcome_unconfirmed") };
const fixed = { state: "fixed-unknown", message: cause("outcome_unconfirmed") };
const visibility = (kind, recovery) => ({ kind, sessionId: SESSION, reviewCommand: true, pending: true, recovery, message: cause("visibility_updating") });
const execution = (headline, fields = {}, state = "completed") => ended("sync-execution", state, { headline, ...fields });

// name, task, tone, group, view.
const STATES = [
  ["blank Setup", task(), "new", "not-started"],
  ["folders typed", task({ form: { ...FORM, source: { text: "C:\\a" }, target: { text: "D:\\b" } } }), "new", "not-started"],
  ["folder check", task(start({})), "planning", "active"],
  ["start sent", task(start({ dispatched: true })), "planning", "active"],
  ["batch pair's start sent, its origin or its child", task(), "new", "active", { batchState: "submitting", closeBlockReason: cause("close_batch_pair") }],
  // Not sent, so not started; batchState still says that closing the task would drop them.
  ["batch pairs not sent", task(), "new", "not-started", { batchState: "queued" }],
  ["scan waiting", live("inventory", "pending"), "waiting", "active"],
  ["storage waiting", live("storage", "pending"), "waiting", "active"],
  ["storage scan", live("storage", "running"), "planning", "active"],
  ["storage gaps", ended("storage", "completed", {integrity:"not-run"}, {scanUnread:true}), "completed", "finished"],
  ["storage canceled", ended("storage", "canceled", {headline:"canceled", canceled:true}), "canceled", "finished"],
  ["storage refused", ended("storage", "refused", {headline:"refused",
    error:"The total size is too large. Choose a smaller folder."}), "error", "attention"],
  ["recorded comparison canceled", ended("comparison", "canceled", {headline:"canceled", canceled:true},
    {form:{...FORM, setup:{record:true}}}), "canceled", "finished"],
  ["storage failed", ended("storage", "failed", {headline:"failed"}), "error", "attention"],
  ["scanning", live("inventory", "running"), "planning", "active"],
  ["planning", live("sync-plan", "running"), "planning", "active"],
  ["committed, waiting", live("sync-execution", "pending"), "waiting", "active"],
  ["held", live("sync-execution", "held"), "paused", "active"],
  ["running", live("sync-execution", "running"), "executing", "active"],
  ["pausing", live("sync-execution", "pausing"), "executing", "active"],
  ["paused", live("sync-execution", "paused"), "paused", "active"],
  ["waiting to resume", live("sync-execution", "pending", {}, { session_progress: "continuation" }), "waiting", "active"],
  ["canceling", live("sync-execution", "canceling"), "executing", "active"],
  ["finishing", live("sync-execution", "completed"), "waiting", "active"],
  ["verifying", live("verify", "running"), "verifying", "active"],
  ["linked verify", live("sync-execution", "running", {}, { phase: "verify" }), "verifying", "active"],
  // The session says more than a control whose reply was lost.
  ["control unknown", live("sync-execution", "running", { reviewOutcome: { sessionId: SESSION, recovery: fixed, actionName: "pause" } }), "executing", "active"],
  ["independent Cancel unknown", live("sync-execution", "running", { executionControlAttempt: { sessionId: SESSION, independent: true, recovery: fixed } }), "executing", "active"],
  ["verification control unknown", live("verify", "running", { inventoryAction: { kind: "integrity-control", reviewCommand: true, sessionId: SESSION, recovery: fixed } }), "verifying", "active"],
  ["running, closing", live("sync-execution", "canceling", { close: { state: "waiting", recovery: null } }), "executing", "active"],

  ["plan ready, unread", ended("sync-plan", "completed"), "plan", "ready"],
  ["plan ready, read", ended("sync-plan", "completed", {}, plan), "plan", "ready"],
  // It touches only the review.
  ["selection change unknown", ended("sync-plan", "completed", {}, { ...plan, reviewOutcome: { sessionId: SESSION, recovery: fixed, actionName: "selection" } }), "plan", "ready"],
  ["batch pair's plan ready before its start's reply", ended("sync-plan", "completed"), "plan", "ready", { batchState: "submitting" }],
  ["plan ready, closing", ended("sync-plan", "completed", {}, { ...plan, close: { state: "sending", recovery: null } }), "plan", "ready"],

  ["execution", execution("success"), "completed", "finished"],
  ["execution without changes", execution("all-noop"), "completed", "finished"],
  ["execution, closing", ended("sync-execution", "completed", {}, { close: { state: "sending", recovery: null } }), "completed", "finished"],
  ["scan", ended("inventory", "completed", { integrity: "not-run" }), "completed", "finished"],
  ["Acknowledge sent", ended("inventory", "completed", {}, { inventoryAction: visibility("acknowledge", null) }), "completed", "finished"],
  ["verification", ended("verify", "completed"), "completed", "finished"],
  ["baseline created", ended("verify", "completed", { headline: "verification-incomplete", integrity: "baselined" }), "completed", "finished"],
  // A user's cancel.
  ["execution canceled", execution("canceled", { canceled: true }, "canceled"), "canceled", "finished"],
  ["planning canceled", ended("sync-plan", "canceled", { headline: "canceled", canceled: true }), "canceled", "finished"],
  ["scan canceled", ended("inventory", "canceled", { headline: "canceled", canceled: true }), "canceled", "finished"],
  ["verification canceled", ended("verify", "canceled", { headline: "canceled", canceled: true, integrity: "incomplete" }), "canceled", "finished"],
  ["execution canceled before it started", execution("canceled", { canceled: true, disposition: "unrun", integrity: "not-run" }, "canceled"), "canceled", "finished"],
  ["verification canceled before it started", ended("verify", "canceled", { headline: "canceled", canceled: true, disposition: "unrun", integrity: "not-run" }), "canceled", "finished"],

  // A canceled run keeps what had happened in it by then.
  ...["recording", "audit"].flatMap((axis) => [["execution", "sync-execution"], ["planning", "sync-plan"], ["scan", "inventory"], ["verification", "verify"]]
    .flatMap(([name, kind]) => ["ran", "unrun"].map((disposition) => [`${name} canceled, ${disposition}, its ${axis} degraded`,
      ended(kind, "canceled", { headline: "canceled", canceled: true, integrity: "not-run", disposition, [axis]: "degraded" }), "degraded", "attention"]))),
  ["verification canceled after a mismatch", ended("verify", "canceled", { headline: "mismatch", canceled: true, integrity: "mismatch" }), "error", "attention"],
  ...["modified", "missing"].map((integrity) => [`verification canceled, a file ${integrity}`,
    ended("verify", "canceled", { headline: "canceled", canceled: true, integrity }), "degraded", "attention"]),
  ["execution failed", execution("failed", { filesystem: "failed" }, "failed"), "error", "attention"],
  // Unsupported and blocked items, and items a forced stop left, make a run partial or failed.
  ["execution partial", execution("partial"), "error", "attention"],
  ["execution that never ran", execution("refused", { disposition: "unrun" }, "refused"), "error", "attention"],
  ["execution mismatch", execution("mismatch", { integrity: "mismatch" }), "error", "attention"],
  ["execution mismatch, then canceled", execution("mismatch", { integrity: "mismatch", canceled: true }, "canceled"), "error", "attention"],
  ["execution verification incomplete", execution("verification-incomplete", { integrity: "incomplete" }), "degraded", "attention"],
  ["item recording degraded", execution("degraded", { recording: "degraded" }), "degraded", "attention"],
  ["History recording degraded", execution("degraded", { audit: "degraded" }), "degraded", "attention"],
  ["scan, History recording degraded", ended("inventory", "completed", { headline: "degraded", audit: "degraded" }), "degraded", "attention"],
  ["read plan's run without its result", ended("sync-execution", "completed", {}, { snapshot: null, ...plan }), "error", "attention"],
  ["planning failed", ended("sync-plan", "failed", { headline: "failed" }), "error", "attention"],
  ["planning refused", ended("sync-plan", "refused", { headline: "refused" }), "error", "attention"],
  ["plan limit", ended("sync-plan", "refused", { headline: "refused",
    review_refusal: { tree_kind: "plan", axis: "rows", population: "items", row_limit: 5 } }), "error", "attention"],
  ["scan failed", ended("inventory", "failed", { headline: "failed" }), "error", "attention"],
  ["scan refused", ended("inventory", "refused", { headline: "refused" }), "error", "attention"],
  ["verification mismatch", ended("verify", "completed", { headline: "mismatch", integrity: "mismatch" }), "error", "attention"],
  ["verification incomplete", ended("verify", "completed", { headline: "verification-incomplete", integrity: "incomplete" }), "degraded", "attention"],
  ["first Plan read failed", ended("sync-plan", "completed", {}, { error: cause("plan_unavailable") }), "attention", "attention"],
  ["first Inventory read failed", ended("inventory", "completed", {}, { inventoryError: cause("inventory_unavailable") }), "attention", "attention"],
  ["refused later scan", ended("inventory", "refused", {}, { inventoryError: cause("inventory_refused_scan") }), "attention", "attention"],
  ["start unknown", task(start({ dispatched: true, running: false, recovery: fixed })), "error", "attention", UNKNOWN],
  ["updates lost", live("sync-execution", "running", lost), "error", "attention"],
  ["Close refused", ended("sync-execution", "completed", {}, { close: { state: "failed", recovery: null }, error: cause("close_refused") }), "attention", "attention"],
  ["Close unknown", ended("sync-execution", "completed", {}, { close: { state: "uncertain", recovery: fixed } }), "unavailable", "attention", UNKNOWN],
];
// What only the page knows moves a task into Needs attention whatever its card's colour.
const PAGE_FACTS = [
  ["Execute unknown", ended("sync-plan", "completed", {}, plan), "plan", UNKNOWN],
  ["Close to retry", ended("sync-execution", "completed", {}, { close: { state: "retry", recovery: null }, closeMessage: cause("close_pending") }), "completed"],
  ["replaced but not closed", execution("canceled", { canceled: true }, "canceled"), "canceled", { unclosedNotice: cause("replace_unclosed", { action: "Close" }) }],
  ["batch pair unknown, its origin or its child", task(), "new", { batchState: "unknown", closeBlockReason: cause("close_batch_pair") }],
  ["Acknowledge unknown", ended("inventory", "completed", {}, { inventoryAction: visibility("acknowledge", fixed) }), "completed"],
  ["Restore unknown", ended("inventory", "completed", {}, { inventoryAction: visibility("restore", fixed) }), "completed"],
  ["Inventory read failed beside a Plan", ended("sync-execution", "completed", {}, { inventoryError: cause("inventory_unavailable") }), "completed"],
];

const GROUPS = TASK_GROUPS.map(([key]) => key);
assert.deepEqual(TASK_GROUPS.map(([, label]) => label),
  ["Needs attention", "Ready for review", "Active", "Finished", "Not started"]);
const viewOf = (view = {}) => ({ bulkResumeAvailable: false, closeBlockReason: null, unclosedNotice: null, ...view });
const cardsOf = (rail) => walk(rail.element).filter((node) => node.dataset.taskLabel !== undefined);
{
  // The first list paints all restored cards before any Setup has been read.
  const rail = createTaskRail(callbacks);
  const saved = [
    ["sync-plan", ["Left", "Right"], ["Source:", "Target:"]],
    ["comparison", ["First", "Second"], ["A:", "B:"]],
    ["inventory", ["Photos"], ["Folder:"]],
    ["storage", ["Archive"], ["Folder:"]],
  ];
  const records = saved.map(([kind, labels]) => createTaskRecord({
    task_id: kind, task_kind: kind, prior_session_id: SESSION, restore_state: "ready",
    session_id: null, session_state: null, session_released: false, folder_labels: labels,
  }, kind));
  rail.render(records, null, null, "task", null, new Map());
  const lines = ["Plan again for a fresh review.", "Select Compare to rescan.", "Full scan checks the whole folder.", "Select Scan to rescan."];
  cardsOf(rail).forEach((card, i) => {
    const status = card.children[1];
    assert.deepEqual([status.textContent, status.title], [lines[i], taskStatusDigest(records[i]).detail]);
    assert.equal(card.ariaDescription, status.title);
    const paths = walk(card).filter(node => node.classList.contains("nami-labeled-path") && !node.hidden);
    assert.deepEqual(paths.map(row => row.children[0].textContent), saved[i][2]);
    assert.deepEqual(paths.map(row => row.children[1].title), saved[i][1]);
    assert.equal(records[i].attempts.start.form, null);
  });
  assert.equal(cardsOf(rail).length, saved.length);
}
{
  const rail = createTaskRail(callbacks);
  for (const [name, value, tone, group, view] of [...STATES,
    ...PAGE_FACTS.map(([name, value, tone, view]) => [name, value, tone, "attention", view])]) {
    const digest = taskStatusDigest(value, true, viewOf(view));
    if (name === "storage gaps") assert.equal(digest.title, "Storage ready");
    if (name === "storage canceled") assert.equal(digest.title, "Storage canceled");
    assert.deepEqual([cardTone(value, digest), taskGroup(value, viewOf(view))], [tone, group], name);
    rail.render([value], null, null, "task", null, new Map([[value.id, viewOf(view)]]));
    const status = cardsOf(rail)[0].children[1];
    if (name === "storage refused") {
      assert.equal(status.textContent, "Select task to review issues.");
      assert.match(status.title, /Choose a smaller folder/);
    }
    if (name === "recorded comparison canceled") {
      assert.equal(digest.title, "Comparison incomplete");
      assert.match(status.textContent, /Canceled/);
    }
    assert.equal(cardsOf(rail)[0].dataset.headlineStatus, tone, `${name}: the card shows the tone its group reads`);
  }
}
{
  // Whatever an ended run reports, its card's colour alone decides its group.
  const HEADLINES = ["failed", "partial", "refused", "mismatch", "canceled", "verification-incomplete", "degraded", "all-noop", "success"];
  const seen = new Set();
  for (const kind of ["sync-execution", "inventory", "verify", "baseline", "rebaseline", "sync-plan"]) {
    for (const state of ["completed", "failed", "canceled", "refused"]) {
      for (const headline of HEADLINES) {
        for (const [recording, audit] of [["ok", "ok"], ["degraded", "ok"], ["ok", "degraded"]]) {
          const value = ended(kind, state, { headline, recording, audit, canceled: state === "canceled",
            disposition: state === "refused" ? "unrun" : "ran", integrity: headline === "mismatch" ? "mismatch" : "incomplete" });
          const tone = cardTone(value, taskStatusDigest(value, true));
          const expected = tone === "plan" ? "ready" : ["completed", "canceled"].includes(tone) ? "finished" : "attention";
          assert.equal(taskGroup(value), expected, [kind, state, headline, recording, audit].join(" "));
          assert.notEqual(tone === "canceled" && state !== "canceled" && headline !== "canceled", true,
            "only a cancel is gray");
          if ([recording, audit].includes("degraded")) assert.notEqual(expected, "finished", "a degraded run is not Finished");
          seen.add(tone);
        }
      }
    }
  }
  assert.deepEqual([...seen].sort(), ["canceled", "completed", "degraded", "error", "plan"]);
}

{
  // In step with the host (workflows/views.py outcome_settled): what it calls settled is
  // Finished here, and only the results listed are Finished while the host keeps the task.
  const KEPT = [
    // A check stopped part way: the wire cannot say whether it had met an error.
    ...["sync-execution", "baseline", "verify", "rebaseline"].map((kind) => `${kind} canceled incomplete ok ok`),
  ].sort();
  const cases = JSON.parse(readFileSync(process.argv[3], "utf8"));
  const kept = new Set();
  let settled = 0;
  for (const value of cases) {
    const { headline, integrity, recording, audit } = value.result;
    const group = taskGroup(ended(value.kind, value.state, value.result));
    const owing = closeFinishedRule(ended(value.kind, value.state, value.result, { checkUnanswered: true }));
    assert.equal(owing.group, group, value.name);
    assert.notEqual(owing.withheld, null, value.name);
    const unread = taskGroup(ended(value.kind, value.state, value.result, { scanUnread: true }));
    if (value.kind === "storage") assert.equal(unread, group, value.name);
    else assert.notEqual(unread, "finished", value.name);
    if (value.settled) {
      settled += 1;
      assert.equal(group, "finished", `the host calls it settled: ${value.name}`);
    } else if (group === "finished") kept.add([value.kind, headline, integrity, recording, audit].join(" "));
  }
  assert.ok(settled > 0 && settled < cases.length, "the host's table holds both answers");
  assert.deepEqual([...kept].sort(), KEPT, "Finished here, but the host keeps the task");
}

{
  // What an earlier run found stands on the card until a later run answers it, through
  // later scans, cancels and list reads; the task's pages word their own session.
  const EXECUTION = "e".repeat(32);
  // read: one row of the task list; a start's receipt says nothing of the task's scans.
  const summary = (taskKind, kind, id, state, released, read = {}) => ({ task_id: "task", session_id: id, session_state: state,
    session_released: released, task_kind: taskKind, session_kind: kind, request_id: "9".repeat(32), predecessor: null,
    plan_request_id: taskKind === "sync-plan" ? PLAN : null, execution_session_id: taskKind === "sync-plan" ? EXECUTION : null, ...read });
  // Each release and the following list reads report the same task facts.
  const run = (taskKind, ...sessions) => {
    let value = null, facts = { scan_unread: false, check_unanswered: false, mismatch_cleared: false };
    sessions.forEach(([kind, state, fields, changes], index) => {
      const id = kind === "sync-execution" ? EXECUTION : String(index).repeat(32);
      const admitted = summary(taskKind, kind, id, "active", false);
      if (value === null) value = createTaskRecord(admitted, "Task");
      else observeSession(value, admitted);
      const snapshot = { ...terminalSnapshot("task", id, 3), session_state: state, lifecycle_state: state, terminal_result: result(fields) };
      // The same end, read twice.
      for (let read = 0; read < 2; read += 1) assert.equal(observeDrain(value, id, snapshot), true);
      facts = { ...facts, ...changes };
      if (taskKind === "inventory") facts.mismatch_cleared = null;
      observeRelease(value, id, facts.scan_unread, facts.check_unanswered, facts.mismatch_cleared);
      for (let read = 0; read < 2; read += 1) observeSession(value, summary(taskKind, kind, id, state, true, facts));
    });
    return value;
  };
  const sync = (headline, state = "completed", fields = {}) => ["sync-execution", state, { headline, integrity: "not-run", ...fields }];
  const verify = (headline, integrity, fields = {}) => ["verify", "completed", { headline, integrity, ...fields }];
  const stopped = (kind, fields = {}) => [kind, "canceled", { headline: "canceled", canceled: true, integrity: "not-run", ...fields }];
  const refresh = ["inventory", "completed", { integrity: "not-run" }], refreshStopped = stopped("inventory");
  const owing = { check_unanswered: true }, answered = { check_unanswered: false };
  const clean = [...verify("success", "verified"), answered], other = [...verify("success", "verified"), owing];
  const wrong = [...verify("mismatch", "mismatch"), { ...owing, mismatch_cleared: false }];
  const covers = [...verify("success", "verified"), { ...answered, mismatch_cleared: true }];
  const partly = [...refresh, { scan_unread: true }], whole = [...refresh, { scan_unread: false }];
  const UNREAD = "Part of this location could not be scanned.";
  const baseline = ["baseline", "completed", { integrity: "baselined" }];
  const queued = stopped("verify", { disposition: "unrun" }), midway = stopped("verify", { integrity: "incomplete" });
  const failed = sync("failed", "failed", { filesystem: "failed", error: "Disk error." }), partial = sync("partial", "completed", { filesystem: "partial" });
  const refused = sync("refused", "refused", { disposition: "unrun" }), mismatch = sync("mismatch", "completed", { integrity: "mismatch", phases: [{ phase: "verify", status: "completed" }] });
  const incomplete = sync("verification-incomplete", "completed", { integrity: "incomplete" });
  // Lost History beside a finding on files.
  const mismatchLost = sync("mismatch", "completed", { ...mismatch[2], audit: "degraded" });
  const missingLost = [...verify("verification-incomplete", "missing", { audit: "degraded" }), owing];
  const audit = sync("degraded", "completed", { audit: "degraded" });
  const later = (subject, how = "completed") => `A later ${subject} ${how}.`;
  const degradedScan = ["inventory", "completed", { headline: "degraded", integrity: "not-run", audit: "degraded" }];
  const AUDIT = "History recording degraded: some or all of this run may be missing from History. This does not affect your files.";
  const scanned = later("inventory scan"), scanStopped = later("inventory scan", "was canceled");
  const FINDINGS = [
    // sessions, title, tone, line, detail
    [[failed, refresh], "Execution failed", "error", scanned, `Disk error. ${scanned}`],
    [[failed, refreshStopped], "Execution failed", "error", scanStopped, `Disk error. ${scanStopped}`],
    [[partial, refresh], "Execution needs review", "error", scanned, `Execution needs review. ${scanned}`],
    [[refused, refresh], "Execution did not start", "error", scanned, `Execution did not start. ${scanned}`],
    [[mismatch, refresh], "Verification mismatch", "error", scanned, `Verification mismatch. ${scanned}`],
    [[incomplete, refresh], "Verification incomplete", "degraded", scanned, `Verification incomplete. ${scanned}`],
    [[audit, refresh], "Execution completed with issues", "degraded", `History recording degraded. ${scanned}`, null],
    // Only a new run answers these.
    ...[[failed, "Execution failed", "error"], [partial, "Execution needs review", "error"], [refused, "Execution did not start", "error"],
      [incomplete, "Verification incomplete", "degraded"]].flatMap(([first, title, tone]) => [
      [[first, clean], title, tone, later("verification"), null], [[first, clean, refresh], title, tone, scanned, null]]),
    // A clean Verify that did not clear the execution's mismatch.
    [[mismatch, clean], "Verification mismatch", "error", later("verification"), null],
    [[mismatch, clean, refresh], "Verification mismatch", "error", scanned, null],
    [[mismatch, covers, wrong, clean], "Verification mismatch", "error", later("verification"), null],
    [[mismatch, queued], "Verification mismatch", "error", later("verification", "was canceled"), null],
    [[mismatch, midway, refresh], "Verification mismatch", "error", scanned, null],
    [[mismatch, baseline, refresh], "Verification mismatch", "error", scanned, null],
    [[mismatch, ["baseline", "completed", { integrity: "verified" }], refresh], "Verification mismatch", "error", scanned, null],
    [[mismatch, verify("degraded", "verified", { audit: "degraded" }), refresh], "Verification mismatch", "error", scanned, null],
    [[mismatch, verify("success", "not-run")], "Verification mismatch", "error", later("verification"), null],
    [[mismatchLost, clean], "Verification mismatch", "error", `History recording degraded. ${later("verification")}`, null],
    // A Verify of the task has its own finding, beside the execution's.
    [[failed, wrong, refresh], "Execution failed", "error", scanned, null],
    [[sync("success"), wrong, refresh], "Verification needs review", "error", scanned, null],
    [[incomplete, wrong, refresh], "Verification needs review", "error", scanned, null],
    // An unread scan stands across the task's later sessions, behind any other finding.
    [[sync("success"), partly, clean], "Inventory scan incomplete", "degraded", later("verification"), `${UNREAD} ${later("verification")}`],
    [[sync("success"), partly, refreshStopped], "Inventory scan incomplete", "degraded", scanStopped, `${UNREAD} ${scanStopped}`],
    [[audit, partly, clean], "Execution completed with issues", "degraded", `History recording degraded. ${later("verification")}`, null],
    [[mismatch, covers, partly, clean], "Inventory scan incomplete", "degraded", later("verification"), null],
  ];
  const CHECKS = [
    [[wrong, other], "Verification needs review", "error", later("verification"), null],
    [[wrong, baseline, refresh], "Verification needs review", "error", scanned, null],
    [[wrong, refresh], "Verification needs review", "error", scanned, `Verification needs review. ${scanned}`],
    [[wrong, refresh, refreshStopped], "Verification needs review", "error", scanStopped, null],
    [[wrong, queued], "Verification needs review", "error", later("verification", "was canceled"), null],
    [[wrong, midway, refresh], "Verification needs review", "error", scanned, null],
    [[wrong, ["baseline", "completed", { integrity: "not-run" }]], "Verification needs review", "error", later("baseline"), null],
    [[[...stopped("verify", { headline: "mismatch", integrity: "mismatch" }), owing], refresh], "Verification needs review", "error", scanned,
      `Verification needs review. It was canceled before it finished. ${scanned}`],
    [[verify("degraded", "verified", { audit: "degraded" }), refresh], "Verification completed", "degraded", `History recording degraded. ${scanned}`, null],
    // The files of a check and its lost History each stand until their own answer.
    [[missingLost, [...refresh, answered]], "Verification completed", "degraded", `History recording degraded. ${scanned}`, `${AUDIT} ${scanned}`],
    [[missingLost, [...refresh, answered], midway, refresh], "Verification completed", "degraded", `History recording degraded. ${scanned}`, null],
    [[[...verify("verification-incomplete", "missing", { audit: "degraded", recording: "degraded" }), owing], [...refresh, answered]],
      "Verification completed", "degraded", `History recording degraded. ${scanned}`, `${AUDIT} ${scanned}`],
    // One that did not complete keeps its own words.
    [[[...stopped("verify", { headline: "mismatch", integrity: "mismatch", audit: "degraded" }), owing], [...refresh, answered]],
      "Verification needs review", "error", `History recording degraded. ${scanned}`, null],
    [[missingLost, other], "Verification incomplete", "degraded", `History recording degraded. ${later("verification")}`, null],
    // Nor does one that took no file, whatever it reports.
    [[wrong, ["baseline", "completed", { headline: "degraded", integrity: "not-run", audit: "degraded" }], refresh], "Verification needs review", "error", scanned, null],
    // A canceled check answers none, whatever it had found; the worse finding shows.
    [[wrong, stopped("verify", { integrity: "modified" }), refresh], "Verification needs review", "error", scanned, null],
    [[[...stopped("verify", { integrity: "modified" }), owing], midway, refresh], "Verification canceled", "degraded", scanned,
      `Verification canceled. A checked file had been modified. ${scanned}`],
  ];
  const ANSWERED = [
    ["sync-plan", [mismatch, covers], "Verification completed"], ["sync-plan", [mismatch, covers, refresh], "Inventory scan completed"],
    ["sync-plan", [mismatch, covers, baseline, refresh], "Inventory scan completed"], ["sync-plan", [mismatch, wrong, covers, refresh], "Inventory scan completed"],
    ["sync-plan", [mismatch, covers, wrong, covers], "Verification completed"],
    ["sync-plan", [sync("success"), partly, whole], "Inventory scan completed"], ["inventory", [partly, whole], "Inventory scan completed"],
    ["sync-plan", [sync("canceled", "canceled", { canceled: true }), refresh], "Inventory scan completed"],
    ["sync-plan", [sync("canceled", "canceled", { canceled: true, disposition: "unrun" }), refresh], "Inventory scan completed"],
    ["sync-plan", [sync("success"), refresh], "Inventory scan completed"],
    ["inventory", [refresh, wrong, clean], "Verification completed"], ["inventory", [refresh, wrong, clean, refresh], "Inventory scan completed"],
    // A check that never ran says nothing of the files, and a scan answers a scan.
    ["inventory", [refresh, ["verify", "refused", { headline: "refused", disposition: "unrun" }], refresh], "Inventory scan completed"],
    ["inventory", [["inventory", "failed", { headline: "failed" }], refresh], "Inventory scan completed"],
    ["inventory", [refresh, wrong, other, clean], "Verification completed"],
    ["inventory", [refresh, midway, refresh], "Inventory scan completed"],
    ["inventory", [refresh, missingLost, clean], "Verification completed"], ["inventory", [refresh, missingLost, other, [...refresh, answered]], "Inventory scan completed"],
  ];
  for (const [taskKind, sessions, title, tone, line, detail] of [...FINDINGS.map((row) => ["sync-plan", ...row]),
    ...CHECKS.map(([sessions, ...row]) => ["inventory", [refresh, ...sessions], ...row])]) {
    const name = sessions.map(([kind, , fields]) => `${kind} ${fields.headline ?? "success"}`).join(", ");
    const value = run(taskKind, ...sessions);
    const digest = railDigest(value, true), own = taskStatusDigest(value, true);
    assert.deepEqual([digest.title, cardTone(value, digest), digest.line, taskGroup(value)], [title, tone, line, "attention"], name);
    if (detail !== null) assert.equal(digest.detail, detail, name);
    assert.ok(digest.detail.endsWith(line.slice(line.indexOf("A later"))), name);
    const [lastKind, lastState] = sessions.at(-1);
    assert.deepEqual([own.title, own.state], [`${{ inventory: "Inventory scan", verify: "Verification", baseline: "Baseline" }[lastKind]} ${lastState}`,
      lastState], `${name}: its own session's words do not change`);
    const rail = createTaskRail(callbacks);
    rail.render([value], null, null);
    const card = cardsOf(rail)[0];
    assert.deepEqual([card.dataset.headlineStatus, card.ariaLabel], [tone, `Task: ${title}`], name);
    const texts = walk(card).map((node) => node.textContent);
    assert.ok(texts.includes(title) && texts.includes(line), `${name}: ${texts.join(" / ")}`);
  }
  // A yellow finding of the current session's own does not hide an earlier red one; it ends the line.
  const auditLine = "History recording degraded.";
  for (const [taskKind, sessions, title, line, detail] of [
    ["sync-plan", [failed, degradedScan], "Execution failed", `A later inventory scan completed · ${auditLine}`, `Disk error. ${scanned} ${AUDIT}`],
    ["sync-plan", [partial, stopped("inventory", { audit: "degraded" })], "Execution needs review", `A later inventory scan was canceled · ${auditLine}`,
      `Execution needs review. ${scanStopped} ${AUDIT}`],
    ["sync-plan", [sync("failed", "failed", { filesystem: "failed", audit: "degraded" }), degradedScan], "Execution failed",
      `${auditLine} A later inventory scan completed · ${auditLine}`, `Execution failed. ${AUDIT} ${scanned} ${AUDIT}`],
    ["sync-plan", [failed, verify("verification-incomplete", "incomplete")], "Execution failed", later("verification", "was incomplete"),
      `Disk error. ${later("verification", "was incomplete")}`],
    ["sync-plan", [failed, verify("verification-incomplete", "baselined", { audit: "degraded" })], "Execution failed",
      `A later verification completed · ${auditLine}`, `Disk error. ${later("verification")} ${AUDIT}`],
    ["sync-plan", [failed, verify("verification-incomplete", "modified")], "Execution failed",
      "A later verification was incomplete.", `Disk error. A later verification was incomplete.`],
    ["sync-plan", [failed, stopped("verify", { integrity: "modified" })], "Execution failed",
      `${later("verification", "was canceled")} A checked file had been modified.`, `Disk error. ${later("verification", "was canceled")} A checked file had been modified.`],
    ["inventory", [refresh, wrong, degradedScan], "Verification needs review", `A later inventory scan completed · ${auditLine}`,
      `Verification needs review. ${scanned} ${AUDIT}`],
  ]) {
    const value = run(taskKind, ...sessions), digest = railDigest(value, true), name = `${title}, ${line}`;
    assert.deepEqual([digest.title, cardTone(value, digest), digest.line, digest.detail, taskGroup(value)], [title, "error", line, detail, "attention"], name);
    assert.equal(taskStatusDigest(value, true).state, "degraded", `${name}: its own session's words do not change`);
    const rail = createTaskRail(callbacks);
    rail.render([value], null, null);
    assert.ok(walk(cardsOf(rail)[0]).some((node) => node.textContent === line), name);
  }
  // The unread scan itself is the current session's own finding: its card says so from its
  // release, beside its warnings, and an earlier red one still shows before it.
  const scanLine = "Some items couldn’t be scanned.";
  for (const [taskKind, sessions, title, tone, line, detail] of [
    ["inventory", [partly], "Inventory scan incomplete", "degraded", scanLine, UNREAD],
    ["inventory", [refresh, wrong, clean, partly], "Inventory scan incomplete", "degraded", scanLine, UNREAD],
    ["inventory", [[...degradedScan, { scan_unread: true }]], "Inventory scan incomplete", "degraded", `${scanLine} ${auditLine}`, `${UNREAD} ${AUDIT}`],
    ["sync-plan", [incomplete, partly], "Inventory scan incomplete", "degraded", scanLine, UNREAD],
    ["sync-plan", [failed, partly], "Execution failed", "error", `${scanned} ${UNREAD}`, `Disk error. ${scanned} ${UNREAD}`],
  ]) {
    const value = run(taskKind, ...sessions), digest = railDigest(value, true);
    assert.deepEqual([digest.title, cardTone(value, digest), digest.line, digest.detail, taskGroup(value)], [title, tone, line, detail, "attention"], `${title}, ${line}`);
    assert.equal(taskStatusDigest(value, true).title, "Inventory scan completed", "the task's pages word their own session");
    const rail = createTaskRail(callbacks);
    rail.render([value], null, null);
    assert.ok(walk(cardsOf(rail)[0]).some((node) => node.textContent === line), line);
  }
  {
    // While a later session runs the card shows it, and the fact stays through its receipt.
    const value = run("inventory", partly);
    observeSession(value, summary("inventory", "verify", SESSION, "active", false));
    assert.deepEqual([scanUnread(value), railDigest(value, true).title, taskGroup(value)], [true, "Verifying", "active"]);
    observeDrain(value, SESSION, terminalSnapshot("task", SESSION, 3));
    observeRelease(value, SESSION, true);
    assert.equal(taskGroup(value), "attention");
    // A release whose reply was lost: the next list read says it instead.
    const late = run("inventory", refresh);
    observeSession(late, summary("inventory", "inventory", "0".repeat(32), "completed", true, { scan_unread: true }));
    assert.equal(railDigest(late, true).title, "Inventory scan incomplete");
    // And a list read after a scan that read everything takes it back.
    observeSession(late, summary("inventory", "inventory", "0".repeat(32), "completed", true, { scan_unread: false }));
    assert.deepEqual([scanUnread(late), railDigest(late, true).title], [false, "Inventory scan completed"]);
    // A rescan that read everything keeps the earlier scan's word until its release.
    const again = run("inventory", partly);
    observeSession(again, summary("inventory", "inventory", SESSION, "active", false));
    observeDrain(again, SESSION, { ...terminalSnapshot("task", SESSION, 3), terminal_result: result({ integrity: "not-run" }) });
    assert.equal(railDigest(again, true).title, "Inventory scan incomplete");
    observeRelease(again, SESSION, false);
    assert.equal(railDigest(again, true).title, "Inventory scan completed");
    // It says nothing over a card that is in trouble of its own.
    const troubled = ended("inventory", "completed", { integrity: "not-run" }, { scanUnread: true, error: cause("close_refused") });
    assert.deepEqual([railDigest(troubled, true).title, railDigest(troubled, true).state], ["Error", "error"]);
    // A failed scan is red on its own.
    assert.equal(railDigest(run("inventory", partly, ["inventory", "failed", { headline: "failed" }]), true).title, "Inventory scan failed");
  }
  // Of two yellow ones the current session's own shows.
  assert.equal(railDigest(run("sync-plan", incomplete, degradedScan), true).title, "Inventory scan completed");
  for (const [taskKind, sessions, title] of ANSWERED) {
    const value = run(taskKind, ...sessions), digest = railDigest(value, true);
    assert.deepEqual([digest.title, taskGroup(value)], [title, "finished"], sessions.map(([kind]) => kind).join(", "));
  }
  {
    // A partial observation says nothing about any field it leaves out.
    const value = run("sync-plan", mismatch, covers, [...verify("verification-incomplete", "missing"), owing], partly);
    const row = summary("sync-plan", "inventory", SESSION, "completed", true);
    const facts = () => [scanUnread(value), value.snapshot.checkUnanswered, mismatchCleared(value), endedChecks(value).length];
    observeSession(value, { ...row, session_released: false });
    observeRelease(value, SESSION);
    assert.deepEqual(facts(), [true, true, true, 1], "omitted release fields");
    observeSession(value, row);
    assert.deepEqual(facts(), [true, true, true, 1], "omitted list fields");
    observeRelease(value, SESSION, false, undefined, null);
    assert.deepEqual(facts(), [false, true, false, 1], "null and false are answers");
    assert.equal(value.snapshot.mismatchCleared, null);
    observeSession(value, { ...row, check_unanswered: false });
    assert.deepEqual(facts(), [false, false, false, 0]);
  }
  {
    // Two checks together answer both files. Until release a clean check says
    // nothing about the earlier files, even if a list read arrives meanwhile.
    const value = run("inventory", refresh, wrong, other);
    const row = summary("inventory", "verify", SESSION, "completed", false, { check_unanswered: false });
    observeSession(value, row);
    observeDrain(value, SESSION, terminalSnapshot("task", SESSION, 3));
    observeSession(value, row);
    assert.deepEqual([value.snapshot.checkUnanswered, endedChecks(value).length, taskGroup(value)], [true, 1, "attention"]);
    const prior = value.snapshot;
    observeRelease(value, SESSION, false, false, null);
    assert.deepEqual([prior.endedChecks.length, endedChecks(value).length, taskGroup(value)], [1, 0, "finished"]);
    assert.ok(Object.isFrozen(value.snapshot) && Object.isFrozen(value.snapshot.endedChecks));
  }
  {
    // A lost release reply: the next released row answers both findings.
    const value = run("sync-plan", mismatch, wrong);
    const row = summary("sync-plan", "verify", SESSION, "completed", false, { mismatch_cleared: true, check_unanswered: false });
    observeSession(value, row);
    observeDrain(value, SESSION, terminalSnapshot("task", SESSION, 3));
    assert.deepEqual([mismatchCleared(value), taskGroup(value)], [false, "attention"]);
    observeSession(value, { ...row, session_released: true });
    assert.deepEqual([mismatchCleared(value), taskGroup(value)], [true, "finished"]);
    // A new mismatch takes it back before release, even without a Plan read.
    const next = { ...row, session_id: "7".repeat(32) };
    observeSession(value, next);
    observeDrain(value, next.session_id, { ...terminalSnapshot("task", next.session_id, 3), terminal_result: result(wrong[2]) });
    assert.equal(mismatchCleared(value), false);
    observeSession(value, next);
    assert.equal(mismatchCleared(value), false, "an unreleased row cannot take back a new mismatch");
    const execution = { session_id: EXECUTION, result: result(mismatch[2]), mismatch_cleared: true, execution_revision: 7 };
    assert.equal(observeExecution(value, PLAN, execution), true);
    assert.equal(mismatchCleared(value), false, "a Plan read cannot take it back either");
    observeRelease(value, next.session_id, false, false, false);
    assert.equal(endedChecks(value).length, 1, "the released session itself stays");
    const prior = run("sync-plan", mismatch, covers, [...verify("verification-incomplete", "missing"), owing]);
    const replacement = createTaskRecord({ ...next, task_id: "new", predecessor: { task_id: prior.id } }, prior.label);
    assert.deepEqual([mismatchCleared(replacement), replacement.snapshot.checkUnanswered, endedChecks(replacement).length], [false, false, 0]);
  }
  {
    const canceled = run("inventory", refresh, [...midway, owing]);
    assert.deepEqual([railDigest(canceled).state, taskGroup(canceled)], ["canceled", "finished"]);
    const after = run("inventory", refresh, [...midway, owing], refresh);
    assert.deepEqual(closeFinishedRule(after), { group: "finished", withheld: "unanswered" });
    const history = verify("degraded", "verified", { audit: "degraded" });
    assert.equal(taskGroup(run("inventory", refresh, history, midway, refresh)), "attention");
    assert.equal(taskGroup(run("inventory", refresh, history, verify("success", "not-run"), refresh)), "attention");
    assert.equal(taskGroup(run("inventory", refresh, history, clean)), "finished");
    const recorded = verify("degraded", "verified", { recording: "degraded" });
    assert.equal(taskGroup(run("inventory", refresh, [...recorded, owing], other)), "attention");
    assert.equal(taskGroup(run("inventory", refresh, [...recorded, owing], [...refresh, answered])), "finished");
    const baselined = verify("verification-incomplete", "baselined");
    const created = run("inventory", refresh, baselined);
    assert.deepEqual([endedChecks(created).length, railDigest(created).title, taskGroup(created)], [0, "Baseline created", "finished"]);
    assert.equal(taskGroup(run("inventory", refresh, wrong, baselined)), "attention");
    assert.equal(taskGroup(run("inventory", refresh, wrong, history)), "attention");
  }
  // An Acknowledge that answers the last file leaves the lost History.
  for (const check of [missingLost, verify("degraded", "verified", { audit: "degraded" })]) {
    const value = run("inventory", refresh, check, [...refresh, owing]);
    observeVisibility(value, false);
    assert.deepEqual([railDigest(value, true).title, taskGroup(value)], ["Verification completed", "attention"]);
  }
  const kept = (...sessions) => endedChecks(run("inventory", refresh, ...sessions)).map(({ state }) => state);
  assert.deepEqual(kept(wrong, stopped("verify", { integrity: "modified" })), ["canceled", "completed"], "an end read twice counts once");
  assert.deepEqual(kept(wrong, ["verify", "failed", { headline: "failed", filesystem: "failed", integrity: "not-run" }]), ["failed", "completed"]);
  assert.deepEqual(kept(wrong, ["baseline", "completed", { integrity: "not-run" }]), ["completed"], "one that took no file and has nothing to report");
  assert.deepEqual(kept(wrong, ["verify", "failed", { headline: "failed", filesystem: "failed", integrity: "verified" }]), ["failed", "completed"]);
  assert.deepEqual(kept(wrong, stopped("verify", { recording: "degraded" }), stopped("verify", { audit: "degraded" })), ["canceled", "canceled", "completed"]);
  {
    // A canceled check that found nothing is not kept, so the list does not grow with them.
    const value = run("inventory", refresh, wrong);
    for (let index = 0; index < 500; index += 1) {
      const id = index.toString(16).padStart(32, "a"), [, , fields] = index % 2 === 0 ? midway : stopped("verify");
      observeSession(value, summary("inventory", "verify", id, "active", false));
      observeDrain(value, id, { ...terminalSnapshot("task", id, 3), session_state: "canceled", lifecycle_state: "canceled", terminal_result: result(fields) });
    }
    assert.deepEqual([endedChecks(value).length, railDigest(value, true).title], [1, "Verification needs review"]);
  }
  // A Verify answers the execution before it, not one that follows.
  const again = run("sync-plan", mismatch, covers);
  observeSession(again, { ...summary("sync-plan", "sync-execution", SESSION, "active", false), execution_session_id: SESSION });
  observeDrain(again, SESSION, { ...terminalSnapshot("task", SESSION, 3), terminal_result: result({ headline: "mismatch", integrity: "mismatch" }) });
  observeSession(again, { ...summary("sync-plan", "inventory", "8".repeat(32), "active", false), execution_session_id: SESSION });
  observeDrain(again, "8".repeat(32), terminalSnapshot("task", "8".repeat(32), 3));
  assert.equal(railDigest(again, true).title, "Verification mismatch");
  assert.equal(mismatchCleared(again), false);
  // A session with a finding of its own, or one still running, words the card itself.
  const own = run("sync-plan", failed, ["inventory", "failed", { headline: "failed" }]);
  assert.equal(railDigest(own, true).title, "Inventory scan failed");
  const running = run("sync-plan", failed);
  observeSession(running, summary("sync-plan", "inventory", SESSION, "active", false));
  assert.deepEqual([railDigest(running, true).title, taskGroup(running)], ["Scanning", "active"]);
}

// 127 tasks, five kinds in turn, then the changes a filtered rail goes through.
const KINDS = {
  blank: () => task(), plan: () => ended("sync-plan", "completed"), running: () => live("sync-execution", "running"),
  held: () => live("sync-execution", "held"), done: () => execution("success"),
};
const make = (index, kind) => taskWith(KINDS[kind](), { taskId: `t${index}`, label: `Task ${index}` });
let tasks = Array.from({ length: 127 }, (_, index) => make(index, Object.keys(KINDS)[index % 5]));
let current = "t4";
const rail = createTaskRail(callbacks);
document.body.append(rail.element);
let page = "task", createAttempt = null;
const draw = () => rail.render(tasks, current, createAttempt, page, null, new Map());
const find = (test) => walk(rail.element).find(test);
const choose = (...keys) => { for (const key of keys) find((node) => node.dataset.filter === key).dispatch("click"); };
const rows = () => walk(rail.element).filter((node) => node.className === "nami-task-rail__row");
const shown = () => rows().filter((row) => !row.hidden).map((row) => row.children[0].dataset.taskLabel);
const rowOf = (label) => rows().find((row) => row.children[0].dataset.taskLabel === label);
const trigger = () => find((node) => node.dataset.action === "filter-menu");
const line = find((node) => node.className === "nami-task-rail__hidden");
const counts = () => ["all", ...GROUPS].map((key) => Number(find((node) => node.dataset.filter === key).children[2].textContent));
const isAll = () => find((node) => node.dataset.filter === "all").ariaChecked;

rail.render([], null, null);
assert.equal(trigger().parentElement.hidden, true, "an empty rail offers no filter");
draw();
assert.equal(trigger().parentElement.hidden, false);
// The trigger is its icon and the count alone; its name says the rest.
const count = () => [trigger().textContent, trigger().ariaLabel, trigger().title === trigger().ariaLabel];
const NO_FILTER = ["127", "Filter, 127 tasks", true];
assert.deepEqual([count(), shown().length, line.hidden, line.textContent], [NO_FILTER, 127, true, ""]);
assert.deepEqual(counts(), [127, 0, 26, 50, 25, 26]);
assert.equal(line.getAttribute("role"), null, "the hidden count is plain text");
assert.equal(find((node) => node.classList.contains("nami-task-rail__notice")).textContent, "",
  "the first notice stays the bulk result");

// The bulk entries act on every task, whatever the filter hides.
const bulk = () => ["pause-all", "resume-all", "stop-all"].map((id) => find((node) => node.dataset.action === id).ariaLabel);
assert.deepEqual(bulk(), ["Pause all", "Resume all", "Stop all"]);
choose("finished");
assert.deepEqual([count(), shown().length, line.textContent],
  [["25/127", "Filter, 25 of 127 tasks shown", true], 25, "102 tasks hidden by the filter."]);
assert.deepEqual([rows().length, counts()], [127, [127, 0, 26, 50, 25, 26]], "counts and rows cover hidden tasks");
draw();
assert.deepEqual(bulk(), ["Pause all", "Resume all", "Stop all"], "the bulk entries still see the hidden tasks");
choose("ready");
assert.equal(shown().length, 51, "groups add up");
choose("all");
assert.deepEqual([shown().length, count(), line.hidden], [127, NO_FILTER, true]);

// The current task shows on every page; an empty group shows only it.
choose("attention");
for (page of ["draft", "settings", "history", "locations", "database", "task"]) {
  draw();
  assert.deepEqual(shown(), ["Task 4"], page);
}
assert.deepEqual([trigger().ariaLabel, line.textContent], ["Filter, 1 of 127 tasks shown", "126 tasks hidden by the filter."]);
current = null;
draw();
assert.deepEqual([shown(), trigger().ariaLabel], [[], "Filter, 0 of 127 tasks shown"]);
current = "t4";

// A card that leaves the group hides at once, unless it holds the focus.
choose("all", "active");
draw();
tasks = tasks.map((value) => ["t2", "t7"].includes(value.id) ? make(value.id.slice(1), "done") : value);
const focused = rowOf("Task 2");
focused.children[0].focus();
draw();
assert.deepEqual([focused.hidden, rowOf("Task 7").hidden], [false, true]);
let pressed = false;
FakeElement.prototype.matches = function matches(selector) { assert.equal(selector, ":active"); return pressed && this === rail.element; };
const list = focused.parentElement;
list.dispatch("focusout", { relatedTarget: focused.children[2] });
assert.equal(focused.hidden, false, "its own Close keeps it");
pressed = true;
document.activeElement = null;
list.dispatch("focusout", { relatedTarget: null });
assert.equal(focused.hidden, false, "a press elsewhere in the rail moves no card before its click");
pressed = false;
document.activeElement = focused.children[0];
list.dispatch("focusout", { relatedTarget: null });
assert.equal(focused.hidden, false, "the window losing the focus leaves it on the card");
document.activeElement = null;
list.dispatch("focusout", { relatedTarget: null });
assert.equal(focused.hidden, true, "it hides as the focus leaves");

// A hidden task that closes only changes the counts.
const before = counts();
tasks = tasks.filter((value) => value.id !== "t0");
draw();
assert.deepEqual([rows().length, isAll(), counts()], [126, "false", before.map((count, index) => [0, 5].includes(index) ? count - 1 : count)]);

// A refused creation adds no task and keeps the filter.
createAttempt = { running: true, recovery: null };
draw();
createAttempt = null;
draw();
assert.equal(isAll(), "false");

// Every task the rail has not seen clears the filter, whatever created it.
let next = 200;
for (const [name, arrive] of [
  ["New task", () => [make(next, "blank"), ...tasks]],
  ["Plan again", () => [make(next, "running"), ...tasks]],
  ["batch children", () => [make(next, "plan"), make(next + 50, "plan"), ...tasks.slice(1)]],
  // A replacement stands where the task it replaced did, which is gone.
  ["replacement", () => tasks.map((value, index) => index === 40 ? make(next, "running") : value)],
  // Or beside it, while the host keeps that one.
  ["replacement of a kept task", () => [...tasks.slice(0, 40), make(next, "running"), ...tasks.slice(40)]],
]) {
  next += 1;
  choose("all", "attention");
  draw();
  assert.equal(shown().length, 1, name);
  tasks = arrive();
  draw();
  assert.deepEqual([isAll(), shown().length, rows().length], ["true", tasks.length, tasks.length], name);
  assert.ok(shown().includes(`Task ${next}`), name);
}

// 128 tasks, the bound.
while (tasks.length > 127) tasks = tasks.slice(0, -1);
tasks = [make(999, "running"), ...tasks];
draw();
choose("finished");
assert.equal(rows().length, 128);
assert.equal(shown().length + Number(/^\d+/.exec(line.textContent)[0]), 128, "every task is shown or counted");

// One hidden task, and an emptied rail forgets the filter.
tasks = [make(1, "done"), make(3, "held")];
current = null;
draw();
assert.equal(line.textContent, "1 task hidden by the filter.");
tasks = [];
draw();
assert.deepEqual([trigger().parentElement.hidden, line.hidden], [true, true]);
tasks = [make(3, "held")];
draw();
assert.deepEqual([isAll(), shown(), count()], ["true", ["Task 3"], ["1", "Filter, 1 task", true]]);
process.stdout.write("ok\n");
