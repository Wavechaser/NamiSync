// Reviewer probe (review-runner): unpinned status scenarios against the candidate presets.js.
import { pathToFileURL } from "node:url";
const T = "F:/GitHubRepositories/NamiSync/.claude/worktrees/m2-b12-b13-checkpoints-1350ee/tests/assets/";
const { assetModules } = await import(pathToFileURL(T + "asset_modules.mjs").href);
const { FakeDocument, FakeElement } = await import(pathToFileURL(T + "fake_dom.mjs").href);
globalThis.document = new FakeDocument();
globalThis.HTMLElement = FakeElement;
globalThis.Element = FakeElement;
FakeElement.prototype.click = function click() { if (!this.disabled) this.dispatch("click"); };
const calls = [];
globalThis.presetsProbe = { call(name, args) {
  let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; });
  calls.push({ name, args, resolve, reject }); return promise; } };
const modules = await assetModules(process.argv[2], {
  "icons.js": 'export function createIcon(document) { return document.createElement("svg"); }',
  "bridge.js": `
    export class BridgeTransportError extends Error {}
    export class BridgeCommandError extends Error { constructor(code, message) { super(message); this.code = code; } }
    const call = (name) => (...args) => globalThis.presetsProbe.call(name, args);
    export const readPresets = call("read"); export const probePresets = call("probe");
    export const applyPreset = call("apply"); export const saveSyncPreset = call("saveSync");
    export const saveInventoryPreset = call("saveInventory"); export const renamePreset = call("rename");
    export const deletePreset = call("delete"); export const recoverPresets = call("recover");`,
});
const bridge = await modules.load("bridge.js");
const flush = async () => { for (let i = 0; i < 30; i += 1) await Promise.resolve(); };
const take = (name) => { const i = calls.findIndex((c) => c.name === name); if (i < 0) throw new Error(`no ${name}: ${calls.map((c) => c.name)}`); return calls.splice(i, 1)[0]; };
const answer = async (name, value) => { take(name).resolve(value); await flush(); };
const byClass = (root, cls) => { if (root.classList?.contains(cls)) return root; for (const c of root.children ?? []) { const m = byClass(c, cls); if (m) return m; } return null; };
const allByClass = (root, cls, out = []) => { if (root.classList?.contains(cls)) out.push(root); for (const c of root.children ?? []) allByClass(c, cls, out); return out; };
const OPTIONS = Object.freeze({ filters: [], deletion_policy: "trash", trash_on_update: false,
  preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
  propagate_source_casing: false, verify_after_execute: false });
const slot = (d) => `slot-${d.repeat(32)}`;
const choice = (purpose, d, state = "resolved") => ({ purpose, state, choice_id: state === "resolved" ? slot(d) : null,
  continuation_id: null, display: null, location_id: null, candidates: [], detail: null });
const sync = (name) => ({ name, kind: "sync", source: "src", target: "dst", root: null });
const ready = (presets) => ({ state: "ready", presets });
const syncState = (name) => ({ name, source_state: "resolved", target_state: "resolved", root_state: null });
const changed = (disposition, name = null) => ({ disposition, reason: null, name, set_aside: null });
const results = [];
const report = (label, value) => results.push(`${label}: ${JSON.stringify(value)}`);
let n = 0;
async function fresh() { calls.length = 0; n += 1; return import(`${modules.url("presets.js")}?r=${n}`); }
const statusOf = (root) => byClass(root, "nami-presets__status").textContent;

// R1: guidance about unchecked folders, then the folder is checked. app.js's
// admitRow/validateLocation (blur/Enter in a location field) replace
// row.location without bumping form.revision.
{
  const m = await fresh();
  const card = m.createPresetsCard({ onApplyPreset() {}, onApplied() {} });
  const model = { revision: 7 };
  const a = { visible: true, editable: true, kind: "sync", model, source: choice("source", "1"), target: choice("target", "2", "offline"), options: OPTIONS };
  card.render(a);
  await answer("read", ready([]));
  byClass(card.element, "nami-presets__save-as").click();
  byClass(card.element, "nami-presets__name").value = "Trip";
  byClass(card.element, "nami-presets__name-save").click();
  report("R1 declined", statusOf(card.element));
  card.render({ ...a, target: choice("target", "2") });
  report("R1 after target re-checked to resolved (revision unchanged)", statusOf(card.element));
}

// R1b: "Folder choice expired" and then the folder re-checked (new slot, same revision).
{
  const m = await fresh();
  const card = m.createPresetsCard({ onApplyPreset() {}, onApplied() {} });
  const model = { revision: 3 };
  const a = { visible: true, editable: true, kind: "sync", model, source: choice("source", "1"), target: choice("target", "2"), options: OPTIONS };
  card.render(a);
  await answer("read", ready([]));
  byClass(card.element, "nami-presets__save-as").click();
  byClass(card.element, "nami-presets__name").value = "Trip";
  byClass(card.element, "nami-presets__name-save").click();
  take("saveSync").reject(new bridge.BridgeCommandError("slot_unavailable", "x"));
  await flush();
  await answer("read", ready([]));
  report("R1b expired", statusOf(card.element));
  card.render({ ...a, source: choice("source", "8"), target: choice("target", "9") });
  report("R1b after both re-checked (new slots, revision unchanged)", statusOf(card.element));
}

