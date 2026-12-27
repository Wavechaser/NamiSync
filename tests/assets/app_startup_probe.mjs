import assert from "node:assert/strict";
import { dirname } from "node:path";
import { assetModules } from "./asset_modules.mjs";
import { bridgeDouble } from "./task_probe.mjs";

class HTMLElementFake {
  constructor(textContent = "") {
    this.textContent = textContent;
    this.appended = [];
  }

  append(...values) {
    this.appended.push(...values);
  }
}

class HTMLSelectElementFake extends HTMLElementFake {}

globalThis.Element = HTMLElementFake;
globalThis.HTMLElement = HTMLElementFake;
globalThis.HTMLSelectElement = HTMLSelectElementFake;
const app = new HTMLElementFake();
const status = new HTMLElementFake("Starting...");
// index.html marks the status line while the page starts.
status.dataset = { state: "starting" };
const theme = new HTMLSelectElementFake();
const settings = new HTMLElementFake();
const themeOptions = new HTMLElementFake();
const themeOutcomeStatus = new HTMLElementFake();
const themeRefresh = new HTMLElementFake();
const titleSelector = new HTMLElementFake();
// The host's startup notice (M2-B21 O2b): the page removes it once the bridge opens.
const startupNotice = new HTMLElementFake();
let noticeRemovals = 0;
startupNotice.remove = () => { noticeRemovals += 1; };
themeRefresh.addEventListener = () => {};
const body = new HTMLElementFake();
globalThis.document = {
  documentElement: new HTMLElementFake(),
  body,
  querySelector(selector) {
    return selector === "#app"
      ? app
      : selector === "#host-status"
        ? status
        : selector === "#theme-mode"
          ? theme
          : selector === "#settings-view"
            ? settings
            : selector === "#theme-options" ? themeOptions
              : selector === "#theme-outcome-status" ? themeOutcomeStatus
                : selector === "#theme-refresh" ? themeRefresh
                  : selector === "#title-selector" ? titleSelector
                    : selector === "#startup-notice" ? startupNotice : null;
  },
};

const listeners = new Map();
globalThis.window = {
  chrome: { webview: {} },
  addEventListener(name, callback) {
    const callbacks = listeners.get(name) ?? [];
    callbacks.push(callback);
    listeners.set(name, callbacks);
  },
};

const shellAcknowledgements = [];
const echoAttempts = [];
let operationalMarks = 0;
let themeOpens = 0;
let themeRefreshes = 0;
let taskCreates = 0;
let rawApiReady = false;
let resolveRawApiReadiness;
const rawApiReadiness = new Promise((resolve) => {
  resolveRawApiReadiness = resolve;
});
let readinessRevision = 0;
let latestChallenge = null;
let readinessWaiters = [];

