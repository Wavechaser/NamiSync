// The shared review status card (review_status.js) rendered directly: Cancel
// arming by pause support, disarming, the Pause/Resume toggle from
// capabilities, the outcome controls, lifecycle wording, control replies by
// kind, and the bridge.js and app.js tables it mirrors. Pages are covered by
// plan_review_probe and inventory_review_probe.
//
// Run through test_frontend_static.py::test_review_status_card_arms_cancel_by_pause_support_and_words_lifecycles
// in tests/interfaces/web; run_node_probe owns the temporary module graph.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { importAsset, installFakeDom } from "./fake_dom.mjs";
import { taskFixture } from "./task_fixture.mjs";

const [assetRoot] = process.argv.slice(2);
installFakeDom();
let clock = 0;
const timers = new Map();
let timerId = 0;
Object.defineProperty(globalThis, "performance", { value: { now: () => clock }, configurable: true });
globalThis.setTimeout = (callback, delay) => { timers.set(++timerId, { callback, delay }); return timerId; };
globalThis.clearTimeout = (id) => { timers.delete(id); };
const status = await importAsset(assetRoot, "review_status.js");
const { cause } = await importAsset(assetRoot, "causes.js");
const { controlRequest, createReviewStatus, controlNotice, recoveryNotice, lifecycleAdvice, lifecycleGuidance, lifecycleTitle,
  sessionSubject } = status;
const source = async (name) => readFile(join(assetRoot, name), "utf8");

const controls = [];
const outcomes = [];
const card = createReviewStatus({
  actions: { pause: "pause", resume: "resume", cancel: "cancel", check: "check", reload: "reload" },
  onControl: (action) => controls.push(action), onOutcome: (mode) => outcomes.push(mode),
});
const click = (element) => { if (!element.disabled) for (const listener of element.listeners.get("click") ?? []) listener({ currentTarget: element, target: element, preventDefault() {} }); };
const walk = (root) => [root, ...root.children.flatMap(walk)];
const byControl = (name) => walk(card.element).find((value) => value.dataset.control === name);
const toggle = byControl("pause-resume");
const cancel = byControl("cancel");
const check = byControl("check");
const reload = byControl("reload");
const control = (state, capabilities = {}) => ({ state, canPause: state === "running",
  canResume: ["paused", "held"].includes(state), canStop: state !== "canceling", ...capabilities });
const render = (sessionKind, state, extra = {}) => card.render({ owner: "owner-1", sessionKind,
  subject: sessionSubject(sessionKind), controls: true, control: control(state), title: "Title", facts: null,
  status: "Status", tone: "running", progress: { value: 0, indeterminate: false }, check: null, reload: null, ...extra });

// Cancel arms first exactly for kinds bridge.js validates as supporting pause,
// whatever the momentary can_pause; plans and scans stop on one click.
const pauseSupport = new Function(`return ${/const TASK_SESSION_PAUSE_SUPPORT = Object\.freeze\((\{[\s\S]*?\})\);/
  .exec(await source("bridge.js"))[1]};`)();
assert.deepEqual(Object.keys(pauseSupport).sort(),
  ["baseline", "comparison", "inventory", "rebaseline", "storage", "sync-execution", "sync-plan", "verify"], "bridge.js session kinds");
for (const [kind, arms] of Object.entries(pauseSupport)) {
  for (const state of ["running", "paused", "pending"]) {
    controls.length = 0;
    render(kind, state);
    click(cancel);
    if (arms) {
      assert.deepEqual(controls, [], `${kind} ${state}: the first Cancel only arms`);
      assert.deepEqual([cancel.ariaLabel, cancel.ariaPressed, cancel.classList.contains("nami-button--primary")],
        ["Confirm cancellation", "true", true], `${kind} ${state}: armed`);
      click(cancel);
    }
    assert.deepEqual(controls, ["cancel"], `${kind} ${state}: ${arms ? "the second Cancel confirms" : "one click stops"}`);
    assert.equal(cancel.ariaLabel, `Cancel ${sessionSubject(kind).toLowerCase()}`, `${kind} ${state}: disarmed after submission`);
    assert.equal(cancel.ariaPressed, arms ? "false" : null, `${kind} ${state}: only an arming Cancel is a toggle`);
  }
}
controls.length = 0;
render(undefined, "running"); click(cancel);
assert.deepEqual(controls, ["cancel"], "an unknown kind does not arm");

