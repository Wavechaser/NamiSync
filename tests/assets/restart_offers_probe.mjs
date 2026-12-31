// Retry and Edit setup on both review pages (M2-B9b): Retry is offered when the
// task's last attempt was canceled, failed, refused, partial or never ran, and
// every text that names one of the two, or Plan again, names one shown beside it.
// An execution that waits or is paused names the Cancel that comes first.
// The Integrity page's own ways on (Reload view, Refresh inventory, the checks)
// are named only while they can be used.
//
// The new task then links to the run it followed, on both pages.
//
// Run through tests/interfaces/web/test_review_parity.py, which supplies the
// paired Plan and Inventory fixture.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { importAsset, installFakeDom } from "./fake_dom.mjs";
import { liveSnapshot, taskFixture, taskWith, terminalSnapshot } from "./task_fixture.mjs";

const [assetRoot, fixturePath] = process.argv.slice(2);
installFakeDom();
const modules = new Map();
const { createPlanReviewPanel } = await importAsset(assetRoot, "plan_review.js", modules);
const { createInventoryReviewPanel } = await importAsset(assetRoot, "inventory_review.js", modules);
const { createTaskRail } = await importAsset(assetRoot, "rail.js", modules);
const { cause, wording } = await importAsset(assetRoot, "causes.js", modules);
const { bindReview, planCommand } = await importAsset(assetRoot, "task_record.js", modules);
const { keptNotice, restartOffers, taskStatusDigest, unclosedNotice } = await importAsset(assetRoot, "task_status.js", modules);
const fixture = JSON.parse(await readFile(fixturePath, "utf8"));
const walk = (root) => [root, ...root.children.flatMap(walk)];
const SESSION = "5".repeat(32);
const PLAN = "2".repeat(32);
const calls = [];
const callbacks = new Proxy({}, { get: (_target, name) => (...args) => { calls.push([name, ...args]); } });
const pages = {
  plan: createPlanReviewPanel(callbacks, { expanded: false }),
  integrity: createInventoryReviewPanel(callbacks, { expanded: false }),
};
const rail = createTaskRail(callbacks);
const shownText = (node) => node.hidden ? "" : [node._text, ...node.children.map(shownText)].join(" ");
const action = (page, name) => walk(pages[page].element).find((node) => node.dataset.action === name);
const offered = (page, name) => action(page, name)?.hidden === false;
const status = (page) => walk(pages[page].element).find((node) => node.classList.contains("nami-plan-review__status")).textContent;

const result = (more) => ({ ...terminalSnapshot("task-restart", SESSION, 3).terminal_result, ...more });
const ended = (state, value) => ({ ...terminalSnapshot("task-restart", SESSION, 3), session_state: state, lifecycle_state: state,
  terminal_result: value });
const form = (canEdit = true, canPlanAgain = true) => ({ source: { text: "C:\\root" }, target: { text: "D:\\target" }, options: null,
  attempt: null, canPlanAgain, setup: { can_edit: canEdit } });
const view = { canRetry: true, canEditSetup: true, canPlanAgain: true };
const sync = (state, patch = {}) => taskFixture({ taskId: "task-restart", label: "Restart", taskKind: "sync-plan", sessionKind: "sync-plan",
  sessionId: SESSION, sessionState: state, sessionReleased: state !== "active", review: null, inventoryReview: null, error: null,
  inventoryError: null, startMessage: null, close: null, executionExists: false, executionAttempt: null, workPane: "plan",
  planRequestId: PLAN, form: form(), snapshot: null, ...patch });
const executionReview = (value) => ({ summary: structuredClone(fixture.plan.default.summary), pending: null, message: null, recovery: null,
  reload: null, planDetail: null, executionDetail: null, follow: null,
  window: { ...structuredClone(fixture.plan.default.window),
    rows: fixture.plan.default.window.rows.map((row) => ({ ...structuredClone(row), execution: null })),
    execution: { execution_revision: 1, session_id: SESSION, result: value, failed_operation_count: 0, disk_capacity_failure_count: 0,
      has_successful_copied_files: true, gap: null, trash_location: null } } });
const executed = (state, value, patch = {}) => sync(state, { sessionKind: "sync-execution", executionExists: true, executionSessionId: SESSION,
  review: executionReview(value), snapshot: value === null ? null : ended(state, value), ...patch });
const inventory = (kind, state, value = null, patch = {}) => taskFixture({ taskId: "task-restart", label: "Restart", taskKind: "inventory",
  sessionKind: kind, sessionId: SESSION, sessionState: state, sessionReleased: state !== "active", requestId: "7".repeat(32),
  review: null, inventoryReview: null, inventoryLoading: false, inventoryError: null, startMessage: null, inventoryViewUnconfirmed: false,
  inventoryAction: null, error: null, close: null, workPane: "verify", form: form(true, false),
  snapshot: value === null ? null : ended(state, value), ...patch });
