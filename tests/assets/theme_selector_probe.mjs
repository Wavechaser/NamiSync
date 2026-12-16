import assert from "node:assert/strict";
import { getEventListeners } from "node:events";
import { dirname } from "node:path";
import { assetModules } from "./asset_modules.mjs";
import { FakeElement, installFakeDom } from "./fake_dom.mjs";

class SelectFake extends EventTarget {
  disabled = false;
  value = "system";

  choose(value) {
    this.value = value;
    this.dispatchEvent(new Event("change"));
  }
}

const document = installFakeDom();
document.documentElement.dataset.theme = "native-effective-theme";
const modules = await assetModules(dirname(process.argv[2]), {
  "bridge.js": `
    export class BridgeTransportError extends Error {}
    export class BridgeCommandError extends Error {}
    export let readCosmeticSection, replaceCosmeticSection;
    export function configure(read, replace) {
      readCosmeticSection = read;
      replaceCosmeticSection = replace;
    }`,
});
const { configure, BridgeTransportError, BridgeCommandError } = await modules.load("bridge.js");
const { installThemeCombobox, installThemeSelector } = await modules.load("theme.js");
const { createThemeCommands } = await modules.load("theme_commands.js");

function install(select, { read, replace, onOutcomeStatus }) {
  configure(read, replace);
  return installThemeSelector(select, { createThemeCommands, onOutcomeStatus });
}

function section(theme, revision) {
  return {
    section: "appearance",
    value_version: 1,
    revision,
    dirty: false,
    value: { theme },
  };
}

function replacement(theme, revision, disposition = "applied") {
  return { ...section(theme, revision), disposition };
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  return { promise, resolve, reject };
}

async function flushUntil(predicate) {
  for (let turn = 0; turn < 48; turn += 1) {
    if (predicate()) {
      return;
    }
    await Promise.resolve();
  }
  assert.fail("theme selector probe did not reach the expected state");
}

async function flushTurns() {
  for (let turn = 0; turn < 12; turn += 1) {
    await Promise.resolve();
  }
}

// Initial cosmetic failure is isolated: the selector stays disabled and an
// unrelated operational readiness label is not replaced.
{
  const select = new SelectFake();
  const shell = { status: "Ready" };
  let reads = 0;
  const controller = install(select, {
    read: async () => {
      reads += 1;
      throw new Error("structured terminal failure");
    },
    replace: async () => assert.fail("replace is unavailable before a read"),
  });
  assert.equal(select.disabled, true);
  assert.equal(reads, 0, "installation does not start the pre-OPEN deadline");
  assert.equal(await controller.refresh(), false);
  assert.equal(reads, 0, "appearance before OPEN cannot start a cosmetic read");
  assert.equal(await controller.open(), false);
  assert.equal(reads, 1);
  assert.equal(select.disabled, true);
  assert.equal(select.value, "system");
  assert.equal(shell.status, "Ready");
}

// A validated native appearance publication refreshes a current selector, so
// a late accepted mutation from an older document cannot leave it stale.
{
  const select = new SelectFake();
  let server = section("system", 0);
  let reads = 0;
  const appliedRevisions = [];
  const controller = install(select, {
    read: async (appliedRevision) => {
      reads += 1;
      appliedRevisions.push(appliedRevision);
      return server;
    },
    replace: async () => assert.fail("no selector replacement is expected"),
  });
  await controller.open(2);
  server = section("dark", 1);
  assert.equal(await controller.refresh(7), true);
  assert.equal(reads, 2);
  assert.deepEqual(appliedRevisions, [2, 7]);
  assert.equal(select.value, "dark");
  assert.equal(select.disabled, false);
}

// Rapid choices are serialized. The browser restores the last authoritative
// value immediately and uses each accepted revision for the next request.
{
  const select = new SelectFake();
  const attempts = [];
  const first = deferred();
  const second = deferred();
  let active = 0;
  let maximumActive = 0;
  const controller = install(select, {
    read: async () => section("system", 0),
    replace(revision, theme) {
      attempts.push({ revision, theme });
      active += 1;
      maximumActive = Math.max(maximumActive, active);
      const pending = attempts.length === 1 ? first : second;
      return pending.promise.finally(() => {
        active -= 1;
      });
    },
  });
  assert.equal(await controller.open(), true);
  assert.equal(select.disabled, false);

  select.choose("light");
  assert.equal(select.disabled, true);
  assert.equal(select.value, "system", "the choice is not rendered optimistically");
  await flushUntil(() => attempts.length === 1);
  select.choose("dark");
  assert.equal(select.value, "system");
  assert.equal(attempts.length, 1);

  first.resolve(replacement("light", 1));
  await flushUntil(() => attempts.length === 2);
  assert.deepEqual(attempts, [
    { revision: 0, theme: "light" },
    { revision: 1, theme: "dark" },
  ]);
  assert.equal(select.value, "light");
  second.resolve(replacement("dark", 2));
  await flushUntil(() => !select.disabled);
  assert.equal(select.value, "dark");
  assert.equal(maximumActive, 1);
}