// Arming resets on a lifecycle change, owner replacement, expiry and dispose.
const armed = () => cancel.ariaLabel === "Confirm cancellation";
render("verify", "running"); click(cancel); assert.ok(armed());
render("verify", "running"); assert.ok(armed(), "a repeat render of the same lifecycle keeps the arm");
render("verify", "pausing"); assert.ok(!armed(), "a lifecycle change disarms");
controls.length = 0; click(cancel); assert.deepEqual(controls, [], "after disarming Cancel arms again");
render("verify", "pausing", { owner: "owner-2" }); assert.ok(!armed(), "owner replacement disarms");
click(cancel); clock += 5000; render("verify", "pausing", { owner: "owner-2" });
assert.ok(!armed(), "an expired arm does not survive a render");
click(cancel); const [expiry] = [...timers.values()].slice(-1);
assert.equal(expiry.delay, 5000); expiry.callback(); assert.ok(!armed(), "the expiry timer disarms");
click(cancel); render("verify", "pausing", { owner: "owner-2", cancelBlocked: true });
assert.ok(!armed(), "an unavailable Cancel disarms");
render("verify", "pausing", { owner: "owner-2" }); click(cancel); card.dispose();
assert.ok(!armed(), "dispose disarms");
assert.equal(timers.size, 0, "no arm timer outlives dispose");

// The toggle shows Pause or Resume only from capabilities, never from the label.
for (const [state, capabilities, action, disabled] of [
  ["running", {}, "pause", false],
  ["running", { canPause: false }, "pause", true],
  ["paused", {}, "resume", false],
  ["paused", { canResume: false }, "pause", true],
  ["running", { canPause: false, canResume: true }, "resume", false],
  ["pausing", {}, "pause", true],
  ["pending", {}, "pause", true],
]) {
  render("sync-execution", state, { control: control(state, capabilities) });
  assert.deepEqual([toggle.dataset.action, toggle.disabled], [action, disabled], `${state} ${JSON.stringify(capabilities)}`);
  assert.equal(toggle.ariaLabel, `${action === "resume" ? "Resume" : "Pause"} execution`);
}
controls.length = 0;
render("sync-execution", "paused"); click(toggle);
render("sync-execution", "running"); click(toggle);
assert.deepEqual(controls, ["resume", "pause"]);
render("sync-execution", "completed", { control: control("completed", { canPause: true, canStop: true }) });
assert.equal(toggle.parentElement.hidden, true, "a terminal lifecycle shows no controls, whatever the capabilities");
render("sync-execution", "running", { controls: false });
assert.equal(toggle.parentElement.hidden, true, "a page shows only its own session's controls");
assert.equal(cancel.ariaLabel, "Cancel", "hidden controls name no activity");

// Check outcome and Reload view are separate controls; both can show at once.
for (const [checkModel, reloadModel] of [[null, null], [{}, null], [null, {}], [{}, { disabled: true }]]) {
  render("verify", "running", { check: checkModel, reload: reloadModel });
  assert.deepEqual([check.hidden, reload.hidden], [checkModel === null, reloadModel === null]);
}
assert.deepEqual([check.textContent, reload.textContent, check.disabled, reload.disabled],
  ["Check outcome", "Reload view", false, true]);
outcomes.length = 0;
render("verify", "running", { check: {}, reload: {} }); click(check); click(reload);
assert.deepEqual(outcomes, ["check", "reload"]);
assert.ok(check.parentElement === reload.parentElement && check.parentElement.children.indexOf(check)
  < check.parentElement.children.indexOf(reload), "Check outcome precedes Reload view in one group");