const keptRun = (value) => ({ ...structuredClone(fixture.inventory.views.default), pending: null, message: null, detail: null,
  queuedSearchQuery: null, scrollTop: 0, window: { ...structuredClone(fixture.inventory.views.default.window),
    integrity: { session_id: SESSION, complete: true, result: value } } });

// A run that recorded no scan: the page shows the earlier one, which the host republishes for a check only.
const CURRENT = fixture.inventory.views.default.summary.request_id;
const earlierScan = (more = {}, value = null) => {
  const review = keptRun(value);
  if (value === null) review.window.integrity = null;
  review.summary = { ...review.summary, scan_request_id: "1".repeat(32), scan_complete: true, selected_file_count: 2,
    hidden_selected_file_count: 0, ...more };
  return review;
};
// A Sync task's Integrity page after its execution and that run's automatic Verify.
const linked = (state, phase, more, patch = {}, copies = true) => {
  const value = result({ ...more, phases: ["execute", "verify"].map((name) => ({ phase: name, error: null, items_done: 2,
    items_total: 2, status: name === "execute" ? "completed" : phase })) });
  const task = executed(state, value, { workPane: "verify", requestId: CURRENT,
    inventoryReview: earlierScan({ scan_request_id: null, selected_file_count: 0 }), ...patch });
  if (copies !== null) task.snapshot.originalExecutionFact = { planRequestId: PLAN,
    execution: { ...task.review.review.window.execution, has_successful_copied_files: copies } };
  return task;
};
const canceledVerify = { headline: "canceled", canceled: true, integrity: "incomplete" };
const VERIFY_COPIED = "Current ledger; use Refresh to scan this location. Select Verify copied to check the copied files.";
const LEDGER_ONLY = "Current ledger; use Refresh to scan this location.";
const PLAN_AGAIN = "Select Retry to plan these folders again, or Edit setup to change them first.";
const DETAILS = "Review item results in Details.";
const NEVER_RAN = { headline: "canceled", filesystem: "canceled", canceled: true, disposition: "unrun" };
const FAILED_EARLY = { headline: "failed", filesystem: "failed", disposition: "unrun", error: "OSError: The device is not ready." };

