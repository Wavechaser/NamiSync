import assert from "node:assert/strict";
import { dirname } from "node:path";
import { assetModules } from "./asset_modules.mjs";

class ElementFake {
  constructor(tagName) {
    this.tagName = tagName;
    this.children = [];
    this.listeners = new Map();
    this.dataset = {};
    this.value = "";
    this.disabled = false;
    this.textContent = "";
  }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(name, value) { this[name] = value; }
  getAttribute(name) { return this[name]; }
  addEventListener(name, listener) { this.listeners.set(name, listener); }
  click() { if (!this.disabled) this.listeners.get("click")?.({}); }
  change(checked) {
    this.checked = checked;
    this.listeners.get("change")?.({});
  }
}
globalThis.Element = globalThis.HTMLElement = ElementFake;
globalThis.document = { createElement: (name) => new ElementFake(name) };
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};
const reads = [], saves = [];
class BridgeTransportError extends Error {}
globalThis.settingsProbe = {
  BridgeTransportError,
  read() { const value = deferred(); reads.push(value); return value.promise; },
  commit(patch, onDelayed) {
    const value = { ...deferred(), patch, onDelayed };
    saves.push(value);
    return value.promise;
  },
};
const graph = await assetModules(dirname(process.argv[2]), {
  "bridge.js": `
    export const BridgeTransportError = globalThis.settingsProbe.BridgeTransportError;
    export const readSetupDefaults = () => globalThis.settingsProbe.read();
    export const readNotifications = () => globalThis.settingsProbe.read();
    export const saveNotifications = (...args) => globalThis.settingsProbe.commit(...args);
    export const commitSetupDefaults = (...args) => globalThis.settingsProbe.commit(...args);`,
});
const { installSetupDefaults, installNotifications } = await graph.load("settings.js");
const { createSettingsCommands, createNotificationCommands } = await graph.load("settings_commands.js");
const flush = async () => { for (let count = 0; count < 5; count += 1) await Promise.resolve(); };
const options = (patch = {}) => ({ filters: [], deletion_policy: "trash", trash_on_update: true,
  preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
  propagate_source_casing: false, verify_after_execute: false, ...patch });
const elements = Object.fromEntries(["controls", "status", "save", "refresh"].map((name) =>
  [`#setup-defaults-${name}`, new ElementFake(name === "save" || name === "refresh" ? "button" : "div")]));
const root = { querySelector: (selector) => elements[selector] };
const panel = installSetupDefaults(root, createSettingsCommands);
const walk = (element) => [element, ...element.children.flatMap(walk)];
const controls = elements["#setup-defaults-controls"];
const find = (predicate) => walk(controls).find(predicate);
const verify = find((value) => value.dataset.defaultOption === "verify_after_execute");
const ads = find((value) => value.dataset.defaultOption === "preserve_ads");
const save = elements["#setup-defaults-save"];
const refresh = elements["#setup-defaults-refresh"];
const status = elements["#setup-defaults-status"];
const filter = find((value) => value.id === "defaults-filter");
const add = find((value) => value.textContent === "Add filter");
assert.ok(save.disabled && verify.disabled && ads.disabled);
const initial = panel.open();
void panel.open();
assert.equal(reads.length, 1, "concurrent navigation shares the active read");
reads[0].resolve(options({ filters: ["line\nbreak", "literal\\*.txt"] }));
await initial;
assert.ok(!verify.disabled && ads.disabled && save.disabled);
const shownFilters = () => find((value) => value.className === "nami-settings__filter-list").children
  .map((value) => value.children[0].textContent);
assert.deepEqual(shownFilters(), ["line⟦U+000A⟧break", "literal\\*.txt"]);

verify.change(true);
assert.equal(status.textContent, "Unsaved changes.");
const reopen = panel.open();
verify.change(false); // A stale event cannot edit while the read owns the controls.
reads[1].resolve(options({ filters: ["server-only"] }));
await reopen;
assert.ok(verify.checked, "navigation retains unsaved fields");
save.click();
save.click();
void panel.open();
assert.equal(reads.length, 2);
assert.equal(saves.length, 1);
assert.deepEqual(saves[0].patch, { verify_after_execute: true }, "clean canonical fields are not committed");
assert.ok(verify.disabled && save.disabled);
saves[0].onDelayed({ state: "pending", check: null });
assert.match(status.textContent, /Waiting for confirmation/);
verify.change(false);
saves[0].resolve(options({ filters: ["server-only"], verify_after_execute: true }));
await flush();
assert.ok(verify.checked && !verify.disabled && save.disabled && ads.disabled);
saves[0].onDelayed({ state: "pending", check: null });
assert.match(status.textContent, /^Defaults saved/, "retired delayed feedback cannot overwrite confirmation");

filter.value = "raw\\pattern\tvalue";
add.click();
save.click();
assert.deepEqual(saves[1].patch, { filters: ["server-only", "raw\\pattern\tvalue"] });
saves[1].reject(new BridgeTransportError("lost completion"));
await flush();
assert.ok(refresh.hidden === false && verify.disabled && save.disabled);
assert.equal(saves.length, 2, "unknown completion is never replayed");
refresh.click();
assert.equal(reads.length, 3);
reads[2].resolve(options({ filters: ["server-only"], verify_after_execute: true }));
await flush();
assert.ok(!verify.disabled && !save.disabled);
assert.match(status.textContent, /earlier save outcome could not be confirmed/);
save.click();
assert.deepEqual(saves[2].patch, { filters: ["server-only", "raw\\pattern\tvalue"] });
saves[2].reject(new TypeError("invalid filter"));
await flush();
assert.ok(!verify.disabled && !save.disabled && refresh.hidden);
assert.match(status.textContent, /not saved/);