// A conflict result is authoritative and settles without replaying the user's
// stale intent.
{
  const select = new SelectFake();
  const attempts = [];
  const controller = install(select, {
    read: async () => section("light", 4),
    replace: async (revision, theme) => {
      attempts.push({ revision, theme });
      return replacement("system", 5, "conflict");
    },
  });
  await controller.open();
  select.choose("dark");
  await flushUntil(() => !select.disabled);
  assert.deepEqual(attempts, [{ revision: 4, theme: "dark" }]);
  assert.equal(select.value, "system");
}

// An uncertain but accepted replacement is reconciled by a guarded read. The
// mutating request itself is never replayed.
{
  const select = new SelectFake();
  let reads = 0;
  let replacements = 0;
  const controller = install(select, {
    read: async () => {
      reads += 1;
      return reads === 1 ? section("system", 0) : section("dark", 1);
    },
    replace: async () => {
      replacements += 1;
      throw new BridgeTransportError("uncertain replacement");
    },
  });
  await controller.open();
  select.choose("dark");
  await flushUntil(() => !select.disabled);
  assert.equal(reads, 2);
  assert.equal(replacements, 1);
  assert.equal(select.value, "dark");
}

// A stale or inconsistent result cannot regress the accepted revision or value.
for (const revision of [7, 8]) {
  const select = new SelectFake();
  const controller = install(select, {
    read: async () => section("dark", 8),
    replace: async () => replacement("light", revision),
  });
  await controller.open();
  select.choose("light");
  await flushTurns();
  assert.equal(select.value, "dark");
  assert.equal(select.disabled, true);
}

// A DOM value outside the fixed schema cannot reach the bridge and cannot
// displace the last confirmed selection.
{
  const select = new SelectFake();
  let replacements = 0;
  const controller = install(select, {
    read: async () => section("system", 1),
    replace: async () => {
      replacements += 1;
      return replacement("system", 1, "noop");
    },
  });
  await controller.open();
  select.choose("sepia");
  assert.equal(replacements, 0);
  assert.equal(select.value, "system");
  assert.equal(select.disabled, true);
}

// If uncertainty cannot be reconciled, the last confirmed value remains and
// the control cannot admit another mutation.
{
  const select = new SelectFake();
  let reads = 0;
  const controller = install(select, {
    read: async () => {
      reads += 1;
      if (reads === 1) return section("light", 2);
      throw new BridgeTransportError("uncertain reconciliation");
    },
    replace: async () => {
      throw new BridgeTransportError("uncertain replacement");
    },
  });
  await controller.open();
  select.choose("dark");
  await flushTurns();
  assert.equal(reads, 2);
  assert.equal(select.value, "light");
  assert.equal(select.disabled, true);
}

// A refusal or lost reply reads current truth. An unchanged revision permits
// fresh intent without repeating the old replacement or claiming its outcome.
for (const failure of [
  new Error("terminal command refusal"),
  new BridgeTransportError("uncertain replacement"),
  new BridgeCommandError("internal_error"),
]) {
  const select = new SelectFake();
  const statuses = [];
  let replacements = 0;
  let reads = 0;
  const controller = install(select, {
    read: async () => { reads += 1; return section("light", 3); },
    replace: async () => {
      replacements += 1;
      throw failure;
    },
    onOutcomeStatus: (message, canRetry) => statuses.push([message, canRetry]),
  });
  await controller.open();
  select.choose("dark");
  await flushTurns();
  assert.equal(select.disabled, false);
  assert.equal(select.value, "light");
  assert.equal(replacements, 1, "reconciliation never replays the mutation");
  assert.equal(reads, 2);
  assert.equal(statuses.at(-1)[1], true, "the user may refresh to check the earlier change");
  assert.equal(await controller.refresh(), true);
  select.choose("system");
  await flushTurns();
  assert.equal(replacements, 2, "only fresh user intent submits a second mutation");
  assert.equal(reads, 4);
}