const cases = [
  // A Sync task before it executes.
  ["plan canceled", sync("canceled"), true, "plan", "Select Retry to plan these folders again, or Edit setup to change them first."],
  ["plan failed", sync("failed", { snapshot: ended("failed", result({ headline: "failed", error: "The scan failed." })) }), true, "plan",
    "Select Retry to plan these folders again, or Edit setup to change them first."],
  ["plan refused", sync("refused"), true, "plan", "Select Retry to plan these folders again, or Edit setup to change them first."],
  ["plan ready", sync("completed"), false, "plan", null],
  ["planning", sync("active", { snapshot: liveSnapshot(SESSION, "running") }), null, "plan", null],
  // Its execution, whatever its session's state says of an unknown result.
  ...[["success", "completed", false], ["all-noop", "completed", false], ["degraded", "completed", false],
    ["mismatch", "completed", false], ["verification-incomplete", "completed", false],
    ["partial", "failed", true], ["failed", "failed", true], ["canceled", "canceled", true]]
    .map(([headline, state, retry]) => [`execution ${headline}`, executed(state, result({ headline, canceled: headline === "canceled" })), retry, "plan", null]),
  // The host heads a canceled run with the mismatch it had found.
  ["execution canceled after a mismatch", executed("canceled", result({ headline: "mismatch", canceled: true })), true, "plan", null],
  ["execution unrun", executed("refused", result({ headline: "refused", disposition: "unrun" })), true, "plan", PLAN_AGAIN],
  // Canceled while it waited or was held: it has no item results to review.
  ["execution canceled before it started", executed("canceled", result(NEVER_RAN)), true, "plan", PLAN_AGAIN],
  ["execution canceled before it started, not released", executed("canceled", result(NEVER_RAN), { sessionReleased: false }), false, "plan", ""],
  ["execution canceled after it started", executed("canceled", result({ ...NEVER_RAN, disposition: "ran" })), true, "plan",
    DETAILS],
  // It failed before it started: only Details says why.
  ["execution failed before it started", executed("failed", result(FAILED_EARLY)), true, "plan", `${DETAILS} ${PLAN_AGAIN}`],
  ["execution failed before it started, not released", executed("failed", result(FAILED_EARLY), { sessionReleased: false }), false, "plan", DETAILS],
  ["execution unrun, whatever its headline", executed("completed", result({ headline: "degraded", disposition: "unrun" })), true, "plan", PLAN_AGAIN],
  ...[["completed", false], ["failed", true], ["canceled", true], ["refused", true]]
    .map(([state, retry]) => [`execution ${state}, result unread`, executed(state, null), retry, "plan", state === "refused" ? PLAN_AGAIN : null]),
  // A later Verify is not the task's attempt to sync.
  ["execution success, Verify failed", executed("completed", result({ headline: "success" }), { sessionKind: "verify", sessionId: "6".repeat(32),
    sessionState: "failed", snapshot: null }), false, "plan", null],
  ["execution failed, Verify completed", executed("failed", result({ headline: "failed" }), { sessionKind: "verify", sessionId: "6".repeat(32),
    sessionState: "completed", snapshot: null }), true, "plan", null],
  // Not before the host has released the session: it would refuse. No text names Retry then.
  ["plan canceled, not released", sync("canceled", { sessionReleased: false }), false, "plan", ""],
  ["execution failed, not released", executed("failed", result({ headline: "failed" }), { sessionReleased: false }), false, "plan", null],
  ["scan canceled, not released", inventory("inventory", "canceled", null, { sessionReleased: false }), false, "integrity", "No scan was recorded."],
  // An Inventory task while it has no scan. Its later scans and checks run again in the task.
  ...["canceled", "failed", "refused"].map((state) => [`scan ${state}`, inventory("inventory", state), true, "integrity",
    "No scan was recorded. Select Retry to scan this folder again, or Edit setup to change it first."]),
  ...["canceled", "failed", "refused"].flatMap((state) => [
    [`Refresh ${state}, an earlier scan shown`, inventory("inventory", state, null, { inventoryReview: keptRun(null) }), false, "integrity", null],
    [`scan ${state}, not yet known whether one is recorded`, inventory("inventory", state, null, { inventoryLoading: true }), false, "integrity", null],
    [`scan ${state}, the record unread`, inventory("inventory", state, null, { inventoryError: cause("inventory_unavailable", { sessionId: SESSION }) }), false, "integrity", null],
  ]),
  ["scan completed", inventory("inventory", "completed", null, { inventoryReview: keptRun(null) }), false, "integrity", null],
  ["scanning", inventory("inventory", "active", null, { snapshot: liveSnapshot(SESSION, "running") }), null, "integrity", null],
  ...["verify", "baseline"].flatMap((kind) => [
    ...[["success", "completed", false], ["mismatch", "completed", false], ["verification-incomplete", "completed", false],
      ["degraded", "completed", false], ["failed", "failed", false], ["partial", "completed", false], ["canceled", "canceled", false]]
      .map(([headline, state, retry]) => [`${kind} ${headline}`, inventory(kind, state, result({ headline, canceled: headline === "canceled" }),
        { inventoryReview: keptRun(null) }), retry, "integrity", null]),
    // The released run's result is the review's.
    [`${kind} failed, kept`, inventory(kind, "completed", null, { inventoryReview: keptRun(result({ headline: "failed" })) }), false, "integrity", null],
    [`${kind} canceled, result unread`, inventory(kind, "canceled"), false, "integrity", null],
    [`${kind} completed, result unread`, inventory(kind, "completed"), false, "integrity", null],
  ]),
  ...["canceled", "failed"].map((state) => [`Refresh ${state}, the earlier scan read-only`,
    inventory("inventory", state, null, { inventoryReview: earlierScan() }), false, "integrity",
    "Showing the previous published scan. Select Refresh inventory again to select files or use Baseline or Verify."]),
  ["Refresh refused, the earlier scan read-only", inventory("inventory", "refused", null,
    { inventoryReview: earlierScan(), inventoryError: cause("inventory_refused_scan") }), false, "integrity", null],
  // A check that recorded no scan can run again at once from the earlier one.
  ...["verify", "baseline", "rebaseline"].flatMap((kind) => [
    ["canceled", { headline: "canceled", canceled: true, disposition: "unrun" }, ""],
    ["canceled", { headline: "canceled", canceled: true }, ""],
    ["failed", { headline: "failed", error: "The scan failed." }, " The scan failed."],
    ["refused", { headline: "refused", disposition: "unrun", error: "The folder is gone." }, " The folder is gone."],
  ].map(([state, more, says]) => [`${kind} ${state} without a scan`,
    inventory(kind, state, result(more), { requestId: CURRENT, inventoryReview: earlierScan({}, result(more)) }), false, "integrity",
    `Showing the previous published scan.${says}`, ["inventory-verify", "inventory-baseline", "inventory-refresh"]])),
  // An automatic Verify that did not finish names its rerun; one that finished, whatever it found, does not.
  ["automatic Verify canceled", linked("canceled", "canceled", canceledVerify), true, "integrity", VERIFY_COPIED],
  ["automatic Verify incomplete", linked("completed", "incomplete", { headline: "verification-incomplete", integrity: "incomplete" }),
    false, "integrity", VERIFY_COPIED],
  ["automatic Verify mismatch", linked("completed", "completed", { headline: "mismatch", integrity: "mismatch" }), false, "integrity", LEDGER_ONLY],
  ["automatic Verify completed", linked("completed", "completed", { headline: "success", integrity: "verified" }), false, "integrity", LEDGER_ONLY],
  ["automatic Verify canceled, its rows not current", linked("canceled", "canceled", canceledVerify, { requestId: "7".repeat(32) }),
    true, "integrity", LEDGER_ONLY],
  ["automatic Verify canceled, not released", linked("canceled", "canceled", canceledVerify, { sessionReleased: false }), false, "integrity", null],
  ["automatic Verify canceled, its copies not read yet", linked("canceled", "canceled", canceledVerify, {}, null), true, "integrity", LEDGER_ONLY],
  ["automatic Verify canceled, nothing copied", linked("canceled", "canceled", canceledVerify, {}, false), true, "integrity", null],
];