function pendingAttempt(entries, value = undefined) {
  let resolve;
  let reject;
  const promise = new Promise((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  entries.push({ promise, resolve, reject, value });
  return promise;
}

function emitChallenge(challenge) {
  readinessRevision += 1;
  latestChallenge = challenge;
  const ready = readinessWaiters.filter(
    (waiter) => readinessRevision > waiter.baseline,
  );
  readinessWaiters = readinessWaiters.filter(
    (waiter) => readinessRevision <= waiter.baseline,
  );
  for (const waiter of ready) waiter.resolve(challenge);
}

globalThis.startupHarness = {
  createTask() {
    taskCreates += 1;
    return Promise.resolve({ task_id: "task-" + "1".repeat(32) });
  },
  whenBridgeApiReady() {
    return rawApiReady ? Promise.resolve() : rawApiReadiness;
  },
  signalBridgeApiReady() {
    rawApiReady = true;
    resolveRawApiReadiness();
  },
  acknowledgeShellReady() {
    return pendingAttempt(shellAcknowledgements);
  },
  echoReadiness(challenge) {
    return pendingAttempt(echoAttempts, challenge);
  },
  markBridgeOperational() { operationalMarks += 1; },
  listTasks: async () => ({ tasks: [] }),
  probeRecentPairs: async () => ({ pairs: [] }),
  startComparison: () => { throw new Error("unexpected comparison"); },
  startStorage: () => { throw new Error("unexpected storage"); },
  getStorageWindow: () => { throw new Error("unexpected storage"); },
  openStorageView: () => { throw new Error("unexpected storage"); },
  updateStorageView: () => { throw new Error("unexpected storage"); },
  comparisonBlocker: () => { throw new Error("unexpected comparison"); },
  getComparisonDetail: () => { throw new Error("unexpected comparison"); },
  getComparisonWindow: () => { throw new Error("unexpected comparison"); },
  openComparisonView: () => { throw new Error("unexpected comparison"); },
  reviewAdoption: () => { throw new Error("unexpected adoption"); },
  commitAdoption: () => { throw new Error("unexpected adoption"); },
  updateComparisonView: () => { throw new Error("unexpected comparison"); },
  readVolumes: () => { throw new Error("unexpected volume read"); },
  readSetup: async (task_id = null) => ({
    task_id,
    snapshot: {
      setup_state: "default", task_kind: null, source: null, target: null, root: null,
      options: { filters: [], deletion_policy: "trash", trash_on_update: false,
        preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
        propagate_source_casing: false, verify_after_execute: false },
      plan_again: null,
    },
    recents: task_id === null ? { sources: [], targets: [], pairs: [] } : null,
  }),
  readiness: Object.freeze({
    revision: () => readinessRevision,
    whenReceivedAfter(baseline) {
      if (readinessRevision > baseline) return Promise.resolve(latestChallenge);
      return new Promise((resolve) => {
        readinessWaiters.push({ baseline, resolve });
      });
    },
  }),
};

globalThis.startupCall = (name, args) => globalThis.startupHarness[name](...args);
const assetRoot = dirname(process.argv[2]);
const modules = await assetModules(assetRoot, {
  "bridge.js": bridgeDouble("globalThis.startupCall", assetRoot),
  "row_menu.js": "export function installPathMenus() {}",
  "readiness.js": "export const installReadinessReceiver = () => globalThis.startupHarness.readiness;",
  "appearance.js": `
    export const installAppearanceReceiver = (_webview, _root, onApplied) => {
      onApplied();
      return Object.freeze({});
    };
  `,
  "theme.js": `
    export const installCombobox = () => ({});
    export const installThemeCombobox = (root) => root;
    export const installThemeSelector = () => Object.freeze({
      invalidate() {},
      open() { return globalThis.startupHarness.openTheme(); },
      refresh() { return globalThis.startupHarness.refreshTheme(); },
    });
  `,
  "settings.js": "export const installSetupDefaults = () => ({ open() {} });",
  "about.js": "export const installAboutNotices = () => ({ element: {} });",
  "execution_confirmation.js": "export const createExecutionConfirmation = () => ({ element: {}, show() {} });",
  "panels.js": "export const createWorkPanel = () => ({ element: {}, setupSelector: {hidden: true}, render() {} });",
  "view_selector.js": "export const createViewSelector = () => ({ element: {}, render() {} });",
  "rail.js": "export const createTaskRail = () => ({ element: {}, render() {} });",
});
const { BridgeTransportError, BridgeCommandError } = await modules.load("bridge.js");

window.addEventListener("pywebviewready", () => {
  globalThis.startupHarness.signalBridgeApiReady();
});
globalThis.startupHarness.openTheme = () => {
  themeOpens += 1;
  return new Promise(() => {});
};
globalThis.startupHarness.refreshTheme = () => {
  themeRefreshes += 1;
  return Promise.resolve(false);
};
await modules.load("app.js");
for (let turn = 0; turn < 4; turn += 1) await Promise.resolve();
assert.equal(themeRefreshes, 1, "early appearance refresh is readiness-neutral");
assert.equal(
  shellAcknowledgements.length,
  0,
  "startup waits while the raw bridge API is absent",
);

const challenge = "a".repeat(32);
for (const callback of listeners.get("pywebviewready") ?? []) callback();
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.equal(
  shellAcknowledgements.length,
  1,
  "initial bridge readiness starts one shell acknowledgement",
);
assert.equal(echoAttempts.length, 0);
shellAcknowledgements[0].reject(
  new BridgeTransportError("lost shell response"),
);
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.equal(status.textContent, "Starting...");
assert.equal(operationalMarks, 0);
assert.equal(echoAttempts.length, 0);
emitChallenge(challenge);
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.deepEqual(echoAttempts.map((attempt) => attempt.value), [challenge]);
echoAttempts[0].resolve({ acknowledged: false });
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.deepEqual(
  echoAttempts.map((attempt) => attempt.value),
  [challenge, challenge],
  "a false result retries the identical challenge exactly once",
);
const scenario = process.argv[3] ?? "ready";
if (scenario === "unconfirmed") {
  echoAttempts[1].resolve({ acknowledged: false });
  for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
  assert.equal(echoAttempts.length, 2, "an unconfirmed echo is not retried again");
  assert.equal(operationalMarks, 0, "an unconfirmed echo never opens the bridge");
  assert.equal(taskCreates, 0);
  assert.equal(status.textContent, "Starting...", "the page never claims Ready");
  assert.equal(noticeRemovals, 0, "the notice stays until the bridge opens");
  process.stdout.write("ok");
  process.exit(0);
}
if (scenario === "full") {
  // A message shown while starting ends the starting state, so Ready cannot replace it.
  globalThis.startupHarness.createTask = () => Promise.reject(
    Object.assign(new BridgeCommandError("full"), { code: "task_capacity" }));
}
assert.equal(noticeRemovals, 0, "the notice stays until the bridge opens");
echoAttempts[1].resolve({ acknowledged: true });
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.equal(noticeRemovals, 1, "the bridge's opening removes the notice once");
if (scenario === "full") {
  assert.equal(operationalMarks, 1);
  assert.match(status.textContent, /task slots are in use/);
  assert.equal(status.dataset.state, undefined);
  process.stdout.write("ok");
  process.exit(0);
}
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.equal(status.textContent, "Ready");
assert.equal(operationalMarks, 1);
assert.equal(taskCreates, 1, "empty startup creates one real blank task");
assert.equal(themeOpens, 1, "post-OPEN cosmetic initialization is fire-and-forget");

for (const callback of listeners.get("pywebviewready") ?? []) callback();
for (let turn = 0; turn < 8; turn += 1) await Promise.resolve();
assert.equal(status.textContent, "Ready");
assert.equal(shellAcknowledgements.length, 1, "a second ready event cannot restart startup");
assert.equal(echoAttempts.length, 2);
assert.equal(operationalMarks, 1);
assert.equal(themeOpens, 1);
assert.equal(taskCreates, 1, "a second ready event cannot create another task");

process.stdout.write("ok");
