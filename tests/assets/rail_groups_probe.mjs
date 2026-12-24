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
const { TASK_GROUPS, cardTone, taskGroup, taskStatusDigest } = await importAsset(process.argv[2], "task_status.js", assets);
const { createTaskRail } = await importAsset(process.argv[2], "rail.js", assets);
const { cause } = await importAsset(process.argv[2], "causes.js", assets);

const SESSION = "5".repeat(32), PLAN = "2".repeat(32);
const walk = (node) => [node, ...node.children.flatMap(walk)];
const callbacks = Object.fromEntries(["onCreate", "onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings",
  "onPauseAll", "onResumeAll", "onStopAll"].map((name) => [name, () => {}]));

const FORM = { source: null, target: null, attempt: null, canPlanAgain: false, setup: { can_edit: false } };
const task = (fields = {}) => taskFixture({ taskId: "task", label: "Task", taskKind: null, sessionKind: null, sessionId: null,
  sessionState: null, sessionReleased: false, review: null, inventoryReview: null, error: null, inventoryError: null,
  startMessage: null, close: null, executionExists: false, executionAttempt: null, workPane: "plan", planRequestId: null,
  snapshot: null, form: FORM, ...fields });
const kindOf = (kind) => ["sync-plan", "sync-execution"].includes(kind) ? "sync-plan" : "inventory";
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
  const rail = createTaskRail(callbacks);
  for (const [name, value, tone, group, view] of [...STATES,
    ...PAGE_FACTS.map(([name, value, tone, view]) => [name, value, tone, "attention", view])]) {
    const digest = taskStatusDigest(value, true, viewOf(view));
    assert.deepEqual([cardTone(value, digest), taskGroup(value, viewOf(view))], [tone, group], name);
    rail.render([value], null, null, "task", null, new Map([[value.id, viewOf(view)]]));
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
    if (value.settled) {
      settled += 1;
      assert.equal(group, "finished", `the host calls it settled: ${value.name}`);
    } else if (group === "finished") kept.add([value.kind, headline, integrity, recording, audit].join(" "));
  }
  assert.ok(settled > 0 && settled < cases.length, "the host's table holds both answers");
  assert.deepEqual([...kept].sort(), KEPT, "Finished here, but the host keeps the task");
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
assert.deepEqual([trigger().ariaLabel, shown().length, line.hidden, line.textContent], ["Filter", 127, true, ""]);
assert.deepEqual(counts(), [127, 0, 26, 50, 25, 26]);
assert.equal(line.getAttribute("role"), null, "the hidden count is plain text");
assert.equal(find((node) => node.classList.contains("nami-task-rail__notice")).textContent, "",
  "the first notice stays the bulk result");

choose("finished");
assert.deepEqual([trigger().ariaLabel, shown().length, line.textContent],
  ["Filter 25 of 127 tasks", 25, "102 tasks hidden by the filter."]);
assert.deepEqual([rows().length, counts()], [127, [127, 0, 26, 50, 25, 26]], "counts and rows cover hidden tasks");
for (const name of ["Pause all", "Resume all"]) {
  assert.equal(find((node) => node.ariaLabel === name).disabled, false, `${name} still sees the hidden tasks`);
}
choose("ready");
assert.equal(shown().length, 51, "groups add up");
choose("all");
assert.deepEqual([shown().length, trigger().ariaLabel, line.hidden], [127, "Filter", true]);

// The current task shows on every page; an empty group shows only it.
choose("attention");
for (page of ["draft", "settings", "history", "locations", "database", "task"]) {
  draw();
  assert.deepEqual(shown(), ["Task 4"], page);
}
assert.deepEqual([trigger().ariaLabel, line.textContent], ["Filter 1 of 127 tasks", "126 tasks hidden by the filter."]);
current = null;
draw();
assert.deepEqual([shown(), trigger().ariaLabel], [[], "Filter 0 of 127 tasks"]);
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
assert.deepEqual([isAll(), shown()], ["true", ["Task 3"]]);
process.stdout.write("ok\n");