const NAMES = [["retry", /\bRetry\b(?! updates)/], ["edit-setup", /Edit setup/], ["plan-again", /Plan [Aa]gain/]];
const PAGE_NAMES = [["inventory-reload", /Reload view/], ["inventory-refresh", /Refresh inventory|use Refresh/],
  ["verify-copied-files", /Verify copied/], ["inventory-verify", /Select Verify(?! copied)/], ["inventory-baseline", /Select Baseline/]];
const usable = (name, page = "integrity") => {
  for (let node = action(page, name); node; node = node.parentElement) if (node.hidden) return false;
  return action(page, name)?.disabled === false;
};
// No text names a control that is not on the page with it.
function namesOnlyOffered(page, label) {
  const text = shownText(walk(pages[page].element).find((node) => node.classList.contains("nami-plan-review__status-meta")));
  for (const [name, words] of NAMES) {
    if (words.test(text)) assert.ok(offered(page, name), `${label}: "${text}" names ${name}`);
  }
  if (/Cancel execution/.test(text)) assert.ok(usable("cancel", page) && action(page, "cancel").ariaLabel === "Cancel execution",
    `${label}: "${text}" names Cancel execution`);
  if (page === "integrity") for (const [name, words] of PAGE_NAMES) {
    if (words.test(text)) assert.ok(usable(name), `${label}: "${text}" names ${name}`);
  }
}
for (const [label, task, retry, page, advice, ready = []] of cases) {
  const eligible = retry !== null;
  // Only the Plan page starts a Sync task again.
  const own = page === "plan" || task.snapshot.taskKind === "inventory";
  assert.deepEqual({ ...restartOffers(task) }, { editSetup: eligible, retry: retry === true,
    planAgain: task.snapshot.taskKind !== "inventory" }, label);
  pages[page].render(task, view);
  assert.deepEqual([offered(page, "retry"), offered(page, "edit-setup")], [own && retry === true, own && eligible], label);
  if (advice !== null) assert.equal(status(page), advice, label);
  for (const name of ready) assert.ok(usable(name), `${label}: ${name}`);
  if (ready.length > 0) assert.equal(usable("inventory-reload"), false, label);
  namesOnlyOffered(page, label);
  // The rail names what the page it opens offers.
  rail.render([task], task.id, null, "task", null, new Map([[task.id, view]]));
  const card = walk(rail.element).find((node) => node.classList.contains("nami-task-card__status"));
  if (/Retry is available/.test(card.textContent)) assert.equal(retry, true, label);
  if (/Plan again/.test(card.textContent)) assert.equal(retry, false, label);
  // Withheld, neither is shown, nor named: the host offers no Edit setup, or a listed task replaced this one.
  for (const [why, value, given] of [
    ["not offered by the host", taskWith(task, { form: form(false, task.snapshot.taskKind !== "inventory") }), { canPlanAgain: true }],
    ["replaced", task, { replaced: true, canPlanAgain: true }],
  ]) {
    pages[page].render(value, given);
    assert.deepEqual([offered(page, "retry"), offered(page, "edit-setup")], [false, false], `${label}, ${why}`);
    assert.doesNotMatch(status(page), /Retry|Edit setup/, `${label}, ${why}`);
    if (advice?.endsWith(PLAN_AGAIN)) assert.equal(status(page), advice.slice(0, -PLAN_AGAIN.length).trim(), `${label}, ${why}`);
    namesOnlyOffered(page, `${label}, ${why}`);
    assert.doesNotMatch(taskStatusDigest(value, false, given).detail ?? "", /Retry is available/, `${label}, ${why}`);
  }
  if (retry !== true || !own) continue;
  // Offered but not usable now, then usable: one click sends this task and the control it came from.
  pages[page].render(task, { ...view, canRetry: false });
  assert.deepEqual([action(page, "retry").disabled, action(page, "retry").hidden], [true, false], label);
  calls.length = 0;
  action(page, "retry").dispatch("click");
  assert.equal(calls.length, 0, label);
  pages[page].render(task, view);
  action(page, "retry").dispatch("click");
  assert.ok(calls.length === 1 && calls[0][0] === "onRetry" && calls[0][1] === task && calls[0][2] === action(page, "retry"), label);
}

