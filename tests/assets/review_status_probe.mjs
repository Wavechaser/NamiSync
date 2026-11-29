// The shared review status card (review_status.js) rendered directly: Cancel
// arming by pause support, disarming, the Pause/Resume toggle from
// capabilities, the outcome controls, lifecycle wording, control replies by
// kind, and the bridge.js and app.js tables it mirrors. Pages are covered by
// plan_review_probe and inventory_review_probe.
//
// Usage: node review_status_probe.mjs <asset root>
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { importAsset, installFakeDom } from "./fake_dom.mjs";

const [assetRoot] = process.argv.slice(2);
installFakeDom();
let clock = 0;
const timers = new Map();
let timerId = 0;
Object.defineProperty(globalThis, "performance", { value: { now: () => clock }, configurable: true });
globalThis.setTimeout = (callback, delay) => { timers.set(++timerId, { callback, delay }); return timerId; };
globalThis.clearTimeout = (id) => { timers.delete(id); };
const status = await importAsset(assetRoot, "review_status.js");
const { controlRequest, createReviewStatus, isControlReply, lifecycleAdvice, lifecycleGuidance, lifecycleTitle,
  rewordControlReply, sessionSubject } = status;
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
  ["baseline", "inventory", "rebaseline", "sync-execution", "sync-plan", "verify"], "bridge.js session kinds");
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
    [value, "Baseline in progress", "Baseline is in progress.", null]),
]) {
  const page = { controls: true, control: control(state) };
  assert.equal(lifecycleTitle(state, "Baseline"), title, state);
  assert.equal(lifecycleGuidance(state, "Baseline", page), guidance, state);
  assert.equal(lifecycleGuidance(state, "Baseline", false), railGuidance ?? guidance, `${state} without page controls`);
  const advised = ["pending", "held", "paused", "pausing", "canceling"].includes(state);
  assert.equal(lifecycleAdvice(state, "Baseline", false), advised ? railGuidance ?? guidance : "", `${state} advice`);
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

// app.js words every control reply for execution; the pages recognize each
// one, whatever cases app.js adds, and reword it by kind.
const appSource = await source("app.js");
const replySource = /function executionControlMessage\(state\) \{[\s\S]*?\n\}/.exec(appSource)[0];
const appReply = new Function(`${replySource}\n  return executionControlMessage;`)();
const replyCases = [...replySource.matchAll(/case ("[^"]+"):/g)].map((match) => JSON.parse(match[1]));
assert.ok(replyCases.length >= 6 && /default:/.test(replySource), "app.js reply cases found");
for (const state of [...replyCases, null]) {
  assert.ok(isControlReply(appReply(state)), `app.js reply for ${state} is recognized`);
  assert.equal(rewordControlReply(appReply(state), "Execution"), appReply(state), `app.js reply for ${state}`);
  assert.doesNotMatch(appReply(state), /\b(Resume|Pause|Cancel)\b/,
    `app.js reply for ${state} states the lifecycle; the shared wording names usable controls`);
}
for (const [kind, expected] of [
  ["verify", ["Verification waiting.", "Verification running.", "Pausing verification…",
    "Verification paused.", "Verification paused before it started.",
    "Canceling verification…", "Follow live verification status."]],
  ["baseline", ["Baseline waiting.", "Baseline running.", "Pausing baseline…", "Baseline paused.",
    "Baseline paused before it started.", "Canceling baseline…", "Follow live baseline status."]],
  ["rebaseline", ["Rebaseline waiting.", "Rebaseline running.", "Pausing rebaseline…",
    "Rebaseline paused.", "Rebaseline paused before it started.",
    "Canceling rebaseline…", "Follow live rebaseline status."]],
]) {
  assert.deepEqual(["pending", "running", "pausing", "paused", "held", "canceling", null]
    .map((state) => rewordControlReply(appReply(state), sessionSubject(kind))), expected, kind);
}
assert.equal(rewordControlReply("Original control outcome is pending.", "Verification"),
  "Original control outcome is pending.", "other messages pass through");
assert.deepEqual(["pause", "resume", "cancel"].map(controlRequest),
  ["Pause requested…", "Resume requested…", "Cancel requested…"]);
assert.deepEqual([{ done: 3, total: 10 }, { done: 0, total: null }, { done: null, total: 10 }, undefined]
  .map((progress) => status.loadingFacts({}, progress)), ["3 of 10 items.", null, null, null],
  "loading facts are item counts only");
const inconsistent = (sessionId) => ({ sessionId: "s", snapshot: { session_id: sessionId, progress_inconsistent: true } });
assert.deepEqual([status.loadingFacts(inconsistent("s"), { done: 3, total: 10 }),
  status.loadingFacts(inconsistent("s"), null), status.loadingFacts(inconsistent("other"), null)],
["3 of 10 items. Some progress updates were inconsistent.", "Some progress updates were inconsistent.", null],
"the session's inconsistent-progress note stays; another session's does not apply");
process.stdout.write("ok\n");
