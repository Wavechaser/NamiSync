// Shows what each uncaught seeded edit (mutate.py F1, F2, F3, F7) does to the user.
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
const flush = async () => { for (let i = 0; i < 30; i += 1) await Promise.resolve(); };
const take = (name) => { const i = calls.findIndex((c) => c.name === name); if (i < 0) throw new Error(`no ${name}: ${calls.map((c) => c.name)}`); return calls.splice(i, 1)[0]; };
const answer = async (name, value) => { take(name).resolve(value); await flush(); };
const byClass = (root, cls) => { if (root.classList?.contains(cls)) return root; for (const c of root.children ?? []) { const m = byClass(c, cls); if (m) return m; } return null; };
const all = (root, pred, out = []) => { if (pred(root)) out.push(root); for (const c of root.children ?? []) all(c, pred, out); return out; };
const allByClass = (root, cls) => all(root, (e) => e.classList?.contains(cls));
const OPTIONS = Object.freeze({ filters: [], deletion_policy: "trash", trash_on_update: false,
  preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
  propagate_source_casing: false, verify_after_execute: false });
const slot = (d) => `slot-${d.repeat(32)}`;
const choice = (purpose, d) => ({ purpose, state: "resolved", choice_id: slot(d), continuation_id: null, display: null, location_id: null, candidates: [], detail: null });
const sync = (name) => ({ name, kind: "sync", source: "src", target: "dst", root: null });
const ready = (presets) => ({ state: "ready", presets });
const m = await import(modules.url("presets.js"));
const which = process.argv[3];
const out = [];
const text = (el) => el?.textContent ?? null;
if (which === "F1") {
  const card = m.createPresetsCard({ onApplyPreset() {}, onApplied() {} });
  const a = { visible: true, editable: true, kind: "sync", model: { revision: 0 }, source: choice("source", "1"), target: choice("target", "2"), options: OPTIONS };
  card.render(a);
  await answer("read", ready([sync("Home")]));
  await answer("probe", ready([{ name: "Home", source_state: "resolved", target_state: "resolved", root_state: null }]));
  byClass(card.element, "nami-presets__save-as").click();
  byClass(card.element, "nami-presets__name").value = "home";
  byClass(card.element, "nami-presets__name-save").click();
  const saving = take("saveSync");
  card.render({ ...a, model: { revision: 0 } });   // task B
  saving.resolve({ disposition: "refused", reason: "name-taken", name: null, set_aside: null });
  await flush();
  const hint = all(card.element, (e) => e.getAttribute?.("aria-live") === "polite")[0];
  out.push(`F1 task B: runner line=${JSON.stringify(text(byClass(card.element, "nami-presets__status")))} hint=${JSON.stringify(text(hint))} nameRow hidden=${byClass(card.element, "nami-presets__name-row").hidden}`);
} else if (which === "F2") {
  const section = globalThis.document.createElement("section");
  const view = m.installPresetsSettings(section);
  view.open();
  await answer("read", ready([sync("A"), sync("B")]));
  const row = (name) => allByClass(section, "nami-presets-settings__row").find((r) => byClass(r, "nami-presets__name-value").textContent === name);
  byClass(row("A"), "nami-presets-settings__delete").click();
  byClass(row("A"), "nami-presets-settings__confirm").click();
  const deleting = take("delete");
  view.open();
  deleting.resolve({ disposition: "deleted", reason: null, name: null, set_aside: null });
  await flush();
  await answer("read", ready([sync("B")]));
  const note = all(section, (e) => e.getAttribute?.("role") === "alert")[0];
  out.push(`F2 next visit: runner line=${JSON.stringify(text(byClass(section, "nami-presets__status")))} alert=${JSON.stringify(text(note))}`);
} else if (which === "F3") {
  const card = m.createPresetsCard({ onApplyPreset() {}, onApplied() {} });
  card.render({ visible: true, editable: true, kind: "sync", model: { revision: 0 }, source: choice("source", "1"), target: choice("target", "2"), options: OPTIONS });
  await answer("read", ready([]));
  byClass(card.element, "nami-presets__save-as").click();
  byClass(card.element, "nami-presets__name").value = "   ";
  byClass(card.element, "nami-presets__name-save").click();
  await flush();
  out.push(`F3 empty name: ${JSON.stringify(text(byClass(card.element, "nami-presets__status")))}`);
} else if (which === "F7") {
  const host = globalThis.document.createElement("div");
  const quick = m.createQuickSave(host);
  void quick("Q", slot("1"), slot("2"), OPTIONS);
  take("saveSync").resolve({ disposition: "saved", reason: null, name: "Q", set_aside: null });
  await flush();
  out.push(`F7 after save: ${JSON.stringify(text(host.children[0]))}`);
  await answer("read", ready([sync("Q")]));
  await answer("probe", ready([{ name: "Q", source_state: "resolved", target_state: "resolved", root_state: null }]));
  out.push(`F7 after its re-read (any task/form change has no effect): ${JSON.stringify(text(host.children[0]))}`);
}
console.log(out.join("\n"));