// An execution that waits or is paused says how its setup is changed, while its
// Cancel is usable: also while its review loads, and never beside a blocked one.
{
  const CHANGE = "To change its setup, select Cancel execution first.";
  const lost = { state: "unavailable", canCheck: true, checking: false, message: cause("outcome_unavailable") };
  const run = (state, fields, patch = {}) => {
    const task = executed("active", null, { snapshot: liveSnapshot(SESSION, state, fields), form: form(false), ...patch });
    // The app's own review, whose pending action the task's attempts hold.
    if (task.review.review !== null) {
      const { pending: _pending, recovery: _recovery, ...review } = task.review.review;
      task.review.review = bindReview(task, review);
    }
    return task;
  };
  for (const [label, state, fields, says] of [
    ["queued", "pending", {}, "Execution is waiting to start. It starts automatically."],
    ["held", "held", {}, "Execution was paused before it started. Resume when ready."],
    ["paused", "paused", {}, "Execution is paused. Resume when ready."],
    ["queued to resume", "pending", { session_progress: "continuation" }, "Execution is waiting to start. It starts automatically."],
  ]) {
    for (const loaded of [true, false]) {
      const why = `${label}${loaded ? "" : ", its review loading"}`;
      const review = loaded ? {} : { review: null };
      const shown = (value, given = view) => {
        pages.plan.render(value, given);
        namesOnlyOffered("plan", why);
        assert.deepEqual([offered("plan", "retry"), offered("plan", "edit-setup")], [false, false], why);
        return status("plan");
      };
      assert.equal(shown(run(state, fields, review)), `${says} ${CHANGE}`, why);
      const control = (more) => ({ sessionId: SESSION, actionName: "cancel", pending: true, accepted: false, superseded: false,
        independent: false, refusal: null, recovery: null, ...more });
      for (const [blocked, value] of [
        ["Cancel sent", run(state, fields, { ...review, executionControlAttempt: control() })],
        ["Resume's reply lost", run(state, fields, { ...review, executionControlAttempt: control({ actionName: "resume", recovery: lost }) })],
        ["closing", run(state, fields, { ...review, close: { state: "waiting", recovery: null } })],
        ["it can no longer stop", run(state, { ...fields, can_stop: false }, review)],
        ["updates lost", run(state, fields, { ...review, drainUnavailable: true, recoveryRetry: () => {} })],
      ]) {
        const text = shown(value);
        assert.equal(usable("cancel", "plan"), false, `${why}, ${blocked}`);
        assert.doesNotMatch(text, /Cancel execution/, `${why}, ${blocked}`);
      }
      // Accepted, it needs no telling until the session moves on without ending.
      // While the review loads, the request's own message stands alone.
      assert.equal(shown(run(state, fields, { ...review, executionControlAttempt: control({ pending: false, accepted: true }) })),
        loaded ? `Cancel requested… ${says}` : "Cancel requested…", `${why}, Cancel accepted`);
      assert.ok(usable("cancel", "plan"), `${why}, Cancel accepted`);
      for (const more of loaded ? [{ superseded: true }, { actionName: "resume" }] : [{ superseded: true }]) {
        assert.ok(shown(run(state, fields, { ...review, executionControlAttempt: control({ pending: false, accepted: true, ...more }) }))
          .endsWith(CHANGE), `${why}, ${JSON.stringify(more)}`);
      }
      // The Integrity view of the same run cancels its verification.
      const linkedView = run(state, fields, { ...review, workPane: "verify" });
      assert.doesNotMatch(shown(linkedView), /Cancel execution|change its setup/, `${why}, Integrity`);
      assert.notEqual(action("plan", "cancel").ariaLabel, "Cancel execution", `${why}, Integrity`);
    }
  }
  for (const state of ["running", "pausing", "canceling"]) {
    pages.plan.render(run(state, {}), view);
    assert.doesNotMatch(status("plan"), /Cancel execution/, state);
  }
}

// Advice inside an execution's own message names the same control.
{
  const refused = cause("execution_refused", { origin: "commitment", codes: [] });
  const task = executed("refused", result({ headline: "refused", disposition: "unrun" }));
  task.review.review.message = refused;
  pages.plan.render(task, view);
  assert.match(status("plan"), /Execution commitment is invalid\. Select Retry\./);
  pages.plan.render(task, { replaced: true, canPlanAgain: true });
  assert.match(status("plan"), /Restart task with Plan Again\./);
  const full = executed("failed", result({ headline: "failed" }));
  Object.assign(full.review.review.window.execution, { failed_operation_count: 1, disk_capacity_failure_count: 1 });
  pages.plan.render(full, view);
  assert.match(status("plan"), /Free target space, then select Retry\./);
  pages.plan.render(full, { replaced: true, canPlanAgain: true });
  assert.match(status("plan"), /Free target space, then restart task with Plan Again\./);
}