const failedRead = panel.open();
reads[3].reject(new BridgeTransportError("read failed"));
await failedRead;
assert.ok(verify.disabled && !refresh.hidden);
refresh.click();
reads[4].resolve(options({ filters: ["server-only"], verify_after_execute: true }));
await flush();
assert.ok(!verify.disabled && !save.disabled);
assert.equal(status.textContent, "Unsaved changes.");
assert.equal(saves.length, 3);

async function readDefaults(filters) {
  const opened = panel.open();
  reads.at(-1).resolve(options({ filters }));
  await opened;
}

// A read matching the draft clears its patch. Subsequent clean reads must
// leave Add and Remove independent of the server's list.
await readDefaults(["server-only", "raw\\pattern\tvalue"]);
assert.ok(save.disabled);
for (const action of ["Add", "Remove"]) {
  await readDefaults(["first", "second"]);
  assert.ok(save.disabled);
  if (action === "Add") {
    filter.value = " extra ";
    add.click();
  } else {
    find((value) => value.textContent === "Remove").click();
  }
  assert.equal(save.disabled, false, `${action} after a clean read enables Save`);
  await readDefaults(["remote"]);
  const expected = action === "Add" ? ["first", "second", " extra "] : ["second"];
  assert.deepEqual(shownFilters(), expected, `${action} survives reopening`);
  const before = saves.length;
  save.click();
  assert.equal(saves.length, before + 1);
  assert.deepEqual(saves.at(-1).patch, { filters: expected });
  saves.at(-1).resolve(options({ filters: expected }));
  await flush();
  assert.ok(save.disabled);
}
const notificationControls = ["enabled", "kinds", "status", "actions", "refresh", "repair"]
  .map(name => elements[`#notifications-${name}`] = new ElementFake(name));
const [toggle, kinds, notice, actions, retry, repair] = notificationControls;
const notifications = installNotifications(root, createNotificationCommands);
const choices = kinds.children.map(label => label.children[0]);
const selected = () => choices.filter(input => input.checked).map(input => input.value);
const initialKinds = ["sync-execution", "baseline", "verify", "rebaseline"];
const off = { enabled: false, kinds: initialKinds, issue: null };
const on = { ...off, enabled: true };
const load = notifications.open();
assert.ok(toggle.disabled && kinds.hidden);
reads.at(-1).resolve(off);
await load;
assert.ok(!toggle.disabled && !toggle.checked && kinds.hidden);
assert.deepEqual(choices.map(input => input.value),
  [...initialKinds, "sync-plan", "inventory", "comparison", "storage", "sync-verify-started"]);
toggle.change(true);
const enabling = saves.at(-1);
assert.deepEqual(enabling.patch, {enabled: true});
const beforeReopen = reads.length;
await notifications.open();
assert.equal(reads.length, beforeReopen, "reopening cannot replace a pending save");
let prevented = false;
toggle.listeners.get("click")({preventDefault() { prevented = true; }});
assert.ok(prevented);
enabling.onDelayed();
assert.match(notice.textContent, /Waiting/);
enabling.resolve(on);
await flush();
enabling.onDelayed();
assert.ok(notice.hidden && !kinds.hidden && toggle.checked);
assert.deepEqual(selected(), initialKinds);
choices.at(-1).change(true);
assert.deepEqual(saves.at(-1).patch, {kinds: [...initialKinds, "sync-verify-started"]});
saves.at(-1).resolve({...on, issue: "save"});
await flush();
assert.match(notice.textContent, /not saved/);
assert.deepEqual(selected(), initialKinds, "use the readback after failed changes");
toggle.change(false);
saves.at(-1).reject(new BridgeTransportError());
await flush();
assert.ok(toggle.disabled && !actions.hidden);
assert.match(notice.textContent, /could not be confirmed/);
const beforeRetry = saves.length;
retry.click();
reads.at(-1).resolve({...off, issue: "registration"});
await flush();
assert.ok(toggle.disabled && kinds.hidden && !actions.hidden);
assert.match(notice.textContent, /registration/);
retry.click();
reads.at(-1).resolve({...on, issue: "selection"});
await flush();
assert.equal(saves.length, beforeRetry, "refresh never replays the save");
assert.ok(!toggle.disabled && toggle.checked && !kinds.hidden && !repair.hidden);
toggle.change(false);
assert.deepEqual(saves.at(-1).patch, {enabled: false});
saves.at(-1).resolve({...off, issue: "selection"});
await flush();
assert.ok(toggle.disabled && !kinds.hidden && !repair.hidden, "repair remains available while off");
repair.click();
assert.deepEqual(saves.at(-1).patch, {kinds: initialKinds});
saves.at(-1).resolve({...off, issue: "selection"});
await flush();
assert.match(notice.textContent, /could not be confirmed/);
assert.ok(!repair.hidden && !actions.hidden, "a failed repair can be retried");
repair.click();
saves.at(-1).resolve(off);
await flush();
assert.ok(!toggle.disabled && !toggle.checked && kinds.hidden && actions.hidden);
toggle.change(true);
saves.at(-1).resolve({...on, kinds: ["inventory"]});
await flush();
assert.deepEqual(selected(), ["inventory"]);
choices.find(input => input.value === "inventory").change(false);
assert.deepEqual(saves.at(-1).patch, {kinds: []});
saves.at(-1).resolve({...on, kinds: []});
await flush();
assert.match(notice.textContent, /Choose when/);
assert.ok(toggle.checked && !kinds.hidden);
console.log("ok");