// R2: Settings rename refused name-taken, answered after a reopen.
{
  const m = await fresh();
  const section = globalThis.document.createElement("section");
  const view = m.installPresetsSettings(section);
  view.open();
  await answer("read", ready([sync("A"), sync("B")]));
  const row = (name) => allByClass(section, "nami-presets-settings__row").find((r) => byClass(r, "nami-presets__name-value").textContent === name);
  byClass(row("A"), "nami-presets-settings__rename").click();
  byClass(row("A"), "nami-presets-settings__name").value = "b";
  byClass(row("A"), "nami-presets-settings__save").click();
  const renaming = take("rename");
  view.open();
  await answer("read", ready([sync("A"), sync("B")]));
  renaming.resolve({ disposition: "refused", reason: "name-taken", name: null, set_aside: null });
  await flush();
  await answer("read", ready([sync("A"), sync("B")]));
  report("R2 status after late name-taken in the new visit", statusOf(section));
  report("R2 row A input still shown (rename mode)", !byClass(row("A"), "nami-presets-settings__name").hidden);
}

// R3: Settings rename answered after a reopen: focus effect in the new visit.
{
  const m = await fresh();
  const section = globalThis.document.createElement("section");
  globalThis.document.body?.append?.(section);
  const view = m.installPresetsSettings(section);
  view.open();
  await answer("read", ready([sync("A"), sync("C")]));
  const row = (name) => allByClass(section, "nami-presets-settings__row").find((r) => byClass(r, "nami-presets__name-value").textContent === name);
  byClass(row("A"), "nami-presets-settings__rename").click();
  byClass(row("A"), "nami-presets-settings__name").value = "Z";
  byClass(row("A"), "nami-presets-settings__save").click();
  const renaming = take("rename");
  view.open();
  await answer("read", ready([sync("A"), sync("C")]));
  byClass(row("C"), "nami-presets-settings__delete").focus();
  report("R3 focus before late answer", globalThis.document.activeElement === byClass(row("C"), "nami-presets-settings__delete"));
  renaming.resolve(changed("renamed", "Z"));
  await flush();
  await answer("read", ready([sync("C"), sync("Z")]));
  report("R3 status in new visit", statusOf(section));
  report("R3 focus moved to Z's Rename in the new visit", globalThis.document.activeElement === byClass(row("Z"), "nami-presets-settings__rename"));
}

// R4: a store listener throws during a change's re-read request: a save the
// desktop made is worded as an options refusal.
{
  const m = await fresh();
  const card = m.createPresetsCard({ onApplyPreset() {}, onApplied() {} });
  const a = { visible: true, editable: true, kind: "sync", model: { revision: 0 }, source: choice("source", "1"), target: choice("target", "2"), options: OPTIONS };
  card.render(a);
  await answer("read", ready([]));
  let armed = false;
  m.presetsStore().subscribe(() => { if (armed) { armed = false; throw new Error("listener bug"); } });
  byClass(card.element, "nami-presets__save-as").click();
  byClass(card.element, "nami-presets__name").value = "Trip";
  byClass(card.element, "nami-presets__name-save").click();
  armed = true;
  take("saveSync").resolve(changed("saved", "Trip"));
  await flush();
  report("R4 status after a desktop 'saved' and a listener throw", statusOf(card.element));
  report("R4 calls pending (re-read sent?)", calls.map((c) => c.name));
}

// R5: Settings progress line while an unrelated read (Refresh) lands mid-action.
{
  const m = await fresh();
  const section = globalThis.document.createElement("section");
  const view = m.installPresetsSettings(section);
  view.open();
  await answer("read", ready([sync("A"), sync("B")]));
  const row = (name) => allByClass(section, "nami-presets-settings__row").find((r) => byClass(r, "nami-presets__name-value").textContent === name);
  byClass(row("A"), "nami-presets-settings__delete").click();
  byClass(row("A"), "nami-presets-settings__confirm").click();
  const deleting = take("delete");
  report("R5 progress", statusOf(section));
  byClass(section, "nami-presets__refresh").click();
  await answer("read", ready([sync("A"), sync("B")]));
  report("R5 after Refresh's read lands while delete still runs", statusOf(section));
  deleting.resolve(changed("deleted"));
  await flush();
  await answer("read", ready([sync("B")]));
  report("R5 answer", statusOf(section));
}

// R6: Setup apply refused (not-found) after an edit of the form: silent.
{
  const m = await fresh();
  const card = m.createPresetsCard({ onApplyPreset() {}, onApplied() {} });
  const model = { revision: 0 };
  const a = { visible: true, editable: true, kind: "sync", model, source: choice("source", "1"), target: choice("target", "2"), options: OPTIONS };
  card.render(a);
  await answer("read", ready([sync("X")])); await answer("probe", ready([syncState("X")]));
  byClass(card.element, "nami-presets__select").click();
  model.revision += 1; card.render(a);
  await answer("apply", { disposition: "refused", reason: "not-found", preset: null, source: null, target: null, root: null, options: null });
  report("R6 status: refused after an edit", statusOf(card.element));
}
console.log(results.join("\n"));