// A replaced ledger, read on the page that offers Edit setup, on a Sync task's Integrity page, and where none is.
{
  const replacedLedger = cause("ledger_restored");
  const scan = inventory("inventory", "completed", null, { inventoryError: replacedLedger });
  pages.integrity.render(scan, view);
  assert.match(status("integrity"), /Select Edit setup and choose the folder again\./);
  assert.ok(offered("integrity", "edit-setup"));
  pages.integrity.render(scan, { replaced: true });
  assert.match(status("integrity"), /^The ledger was replaced after this folder was chosen\.$/);
  const verified = executed("completed", result({ headline: "success" }), { inventoryError: replacedLedger, workPane: "verify" });
  pages.integrity.render(verified, view);
  assert.match(status("integrity"), /Select Sync, then Edit setup, and choose the folder again\./);
  assert.equal(offered("integrity", "edit-setup"), false);
}

// The review waits for the attempt, also once its outcome cannot be read.
for (const running of [true, false]) {
  const task = sync("completed");
  const review = bindReview(task, { message: null });
  assert.equal(review.pending, null);
  assert.equal(planCommand(task), null);
  task.attempts.start.form = { ...form(), attempt: { kind: "replace", sessionId: SESSION, running, dispatched: true, recovery: null, opened: null } };
  assert.equal(review.pending, "replace");
  assert.equal(planCommand(task), task.attempts.start.form.attempt);
}

// The attempt: what it says, Retry held in place, and Check outcome for its own start.
for (const [page, task, creating] of [
  ["plan", sync("canceled"), "Creating plan…"],
  ["plan", executed("failed", result({ headline: "failed" })), "Creating plan…"],
  ["integrity", inventory("inventory", "canceled"), "Starting inventory scan…"],
]) {
  const attempting = (more) => {
    const attempt = { kind: "replace", sessionId: SESSION, running: true, dispatched: true, recovery: null, opened: null, ...more };
    const value = taskWith(task, { form: { ...form(true, page === "plan"), attempt } });
    if (value.review.review) value.review.review = { ...value.review.review, pending: "replace" };
    pages[page].render(value, {});
    return value;
  };
  attempting({});
  assert.ok(status(page).includes(creating), status(page));
  assert.deepEqual([action(page, "retry").disabled, action(page, "retry").ariaDisabled, action(page, "edit-setup").disabled], [false, "true", true],
    "Retry keeps the focus while it waits");
  assert.doesNotMatch(status(page), /Select Retry|Edit setup/);
  calls.length = 0;
  action(page, "retry").dispatch("click");
  assert.equal(calls.length, 0);
  attempting({ confirming: true });
  assert.match(status(page), /Confirm replacing this task in the dialog\./);
  const lost = attempting({ recovery: { state: "unavailable", canCheck: true, checking: false, message: cause("outcome_unavailable") } });
  const check = walk(pages[page].element).find((node) => node.dataset.control === "check");
  assert.deepEqual([check.hidden, check.disabled], [false, false]);
  assert.ok(status(page).includes(wording(cause("outcome_unavailable"))));
  calls.length = 0;
  check.dispatch("click");
  assert.ok(calls.length === 1 && calls[0][0] === "onCheckRetry" && calls[0][1] === lost, JSON.stringify(calls.map(([name]) => name)));
  attempting({ recovery: { state: "unavailable", canCheck: true, checking: true, message: cause("outcome_unavailable") } });
  assert.equal(check.disabled, true);
  attempting({ running: false, recovery: { state: "fixed-unknown", canCheck: false, checking: false, message: cause("outcome_unconfirmed") } });
  assert.ok(status(page).includes(wording(cause("outcome_unconfirmed"))));
  assert.doesNotMatch(status(page), /cancel/i, "no Cancel was sent");
  // Refused: the task says why, with the controls it names back.
  for (const code of ["replace_folders", "replace_ledger_restored", "replace_draft_refused", "replace_refused"]) {
    pages[page].render(taskWith(task, { startMessage: cause(code) }), view);
    assert.ok(status(page).includes(wording(cause(code))), code);
    assert.deepEqual([action(page, "retry").disabled, action(page, "retry").ariaDisabled, action(page, "edit-setup").disabled], [false, null, false]);
    namesOnlyOffered(page, code);
  }
}
// A Sync task's Integrity page has neither control, so it does not repeat the refusal.
pages.integrity.render(executed("failed", result({ headline: "failed" }), { startMessage: cause("replace_folders"), workPane: "verify" }), view);
assert.doesNotMatch(status("integrity"), /Edit setup/);