// The status line is a polite live region.
assert.equal(card.status.ariaLive, "polite");
assert.equal(card.status.getAttribute("role"), "status");

// Lifecycle wording for every lifecycle the pages show.
for (const [state, title, guidance, railGuidance] of [
  ["pending", "Baseline waiting to start", "Baseline is waiting to start. It starts automatically.", null],
  ["running", "Baseline in progress", "Baseline is in progress.", null],
  ["pausing", "Pausing baseline", "Pausing at the next safe checkpoint.", null],
  ["paused", "Baseline paused", "Baseline is paused. Resume when ready.", "Baseline is paused. Use Resume all to continue."],
  ["held", "Baseline paused, not started", "Baseline was paused before it started. Resume when ready.",
    "Baseline was paused before it started. Use Resume all to start it."],
  ["canceling", "Canceling baseline", "Canceling at the next safe checkpoint.", null],
  ...["completed", "failed", "canceled", "refused"].map((value) =>
    [value, "Baseline finishing", "Baseline has stopped. Waiting for its final record.", null]),
]) {
  const page = { controls: true, control: control(state), details: true };
  assert.equal(lifecycleTitle(state, "Baseline"), title, state);
  assert.equal(lifecycleGuidance(state, "Baseline", page), guidance, state);
  assert.equal(lifecycleGuidance(state, "Baseline", { bulkResume: true }), railGuidance ?? guidance, `${state} without page controls`);
  const advised = ["pending", "held", "paused", "pausing", "canceling", "completed", "failed", "canceled", "refused"].includes(state);
  assert.equal(lifecycleAdvice(state, "Baseline", { bulkResume: true }), advised ? railGuidance ?? guidance : "", `${state} advice`);
  assert.equal(lifecycleGuidance(state, "Baseline", page, true), "Review item results in Details.",
    `${state} once the session record lands`);
}
// The wording names the page's Resume only while the card's toggle offers it
// enabled: blocked, hidden or without can_resume, it names no control.
for (const [label, model] of [
  ["blocked", { controls: true, control: control("paused"), pauseBlocked: true }],
  ["hidden", { controls: false, control: control("paused") }],
  ["not resumable", { controls: true, control: control("paused", { canResume: false }) }],
]) {
  assert.equal(lifecycleGuidance("paused", "Baseline", model), "Baseline is paused.", label);
  assert.equal(lifecycleAdvice("held", "Baseline", model), "Baseline was paused before it started.", label);
  render("baseline", "paused", model);
  assert.equal(toggle.disabled, true, `${label}: the card refuses the toggle the wording omits`);
}
render("baseline", "paused");
assert.equal(toggle.disabled, false);
assert.equal(lifecycleGuidance("paused", "Baseline", { controls: true, control: control("paused") }),
  "Baseline is paused. Resume when ready.", "a usable Resume is named");

// The direction to Cancel an execution whose setup is to change shows while it
// waits or is paused, and only where the card enables its Cancel.
{
  const { changeSetupAdvice } = await importAsset(assetRoot, "task_status.js");
  for (const state of ["pending", "held", "paused", "running", "pausing", "canceling", "completed", "failed", "canceled", "refused"]) {
    for (const [label, given] of [["usable", {}], ["blocked", { cancelBlocked: true }], ["hidden", { controls: false }],
      ["not stoppable", { control: control(state, { canStop: false }) }]]) {
      const model = { controls: true, control: control(state), ...given };
      render("sync-execution", state, model);
      const usable = !cancel.disabled && !cancel.parentElement.hidden;
      const live = !["canceling", "completed", "failed", "canceled", "refused"].includes(state);
      assert.equal(usable, label === "usable" && live, `${state}, ${label}: Cancel`);
      assert.equal(changeSetupAdvice(model), usable && ["pending", "held", "paused"].includes(state)
        ? "To change its setup, select Cancel execution first." : "", `${state}, ${label}`);
    }
  }
}