// Explicit Refresh does not wait for a lost original reply. A late reply cannot
// overwrite a newer displayed choice or clear that choice's pending feedback.
{
  const select = new SelectFake();
  const admitted = deferred();
  const latest = deferred();
  const attempts = [];
  const statuses = [];
  let reads = 0;
  const controller = install(select, {
    read: async () => {
      reads += 1;
      return reads === 1 ? section("system", 0) : section("dark", 1);
    },
    replace: (revision, theme, onDelayed) => {
      attempts.push({ revision, theme });
      onDelayed();
      return attempts.length === 1 ? admitted.promise : latest.promise;
    },
    onOutcomeStatus: (message, canRefresh) => statuses.push([message, canRefresh]),
  });
  await controller.open();
  select.choose("dark");
  await flushUntil(() => select.disabled);
  assert.equal(await controller.refresh(), true);
  assert.equal(reads, 2);
  assert.equal(select.value, "dark");
  assert.equal(select.disabled, false);
  select.choose("system");
  const currentFeedback = statuses.at(-1);
  admitted.resolve(replacement("dark", 1));
  await flushTurns();
  assert.equal(select.value, "dark");
  assert.equal(select.disabled, true);
  assert.deepEqual(statuses.at(-1), currentFeedback);
  latest.resolve(replacement("system", 2));
  await flushUntil(() => !select.disabled);
  assert.equal(select.value, "system");
  assert.deepEqual(attempts, [
    { revision: 0, theme: "dark" }, { revision: 1, theme: "system" },
  ]);
}

// A later bridge generation owns the selector even when an older read settles
// afterward.
{
  const select = new SelectFake();
  const stale = deferred();
  let reads = 0;
  const controller = install(select, {
    read() {
      reads += 1;
      return reads === 1 ? stale.promise : Promise.resolve(section("light", 2));
    },
    replace: async () => assert.fail("no replacement is expected"),
  });
  const oldOpen = controller.open();
  controller.invalidate();
  assert.equal(select.disabled, true);
  assert.equal(await controller.open(), true);
  assert.equal(select.value, "light");
  stale.resolve(section("dark", 99));
  assert.equal(await oldOpen, false);
  assert.equal(select.value, "light");
  assert.equal(select.disabled, false);
}

// Closing revokes the current replacement and all further reads, including
// recovery when the original reply is lost.
{
  const select = new SelectFake();
  const pending = deferred();
  const statuses = [];
  let reads = 0;
  const controller = install(select, {
    read: async () => section("light", ++reads),
    replace: () => pending.promise,
    onOutcomeStatus: (message) => statuses.push(message),
  });
  await controller.open();
  select.choose("dark");
  controller.close();
  pending.reject(new BridgeTransportError("late failure"));
  await flushTurns();
  assert.equal(await controller.open(), false);
  assert.equal(await controller.refresh(), false);
  assert.equal(reads, 1);
  assert.deepEqual(statuses, [null]);
  assert.equal(select.disabled, true);
  assert.equal(select.value, "light");
  assert.equal(getEventListeners(select, "change").length, 0);
}

// Escape cancels keyboard travel. Enter sends one revision-bound choice and
// the combobox displays the confirmed value until the response arrives.
{
  globalThis.HTMLButtonElement = FakeElement;
  const root = document.createElement("div");
  const trigger = document.createElement("button");
  const label = document.createElement("span");
  const popup = document.createElement("div");
  trigger.setAttribute("aria-controls", "theme-options");
  document.getElementById = (id) => id === "theme-options" ? popup : null;
  root.querySelector = () => trigger;
  trigger.querySelector = () => label;
  root.dispatchEvent = (event) => root.dispatch(event.type);
  popup.querySelectorAll = () => ["system", "light", "dark"].map((value) => {
    const option = document.createElement("div");
    option.id = option.dataset.value = value;
    return option;
  });
  const attempts = [];
  const select = installThemeCombobox(root);
  const controller = install(select, {
    read: async () => section("system", 4),
    replace: async (revision, theme) => {
      attempts.push([revision, theme]);
      return replacement(theme, revision + 1);
    },
  });
  const key = (key) => trigger.dispatch("keydown", { key });
  await controller.open();
  key("Enter"); key("ArrowDown"); key("Escape");
  assert.equal(popup.hidden, true);
  assert.deepEqual(attempts, []);
  key(" "); key("ArrowUp"); key("Enter");
  assert.deepEqual(attempts, [[4, "dark"]]);
  assert.equal(label.textContent, "System");
  assert.equal(trigger.disabled, true);
  await flushUntil(() => !trigger.disabled);
  assert.equal(label.textContent, "Dark");
}

assert.equal(
  document.documentElement.dataset.theme,
  "native-effective-theme",
  "the selector never competes with the native appearance envelope",
);
process.stdout.write("ok");