// Why the host kept the task this one replaced, while a list still names it.
for (const [kept, says] of [["audit-degraded", cause("replace_kept_audit")], ["close-failed", cause("replace_kept_close")], [null, null]]) {
  const old = sync("failed", { taskId: "task-old" });
  for (const [page, value] of [["plan", sync("active")], ["plan", executed("active", null)], ["integrity", inventory("inventory", "active")]]) {
    const child = taskWith(value, { predecessor: { task_id: "task-old", run_token: null, kept } });
    const note = keptNotice(child, new Map([[old.id, old], [child.id, child]]));
    assert.equal(wording(note), wording(says));
    pages[page].render(child, { keptNotice: note });
    if (says !== null) assert.ok(status(page).includes(wording(says)), status(page));
    assert.equal(keptNotice(child, new Map([[child.id, child]])), null, "the note ends with the old task");
  }
}

// The task the host could not close says so, on either page and on its card. It
// names the card's Close and nothing else, and no Reload view shows.
for (const [page, value] of [
  ["plan", executed("completed", result({ headline: "success" }))],
  ["plan", executed("completed", result({ headline: "success", recording: "degraded" }))],
  ["plan", executed("completed", null, { sessionKind: "verify" })],
  ["plan", sync("completed", { error: cause("plan_unavailable") })],
  ["plan", sync("canceled")],
  ["integrity", inventory("inventory", "completed", null, { requestId: CURRENT, inventoryReview: earlierScan() })],
  ["integrity", inventory("inventory", "completed", null,
    { inventoryError: cause("inventory_unavailable", { sessionId: SESSION }), inventoryReloadAvailable: true })],
  ["integrity", inventory("inventory", "canceled")],
  ["integrity", linked("canceled", "canceled", canceledVerify)],
]) {
  const review = page === "plan" ? value.review.review : value.review.inventoryReview;
  if (review !== null) review.reload = { source: "view", message: cause("view_unavailable", { reload: "Reload view" }) };
  const reload = walk(pages[page].element).find((node) => node.dataset.control === "reload");
  const reads = review !== null || value.causes.error !== null || value.causes.inventoryError !== null;
  pages[page].render(value, { replaced: true });
  assert.equal(reload.hidden, !reads, "a task the host kept reads again as before");
  if (page === "integrity" && value.snapshot.taskKind === "inventory" && review !== null) {
    const busy = taskWith(value, { close: { state: "failed", retired: false }, error: cause("close_refused") });
    busy.review.inventoryReview = bindReview(busy, { ...review });
    pages[page].render(busy, view);
    for (const name of ["inventory-refresh", "inventory-verify", "inventory-baseline", "inventory-select-location"]) {
      assert.ok(usable(name), `busy before Close leaves ${name} usable`);
    }
  }
  const retired = taskWith(value, { close: { state: "failed", retired: true }, error: cause("close_refused") });
  if (review !== null) {
    const key = page === "plan" ? "review" : "inventoryReview";
    retired.review[key] = bindReview(retired, { ...review });
  }
  pages[page].render(retired, { unclosedNotice: unclosedNotice(retired, null, null) });
  assert.equal(reload.hidden, true);
  assert.match(status(page), /^Close was refused\. Retry close\./);
  if (review !== null) {
    const detail = walk(pages[page].element).find((node) => node.classList.contains("nami-plan-review__detail-status"));
    assert.doesNotMatch(detail.textContent, /Highlight an item/);
  }
  for (const name of ["retry", "edit-setup", "plan-again", "execute", "inventory-select-location", ...PAGE_NAMES.map(([name]) => name)]) {
    assert.equal(usable(name, page), false, `retired ${page} withholds ${name}`);
  }
  for (const act of ["Close", "Retry close"]) {
    const says = `This task was replaced but could not be closed. Select ${act} to try again.`;
    const given = { replaced: true, closeBlockReason: null, unclosedNotice: cause("replace_unclosed", { action: act }) };
    const old = act === "Close" ? value : taskWith(value,
      { close: { state: "failed", recovery: null }, error: cause("close_refused") });
    pages[page].render(old, given);
    assert.equal(reload.hidden, true);
    const degraded = value.review.review?.window.execution.result?.recording === "degraded";
    assert.equal(status(page), degraded && page === "plan"
      ? `${says} Item recording degraded: some item results may not be saved. This does not affect your files.` : says);
    rail.render([old], old.id, null, "task", null, new Map([[old.id, given]]));
    const close = walk(rail.element).find((node) => node.classList.contains("nami-task-rail__close"));
    assert.deepEqual([close.ariaLabel, close.disabled], [`${act} for Restart`.replace("Close for", "Close"), false]);
    const card = walk(rail.element).find((node) => node.classList.contains("nami-task-card__status"));
    assert.deepEqual([card.textContent, card.title], [act === "Close" ? "Replaced. Use Close again." : "Close was refused. Retry close.", says]);
  }
}