// Requests, refusals and recovery are projections of the current attempt.
assert.equal(controlNotice({ actionName: "cancel", accepted: true }), "Cancel requested…");
assert.equal(controlNotice({ actionName: "pause", pending: true }), "Pause requested…");
assert.equal(controlNotice({ actionName: "cancel", accepted: true, superseded: true }), null,
  "an accepted request behind the live lifecycle names no request");
assert.equal(controlNotice({ actionName: "pause", pending: true, superseded: true }), "Pause requested…");
assert.equal(controlNotice({ refusal: cause("control_refused", { action: "pause" }) }), "Pause refused. Follow live status.");
const recovery = { canCheck: true, message: cause("outcome_delayed") };
assert.equal(controlNotice({ actionName: "pause", pending: true, recovery }),
  "Response delayed. Waiting for the original outcome; Check outcome is available.");
assert.equal(controlNotice({ recovery }, false), "The original request outcome is still unavailable.");
assert.equal(recoveryNotice(recovery, false), "The original request outcome is still unavailable.");
assert.equal(lifecycleGuidance("held", "Planning", {}), "Planning was paused before it started.");
assert.equal(lifecycleGuidance("completed", "Verification", {}, true), "Results are available when the review loads.");
assert.deepEqual(["pause", "resume", "cancel"].map(controlRequest),
  ["Pause requested…", "Resume requested…", "Cancel requested…"]);
assert.deepEqual([{ done: 3, total: 10 }, { done: 0, total: null }, { done: null, total: 10 }, undefined]
  .map((progress) => status.loadingFacts(taskFixture(), progress)), ["3 of 10 items.", null, null, null],
  "loading facts are item counts only");
const inconsistent = (sessionId) => taskFixture({ sessionId: "s", snapshot: { session_id: sessionId, progress_inconsistent: true } });
assert.deepEqual([status.loadingFacts(inconsistent("s"), { done: 3, total: 10 }),
  status.loadingFacts(inconsistent("s"), null), status.loadingFacts(inconsistent("other"), null)],
["3 of 10 items. Some progress updates were inconsistent.", "Some progress updates were inconsistent.", null],
"the session's inconsistent-progress note stays; another session's does not apply");

