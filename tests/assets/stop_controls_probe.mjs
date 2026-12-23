// Stop on both review pages (M2-B10a): the page offers Cancel alone while its
// task checks folders, scans or plans, and none between a start's dispatch and
// its session; it words the ended session truthfully, and each message ends with
// the state it describes.
//
// Run through tests/interfaces/web/test_review_parity.py.
import assert from "node:assert/strict";
import { importAsset, installFakeDom } from "./fake_dom.mjs";
import { liveSnapshot, taskFixture, taskWith, terminalSnapshot } from "./task_fixture.mjs";

const [assetRoot] = process.argv.slice(2);
installFakeDom();
const modules = new Map();
const { createPlanReviewPanel } = await importAsset(assetRoot, "plan_review.js", modules);
const { createInventoryReviewPanel } = await importAsset(assetRoot, "inventory_review.js", modules);
const { cause } = await importAsset(assetRoot, "causes.js", modules);
const walk = (root) => [root, ...root.children.flatMap(walk)];
const SESSION = "5".repeat(32);
const OFFERED = true, WITHHELD = false;

for (const [kind, create, noun, live, alone, again] of [
  ["sync-plan", createPlanReviewPanel, "planning", "Planning", "",
    "Select Retry to plan these folders again, or Edit setup to change them first."],
  ["inventory", createInventoryReviewPanel, "inventory scan", "Inventory scan",
    "No scan was recorded.", "No scan was recorded. Select Retry to scan this folder again, or Edit setup to change it first."],
]) {
  const calls = [];
  const callbacks = new Proxy({}, { get: (_target, name) => (...args) => { calls.push([name, ...args]); } });
  const panel = create(callbacks, { expanded: false });
  const control = (name) => walk(panel.element).find((node) => node.dataset.control === name);
  const text = (part) => walk(panel.element).find((node) => node.classList.contains(`nami-plan-review__${part}`)).textContent;
  const attempt = (dispatched, more = {}) => ({ kind, running: true, dispatched, recovery: null, sessionId: null, ...more });
  const asked = { actionName: "cancel", pending: true, accepted: false, superseded: false, refusal: null, recovery: null };
  const task = (patch) => taskFixture({ taskId: "task-stop", label: "Stop", taskKind: null, sessionKind: null, sessionId: null,
    sessionState: null, sessionReleased: false, review: null, inventoryReview: null, error: null, inventoryError: null, close: null,
    form: { source: { text: "C:\\source" }, target: { text: "D:\\target" }, options: null, attempt: null }, workPane: "plan", snapshot: null, ...patch });
  const session = (snapshot, patch = {}) => task({ taskKind: kind, sessionKind: kind, sessionId: SESSION,
    sessionState: snapshot?.session_state, snapshot, ...patch });
  const starting = (dispatched, patch = {}, more = {}) => task({ taskKind: kind,
    form: { source: { text: "C:\\source" }, target: { text: "D:\\target" }, options: null, attempt: attempt(dispatched, more) }, ...patch });
  const running = (state, more) => liveSnapshot(SESSION, state, more);
  const shown = (value, label, offered, wording) => {
    panel.render(value);
    const [cancel, toggle] = [control("cancel"), control("pause-resume")];
    assert.deepEqual([cancel.parentElement.hidden, toggle.hidden, cancel.ariaLabel, cancel.disabled], [false, true, label, !offered], wording);
    calls.length = 0;
    if (!cancel.disabled) cancel.dispatch("click");
    assert.deepEqual(calls.map(([name, argument]) => [name, argument === value]), offered ? [["onStop", true]] : [],
      `${wording}: one click asks to stop this task and nothing else`);
  };

  shown(starting(false), "Cancel folder check", OFFERED, "checking");
  // A start already sent has no session to name yet, so nothing is offered.
  panel.render(starting(true));
  assert.equal(control("cancel").parentElement.hidden, true, "starting");
  assert.doesNotMatch(text("status"), /cancel/i);
  shown(session(null, { sessionState: "active" }), `Cancel ${noun}`, OFFERED, "a named session, before its first live status");
  shown(session(null, { sessionState: "active", drainUnavailable: true }), `Cancel ${noun}`, WITHHELD, "its updates stopped");
  for (const state of ["pending", "held", "running", "paused"]) {
    shown(session(running(state)), `Cancel ${noun}`, OFFERED, state);
  }
  shown(session(running("canceling")), `Cancel ${noun}`, WITHHELD, "canceling");
  shown(session(running("running"), { close: { state: "waiting", recovery: null } }), `Cancel ${noun}`, WITHHELD, "closing");
  shown(session(running("running"), { stop: asked }), `Cancel ${noun}`, WITHHELD, "asked");
  assert.match(text("status"), /Cancel requested…/);
  shown(session(running("running"), { stop: { ...asked, pending: false, refusal: cause("stop_unconfirmed") } }),
    `Cancel ${noun}`, OFFERED, "unconfirmed");
  assert.match(text("status"), /Cancel could not be confirmed\. Follow live status, or cancel again\./);

  // A lost reply offers the shared Check, which asks about this stop.
  const lost = session(running("running"), { stop: { ...asked,
    recovery: { state: "unavailable", checking: false, canCheck: true, message: cause("outcome_unavailable") } } });
  panel.render(lost);
  assert.deepEqual([control("check").hidden, control("check").disabled], [false, false]);
  calls.length = 0;
  control("check").dispatch("click");
  assert.deepEqual(calls.map(([name, argument]) => [name, argument === lost]), [["onCheckStop", true]]);

  // Start and cancel both unanswered: Check's words, state and click concern one request,
  // the start while it can be checked, otherwise the cancel.
  const WAITING = "Response delayed. Waiting for the original outcome; Check outcome is available.";
  const LOST = "Outcome unavailable. Select Check outcome to observe the original request, or close and reopen NamiSync to review current state.";
  const DEAD = "Original outcome cannot be confirmed. Close and reopen NamiSync to review current state.";
  for (const [state, canCheck, message, asks, says, omits] of [
    ["pending", true, "outcome_delayed", ["onCheckStart"], [WAITING, "Cancel requested…"], [LOST]],
    ["submitting", false, null, ["onCheckStop"], [LOST], [WAITING]],
    ["fixed-unknown", false, "outcome_unconfirmed", ["onCheckStop"], [LOST], [DEAD, "still unavailable"]],
  ]) {
    const both = taskWith(lost, { form: { ...starting(true).attempts.start.form, attempt: attempt(true,
      { running: state !== "fixed-unknown", recovery: { state, checking: false, canCheck, message: message && cause(message) } }) } });
    panel.render(both);
    assert.deepEqual([control("check").hidden, control("check").disabled, control("cancel").disabled], [false, false, true], state);
    for (const words of says) assert.ok(text("status").includes(words), `${state}: ${text("status")}`);
    for (const words of omits) assert.ok(!text("status").includes(words), `${state}: ${text("status")}`);
    calls.length = 0;
    control("check").dispatch("click");
    assert.deepEqual(calls.map(([name]) => name), asks, state);
    // While that request is being checked, Check waits.
    const checking = asks[0] === "onCheckStop" ? { stop: { ...both.attempts.stop, recovery: { ...both.attempts.stop.recovery, checking: true } } }
      : { form: { ...both.attempts.start.form, attempt: { ...both.attempts.start.form.attempt,
        recovery: { ...both.attempts.start.form.attempt.recovery, checking: true } } } };
    panel.render(taskWith(both, checking));
    assert.deepEqual([control("check").hidden, control("check").disabled], [false, true], `${state}, checking`);
  }

  // An unknown start outcome keeps its own recovery: nothing is known to stop.
  const unknown = { running: false,
    recovery: { state: "fixed-unknown", checking: false, canCheck: false, message: cause("outcome_unconfirmed") } };
  panel.render(starting(true, {}, unknown));
  assert.equal(text("status-title"), "Outcome unknown");
  assert.doesNotMatch(text("status"), /Cancel/, "no cancel was sent");
  assert.equal(control("cancel").parentElement.hidden, true, "a start with an unknown outcome");

  const ended = (state) => {
    const { terminal_result, ...rest } = terminalSnapshot("task-stop", SESSION, 3);
    return { ...rest, session_state: state, lifecycle_state: state,
      terminal_result: { ...terminal_result, headline: state, canceled: state === "canceled" } };
  };
  for (const released of [false, true]) {
    panel.render(session(ended("canceled"), { sessionReleased: released }));
    assert.equal(control("cancel").parentElement.hidden, true, "an ended session offers nothing to stop");
    assert.equal(text("status-title"), `${live} canceled`);
    assert.equal(text("status"), alone, "no direction while neither control is offered");
    panel.render(session(ended("canceled"), { sessionReleased: released,
      form: { source: { text: "C:\\source" }, target: { text: "D:\\target" }, options: null, attempt: null, setup: { can_edit: true } } }));
    // Retry waits for the release, and so does the direction to it.
    assert.equal(text("status"), released ? again : alone);
    const shown = (name) => walk(panel.element).find((node) => node.dataset.action === name).hidden === false;
    assert.deepEqual([shown("retry"), shown("edit-setup")], [released, true]);
    assert.doesNotMatch(text("status-summary"), /ready|in progress/i);
  }
  panel.render(session(ended("completed"), { sessionReleased: true }));
  assert.doesNotMatch(`${text("status-title")} ${text("status")}`, /cancel/i, "a finished session is not canceled");
  panel.dispose();
}
console.log("ok");