// Retry refused for a folder: Edit setup is the one direction, not also the refused run's Retry.
{
  const task = executed("refused", result({ headline: "refused", disposition: "unrun" }));
  task.review.review.message = cause("execution_refused", { origin: "preflight", codes: ["root_unavailable"] });
  const older = /Execution preflight refused\..* Resolve these issues, then select Retry\./;
  pages.plan.render(task, view);
  assert.match(status("plan"), older);
  for (const code of ["replace_folders", "replace_ledger_restored", "replace_draft_refused"]) {
    pages.plan.render(taskWith(task, { startMessage: cause(code) }), view);
    assert.equal(status("plan"), wording(cause(code)));
  }
  // One without a direction of its own leaves the run's, and so does any other message.
  pages.plan.render(taskWith(task, { startMessage: cause("replace_refused") }), view);
  assert.match(status("plan"), older);
  task.review.review.message = cause("selection_committed");
  pages.plan.render(taskWith(task, { startMessage: cause("replace_folders") }), view);
  assert.ok(status("plan").includes(wording(cause("selection_committed"))));
}

// Previous run: shown on the task's page exactly while the last list names a run,
// whatever became of the old task, and opens that run without a command.
{
  // Each shown row names its own run: the click opens the one last rendered.
  const [RUN, AUDIT, CLOSE, OTHER] = ["9", "8", "7", "6"].map((digit) => digit.repeat(32));
  const tasks = [["plan", sync("active")], ["plan", sync("canceled")], ["plan", executed("active", null)],
    ["plan", executed("failed", result({ headline: "failed" }))],
    // A Sync task's Integrity page is the same task's.
    ["integrity", executed("completed", result({ headline: "success" }), { workPane: "verify" })],
    ["integrity", inventory("inventory", "active")], ["integrity", inventory("inventory", "canceled")],
    ["integrity", inventory("verify", "completed", null, { inventoryReview: keptRun(null) })]];
  for (const [page, value] of tasks) {
    const link = action(page, "previous-run");
    for (const [names, predecessor] of [
      [false, null],
      [false, { task_id: "task-old", run_token: null, kept: null }],
      [false, { task_id: "task-old", run_token: null, kept: "close-failed" }],
      [true, { task_id: "task-old", run_token: RUN, kept: null }],
      [true, { task_id: "task-old", run_token: AUDIT, kept: "audit-degraded" }],
      [true, { task_id: "task-old", run_token: CLOSE, kept: "close-failed" }],
      [false, null],
    ]) {
      pages[page].render(taskWith(value, { predecessor }), view);
      assert.equal(offered(page, "previous-run"), names, JSON.stringify([page, predecessor]));
      if (!names) continue;
      assert.deepEqual([link.tagName, link.type, link.disabled === true, link.textContent, link.ariaLabel, link.title],
        ["BUTTON", "button", false, "Previous run", "Previous run in History", "Previous run in History"]);
      calls.length = 0;
      link.dispatch("click");
      assert.deepEqual(calls, [["onPreviousRun", predecessor.run_token]]);
      document.activeElement = null;
      pages[page].focusPreviousRun();
      // Compared by identity: a printed difference of two nodes is unbounded.
      assert.ok(document.activeElement === link, "the page's own link takes the focus on return");
    }
    // Enter still held from Back to task does not press it; a new press does.
    for (const repeat of [true, false]) {
      let prevented = false;
      link.dispatch("keydown", { key: "Enter", repeat, preventDefault() { prevented = true; } });
      assert.equal(prevented, repeat, "Enter held from Back to task does not press Previous run");
    }
  }
  // Another task shown on the same page brings its own run.
  for (const [page, value] of [["plan", sync("canceled")], ["integrity", inventory("inventory", "canceled")]]) {
    for (const [taskId, run] of [["task-first", RUN], ["task-second", OTHER]]) {
      pages[page].render(taskWith(value, { taskId, predecessor: { task_id: "task-old", run_token: run, kept: null } }), view);
      calls.length = 0;
      action(page, "previous-run").dispatch("click");
      assert.deepEqual(calls, [["onPreviousRun", run]], taskId);
    }
  }
  // The rail offers no link.
  const listed = taskWith(sync("canceled"), { predecessor: { task_id: "task-old", run_token: RUN, kept: null } });
  rail.render([listed], listed.id, null, "task", null, new Map([[listed.id, view]]));
  assert.doesNotMatch(shownText(rail.element), /Previous run/);
}
console.log("ok");