// Judge Verify's shared statement before any surface chooses what to show.
{
  const { endedRunStatement } = await importAsset(assetRoot, "task_status.js");
  const item = "Item recording degraded: some item results may not be saved. This does not affect your files.";
  const history = "History recording degraded: some or all of this run may be missing from History. This does not affect your files.";
  const recording = {recording:"degraded", recording_degraded_items:2};
  const axes = [
    ["clean", {}, [], []],
    ["recording", recording, [item], ["Item recording degraded"]],
    ["audit", {audit:"degraded"}, [history], ["History recording degraded"]],
    ["both", {...recording, audit:"degraded"}, [item, history], ["Item recording degraded", "History recording degraded"]],
  ];
  for (const [headline, lifecycle, facts, title, tone] of [
    ["degraded", "completed", {integrity:"verified"}, "Verification completed", "completed"],
    ["mismatch", "completed", {integrity:"mismatch"}, "Verification needs review", "error"],
    ["canceled", "canceled", {canceled:true}, "Verification canceled", "canceled"],
    ["failed", "failed", {filesystem:"failed"}, "Verification needs review", "error"],
    ["verification-incomplete", "completed", {integrity:"incomplete"}, "Verification incomplete", "degraded"],
  ]) {
    for (const [name, patch, full, short] of axes) {
      const label = `${headline} / ${name}`;
      const result = {headline, disposition:"ran", filesystem:"completed", integrity:"baselined",
        recording:"ok", audit:"ok", canceled:false, error:null, ...facts, ...patch};
      const plain = tone === "completed" && short.length > 0;
      const line = short.length ? [...(plain ? [] : [title]), ...short].join(" · ") + "." : null;
      const statement = endedRunStatement(result, "verify", lifecycle);
      assert.equal(statement.title, title, label);
      assert.equal(statement.state, ["completed", "canceled"].includes(tone) && short.length > 0 ? "degraded" : tone, label);
      assert.deepEqual(statement.warnings, {full, short}, label);
      assert.equal(statement.detail, [...(plain ? [] : [title + "."]), ...full].join(" "), label);
      assert.equal(statement.line, line, label);
      const failed = endedRunStatement({...result, error:"read failed"}, "verify", lifecycle);
      assert.equal(failed.line, line, label);
      assert.equal(failed.advice.at(-1), "read failed", label);
    }
  }

  // A cancel is no finding of its own: the run keeps what happened in it by then.
  const canceled = (kind, facts, options) => endedRunStatement({headline:"canceled", disposition:"ran", filesystem:"canceled",
    integrity:"not-run", recording:"ok", audit:"ok", canceled:true, error:null, ...facts}, kind, "canceled", null, options);
  for (const [kind, subject] of [["baseline", "Baseline"], ["verify", "Verification"], ["rebaseline", "Rebaseline"]]) {
    for (const [facts, title, tone, sentence, advice] of [
      [{disposition:"unrun"}, "canceled", "canceled", "canceled before it started.", []],
      [{}, "canceled", "canceled", "canceled.", []],
      [{integrity:"verified"}, "canceled", "canceled", "canceled.", []],
      // The wire cannot tell a file it could not read from the one the cancel stopped at.
      [{integrity:"incomplete"}, "canceled", "canceled", "canceled.", []],
      [{integrity:"modified"}, "canceled", "degraded", "canceled. A checked file had been modified.", ["A checked file had been modified."]],
      [{integrity:"missing"}, "canceled", "degraded", "canceled. A checked file was missing.", ["A checked file was missing."]],
      [{headline:"mismatch", integrity:"mismatch"}, "needs review", "error", "needs review. It was canceled before it finished.", []],
    ]) {
      const label = `${kind} ${JSON.stringify(facts)}`;
      const statement = canceled(kind, facts);
      assert.deepEqual([statement.title, statement.state, statement.detail, [...statement.advice], statement.line],
        [`${subject} ${title}`, tone, `${subject} ${sentence}`, advice, null], label);
      const warned = canceled(kind, {...facts, audit:"degraded"});
      assert.deepEqual([warned.title, warned.state, warned.detail, warned.line], [statement.title, tone === "error" ? "error" : "degraded",
        `${statement.detail} ${history}`, `${statement.title} · History recording degraded.`], `${label}, audit degraded`);
    }
  }
  for (const [restart, again] of [[null, ""], ["Retry", " Retry is available."], ["Plan again", " Plan again is available."]]) {
    const statement = canceled("sync-execution", {disposition:"unrun"}, {restart});
    assert.deepEqual([statement.title, statement.state, statement.detail],
      ["Execution canceled", "canceled", `Execution canceled before it started.${again}`]);
    // Any other run that never ran did not start.
    for (const headline of ["refused", "failed", "degraded"]) {
      const refused = canceled("sync-execution", {disposition:"unrun", headline, canceled:false}, {restart});
      assert.deepEqual([refused.title, refused.state, refused.detail],
        ["Execution did not start", "error", `Execution did not start.${again}`], headline);
    }
  }
  for (const integrity of ["modified", "missing"]) {
    const finished = endedRunStatement({headline:"verification-incomplete", disposition:"ran", filesystem:"completed", integrity,
      recording:"ok", audit:"ok", canceled:false, error:null}, "verify", "completed");
    assert.deepEqual([finished.title, finished.state, finished.detail, [...finished.advice]],
      ["Verification incomplete", "degraded", "Verification incomplete.", []], `${integrity}, not canceled`);
  }
  const scan = canceled("inventory", {audit:"degraded"});
  assert.deepEqual([scan.title, scan.state], ["Inventory scan canceled", "degraded"]);
}
process.stdout.write("ok\n");
