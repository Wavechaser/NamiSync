// Presets store and Setup card (M2-B13b) against a bridge whose every call
// the probe answers: coalesced refresh, listing states, availability, apply,
// save wording, reconciliation after uncertainty and recovery.
import assert from "node:assert/strict";
import { assetModules } from "./asset_modules.mjs";
import { FakeDocument, FakeElement } from "./fake_dom.mjs";

globalThis.document = new FakeDocument();
globalThis.HTMLElement = FakeElement;
globalThis.Element = FakeElement;
FakeElement.prototype.click = function click() { if (!this.disabled) this.dispatch("click"); };

const calls = [];
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
};
globalThis.presetsProbe = {
  call(name, args) {
    const answer = deferred();
    calls.push({ name, args, ...answer });
    return answer.promise;
  },
};
const modules = await assetModules(process.argv[2], {
  "icons.js": 'export function createIcon(document, name) { const icon = document.createElement("svg"); icon.dataset.icon = name; return icon; }',
  "bridge.js": `
    export class BridgeTransportError extends Error {}
    export class BridgeCommandError extends Error { constructor(code, message) { super(message); this.code = code; } }
    const call = (name) => (...args) => globalThis.presetsProbe.call(name, args);
    export const readPresets = call("read");
    export const probePresets = call("probe");
    export const applyPreset = call("apply");
    export const saveSyncPreset = call("saveSync");
    export const saveInventoryPreset = call("saveInventory");
    export const recoverPresets = call("recover");`,
});
const { BridgeCommandError, BridgeTransportError } = await modules.load("bridge.js");
const { createPresetsStore } = await modules.load("presets.js");

const flush = async () => { for (let count = 0; count < 20; count += 1) await Promise.resolve(); };
const names = () => calls.map((item) => item.name);
function take(name) {
  const index = calls.findIndex((item) => item.name === name);
  assert.notEqual(index, -1, `expected a ${name} call, saw ${JSON.stringify(names())}`);
  return calls.splice(index, 1)[0];
}
async function answer(name, value) {
  const call = take(name);
  call.resolve(value);
  await flush();
  return call;
}
function byClass(root, className) {
  if (root.classList?.contains(className)) return root;
  for (const child of root.children ?? []) {
    const match = byClass(child, className);
    if (match) return match;
  }
  return null;
}
function allByClass(root, className, values = []) {
  if (root.classList?.contains(className)) values.push(root);
  for (const child of root.children ?? []) allByClass(child, className, values);
  return values;
}

const OPTIONS = Object.freeze({
  filters: [], deletion_policy: "trash", trash_on_update: false,
  preservation: { preserve_ads: false, preserve_created: true, preserve_acl: false },
  propagate_source_casing: false, verify_after_execute: false,
});
const slot = (digit) => `slot-${digit.repeat(32)}`;
const choice = (purpose, digit, state = "resolved") => ({
  purpose, state, choice_id: state === "resolved" ? slot(digit) : null, continuation_id: null,
  display: null, location_id: null, candidates: [], detail: null,
});
const sync = (name, source = "src", target = "dst") => ({ name, kind: "sync", source, target, root: null });
const inventory = (name, root = "root") => ({ name, kind: "inventory", source: null, target: null, root });
const syncState = (name, source_state, target_state) => ({ name, source_state, target_state, root_state: null });
const rootState = (name, root_state) => ({ name, source_state: null, target_state: null, root_state });
const ready = (presets) => ({ state: "ready", presets });
const applied = (preset, source, target) => ({
  disposition: "applied", reason: null, preset, source, target, root: null, options: OPTIONS,
});
const refused = (reason) => ({ disposition: "refused", reason, name: null, set_aside: null });

let caseNumber = 0;
// A fresh module per card, so each starts from its own presets store.
async function card(patch = {}) {
  calls.length = 0;
  caseNumber += 1;
  const { createPresetsCard } = await import(`${modules.url("presets.js")}?case=${caseNumber}`);
  const appliedEvents = [];
  const expanded = [];
  const view = createPresetsCard({
    onApplyPreset: (value) => appliedEvents.push(value),
    onApplied: (value) => expanded.push(value),
  });
  const context = {
    visible: true, editable: true, kind: "sync", model: { revision: 0 },
    source: choice("source", "1"), target: choice("target", "2"), options: OPTIONS, ...patch,
  };
  view.render(context);
  const element = view.element;
  const part = (name) => byClass(element, `nami-presets__${name}`);
  return {
    view, context, element, part, applied: appliedEvents, expanded,
    status: () => part("status").textContent,
    state: () => part("state").textContent,
    rows: () => allByClass(element, "nami-presets__row"),
  };
}
const rowName = (row) => byClass(row, "nami-presets__name-value").textContent;
const labels = (row) => allByClass(row, "nami-setup__availability").map((item) => item.children[1].textContent);
const folders = (row) => allByClass(row, "nami-presets__path").map((item) => item.textContent);

const cases = {
  // Refreshes asked for while one runs coalesce into one more run, and the
  // older run's answer never replaces the newer one's.
  async "store-coalescing"() {
    calls.length = 0;
    const store = createPresetsStore();
    let notified = 0;
    store.subscribe(() => { notified += 1; });
    store.refresh();
    store.refresh();
    store.refresh();
    assert.deepEqual(names(), ["read"], "one read runs at a time");
    assert.equal(store.listing, "reading");
    await answer("read", ready([sync("Old")]));
    assert.deepEqual(store.presets, [], "a superseded read is dropped");
    assert.deepEqual(names(), ["read"], "the coalesced refreshes run once more");
    await answer("read", ready([sync("New")]));
    assert.deepEqual(store.presets.map((item) => item.name), ["New"]);
    assert.deepEqual(store.locationsOf(store.presets[0]).map((item) => item.availability), ["checking", "checking"]);
    store.refresh();
    await answer("probe", ready([syncState("New", "resolved", "resolved")]));
    assert.deepEqual(store.locationsOf(store.presets[0]).map((item) => item.availability), ["checking", "checking"],
      "a superseded probe's states are not shown");
    assert.deepEqual(names(), ["read"], "a superseded probe is dropped and the refresh reads again");
    await answer("read", ready([sync("New")]));
    await answer("probe", ready([syncState("New", "resolved", "offline")]));
    assert.deepEqual(store.locationsOf(store.presets[0]).map((item) => item.availability), ["online", "offline"]);
    assert.deepEqual(calls, []);
    assert.ok(notified > 0);
    store.refresh();
    take("read").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(store.listing, "unavailable");
    assert.deepEqual(store.presets, []);

    // A card may show its own store, and stops painting once disposed.
    const { createPresetsCard } = await modules.load("presets.js");
    const own = createPresetsStore();
    const shown = createPresetsCard({ onApplyPreset() {}, onApplied() {}, store: own });
    shown.render({ visible: true, editable: true, kind: "sync", model: { revision: 0 },
      source: null, target: null, options: OPTIONS });
    await answer("read", ready([sync("Own")]));
    await answer("probe", ready([syncState("Own", "resolved", "resolved")]));
    const shownNames = () => allByClass(shown.element, "nami-presets__row").map(rowName);
    assert.deepEqual(shownNames(), ["Own"], "the injected store fills the card");
    shown.dispose();
    own.refresh();
    await answer("read", ready([sync("Other")]));
    await answer("probe", ready([syncState("Other", "resolved", "resolved")]));
    assert.deepEqual(shownNames(), ["Own"], "a disposed card no longer paints");
  },

  async "listing-states"() {
    let view = await card();
    await answer("read", ready([inventory("Only inventory")]));
    assert.equal(view.state(), "No Sync presets yet. Set folders and options, then Save as preset.");
    assert.equal(view.part("viewport").hidden, true);
    view.view.render({ ...view.context, kind: "inventory", target: null });
    assert.equal(view.rows().length, 1, "the other kind's presets show under their own type");
    view = await card({ kind: "inventory", target: null });
    await answer("read", ready([]));
    assert.deepEqual(calls, [], "an empty list is not probed");
    assert.equal(view.state(), "No Integrity presets yet. Set a root folder, then Save as preset.");

    view = await card();
    await answer("read", { state: "damaged", presets: [] });
    assert.equal(view.state(), "Saved presets could not be read. Recent pairs and Create still work. "
      + "Set the damaged file aside to start a new list; it is kept, not deleted.");
    assert.equal(view.part("recover").hidden, false);
    assert.equal(view.part("save-as").disabled, true);
    view.part("recover").focus();
    view.part("recover").click();
    const recovery = take("recover");
    assert.equal(view.part("recover").disabled, false, "the pressed button keeps focus while it runs");
    assert.equal(globalThis.document.activeElement, view.part("recover"));
    view.part("recover").click();
    assert.deepEqual(names(), [], "a running recovery is not sent twice");
    recovery.resolve({ disposition: "set-aside", reason: null, name: null,
      set_aside: "presets.json.damaged-20261215T000000Z" });
    await flush();
    assert.equal(view.status(), "Kept as presets.json.damaged-20261215T000000Z. The list starts empty.");
    await answer("read", ready([]));
    assert.equal(view.part("recover").hidden, true);
    assert.equal(view.part("save-as").disabled, false);
    assert.equal(globalThis.document.activeElement, view.part("save-as"),
      "the hidden recovery button hands focus to Save as preset");

    // A listing that turns damaged or newer hides the name row and disables
    // Save as preset: focus moves to Refresh rather than into nothing.
    for (const state of ["damaged", "newer-version"]) {
      for (const focus of ["name", "save-as"]) {
        view = await card();
        await answer("read", ready([]));
        view.part("save-as").click();
        view.part(focus).focus();
        view.part("refresh").click();
        await answer("read", { state, presets: [] });
        assert.equal(view.part("name-row").hidden, true, `${state}: the name row closes`);
        assert.equal(globalThis.document.activeElement, view.part("refresh"), `${state}: focus moves from ${focus} to Refresh`);
      }
    }

    view = await card({ kind: "inventory", target: null });
    await answer("read", { state: "damaged", presets: [] });
    assert.equal(view.state(), "Saved presets could not be read. Create still works. "
      + "Set the damaged file aside to start a new list; it is kept, not deleted.", "Integrity has no Recent pairs");

    view = await card();
    await answer("read", { state: "newer-version", presets: [] });
    assert.equal(view.state(), "Saved by a newer NamiSync; left untouched.");
    assert.equal(view.part("recover").hidden, true, "a newer file offers no recovery");
    assert.equal(view.part("save-as").disabled, true, "a newer file is not saved to");

    view = await card();
    take("read").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(view.state(), "Presets are unavailable. Use Refresh to try again.");
    view.part("refresh").click();
    await answer("read", ready([sync("Back")]));
    assert.deepEqual(view.rows().map(rowName), ["Back"]);
    assert.equal(view.state(), "");
  },

  async "rows-and-availability"() {
    const view = await card();
    await answer("read", ready([sync("Mark\u202Ed", "dir\u202E\u200B", ""), inventory("Inv"), sync("Ambiguous"),
      sync("Missing"), sync("Mixed")]));
    const [marked, ambiguous, missing, mixed] = view.rows();
    assert.deepEqual(view.rows().map(rowName), ["Mark⟦U+202E⟧d", "Ambiguous", "Missing", "Mixed"],
      "only this type's presets, names marked");
    assert.deepEqual(folders(marked), ["Source: dir⟦U+202E⟧⟦U+200B⟧", "Target: (volume root)"]);
    assert.deepEqual(allByClass(marked, "nami-presets__path").map((item) => item.title),
      ["dir⟦U+202E⟧⟦U+200B⟧", "(volume root)"], "path tooltips are marked");
    assert.equal(byClass(marked, "nami-presets__select").ariaLabel, "Apply preset Mark⟦U+202E⟧d");
    assert.equal(byClass(marked, "nami-presets__select").title, "Mark⟦U+202E⟧d");
    assert.deepEqual(labels(marked), ["Checking…", "Checking…"]);
    assert.equal(byClass(marked, "nami-presets__select").ariaDisabled, "true");
    byClass(marked, "nami-presets__select").click();
    assert.deepEqual(names(), ["probe"], "a checking row applies nothing");
    await answer("probe", ready([syncState("Mark\u202Ed", "resolved", "resolved"), rootState("Inv", "resolved"),
      syncState("Ambiguous", "resolved", "ambiguous"), syncState("Missing", "missing", "resolved"),
      rootState("Mixed", "resolved")]));
    assert.deepEqual(labels(missing), ["Offline", "Online"], "a missing folder reads Offline");
    assert.equal(missing.title, "Source: This folder no longer exists.");
    assert.deepEqual(labels(mixed), ["Could not check", "Could not check"], "a probe of another kind is not trusted");
    assert.deepEqual(labels(marked), ["Online", "Online"]);
    assert.equal(byClass(marked, "nami-presets__select").disabled, false);
    assert.equal(marked.title, "");
    assert.deepEqual(labels(ambiguous), ["Online", "Unavailable"]);
    assert.equal(byClass(ambiguous, "nami-presets__select").disabled, true, "only an all-Online row selects");
    assert.equal(ambiguous.title, "Target: This volume is mounted more than once.");
    view.part("refresh").click();
    await answer("read", ready([sync("Ambiguous")]));
    take("probe").reject(new BridgeTransportError("lost"));
    await flush();
    assert.deepEqual(labels(view.rows()[0]), ["Could not check", "Could not check"]);
    assert.equal(byClass(view.rows()[0], "nami-presets__select").disabled, true);
    view.view.render({ ...view.context, editable: false });
    assert.deepEqual(calls, [], "a render of the same Setup reads nothing");
    assert.equal(view.part("refresh").disabled, true);
    view.view.render({ ...view.context, model: {} });
    assert.deepEqual(names(), ["read"], "a new Setup model reads again");
  },

  async "apply"() {
    const view = await card();
    await answer("read", ready([sync("Home"), sync("Gone")]));
    await answer("probe", ready([syncState("Home", "resolved", "resolved"), syncState("Gone", "resolved", "resolved")]));
    const [home, gone] = view.rows();
    home.dispatch("click", { target: byClass(home, "nami-presets__folders") });
    const request = take("apply");
    assert.equal(request.args[0], "Home");
    byClass(home, "nami-presets__select").click();
    byClass(gone, "nami-presets__select").click();
    assert.deepEqual(names(), [], "a running apply is not sent twice");
    const application = applied(sync("Home"), choice("source", "3"), choice("target", "4"));
    request.resolve(application);
    await flush();
    assert.deepEqual(view.applied, [application]);
    assert.deepEqual(view.expanded, [application]);
    assert.equal(view.status(), "Applied 'Home'. Folders and all options were replaced.");
    assert.deepEqual(calls, [], "applying changes no presets, so nothing is read");

    byClass(gone, "nami-presets__select").click();
    await answer("apply", applied(sync("Gone"), choice("source", "3"), choice("target", "4", "missing")));
    assert.equal(view.applied.length, 1, "a location that is not resolved applies nothing");
    assert.equal(view.status(), "'Gone' was not applied: its target folder is missing.");
    assert.deepEqual(names(), ["read"], "and the list is checked again");
    await answer("read", ready([sync("Home"), sync("Gone")]));
    await answer("probe", ready([syncState("Home", "resolved", "resolved"), syncState("Gone", "resolved", "offline")]));

    byClass(home, "nami-presets__select").click();
    await answer("apply", { disposition: "refused", reason: "not-found", preset: null,
      source: null, target: null, root: null, options: null });
    assert.equal(view.status(), "'Home' was not applied: it no longer exists.");
    assert.equal(view.applied.length, 1);
    await answer("read", ready([sync("Home")]));
    await answer("probe", ready([syncState("Home", "resolved", "resolved")]));

    byClass(home, "nami-presets__select").click();
    const late = take("apply");
    view.view.render({ ...view.context, model: {} });
    late.resolve(application);
    await flush();
    assert.equal(view.applied.length, 1, "an answer for a replaced Setup applies nothing");
    assert.equal(view.status(), "'Home' was not applied: Setup changed meanwhile.");
    const settle = async (presets, states) => {
      await answer("read", ready(presets));
      await answer("probe", ready(states));
    };
    await settle([sync("Home")], [syncState("Home", "resolved", "resolved")]);

    // app.js edits one form per task in place and bumps its revision: an edit
    // between the click and the answer applies nothing.
    const model = { revision: 4, options: structuredClone(OPTIONS) };
    const edited = { ...view.context, model };
    view.view.render(edited);
    await settle([sync("Home")], [syncState("Home", "resolved", "resolved")]);
    byClass(view.rows()[0], "nami-presets__select").click();
    const inFlight = take("apply");
    model.options.verify_after_execute = true;
    model.revision += 1;
    view.view.render(edited);
    inFlight.resolve(application);
    await flush();
    assert.equal(view.applied.length, 1, "an in-place Setup edit in flight applies nothing");
    assert.equal(view.status(), "'Home' was not applied: Setup changed meanwhile.");

    // The answer must be the clicked preset's own.
    byClass(view.rows()[0], "nami-presets__select").click();
    await answer("apply", applied({ ...sync("HOME"), source: "elsewhere" }, choice("source", "3"), choice("target", "4")));
    assert.equal(view.applied.length, 1, "another preset's answer applies nothing");
    assert.equal(view.status(), "'Home' was not applied: presets changed meanwhile.");
    await settle([sync("Home")], [syncState("Home", "resolved", "resolved")]);

    byClass(view.rows()[0], "nami-presets__select").click();
    await answer("apply", { disposition: "refused", reason: "newer-version", preset: null,
      source: null, target: null, root: null, options: null });
    assert.equal(view.status(), "'Home' was not applied. Saved by a newer NamiSync; left untouched.");

    const root = await card({ kind: "inventory", source: choice("inventory", "5"), target: null });
    await answer("read", ready([inventory("Archive")]));
    await answer("probe", ready([rootState("Archive", "resolved")]));
    byClass(root.rows()[0], "nami-presets__select").click();
    const rootApplication = { disposition: "applied", reason: null, preset: inventory("Archive"),
      source: null, target: null, root: choice("inventory", "6"), options: null };
    await answer("apply", rootApplication);
    assert.deepEqual(root.applied, [rootApplication]);
    assert.equal(root.status(), "Applied 'Archive'. The root folder was replaced.", "Integrity names no options");
  },

  async "save"() {
    const view = await card();
    await answer("read", ready([]));
    const saveAs = view.part("save-as");
    const input = view.part("name");
    saveAs.click();
    assert.equal(view.part("name-row").hidden, false);
    assert.equal(saveAs.ariaExpanded, "true");
    assert.equal(globalThis.document.activeElement, input);
    input.dispatch("keydown", { key: "Escape" });
    assert.equal(view.part("name-row").hidden, true, "Escape closes the name row");
    assert.equal(globalThis.document.activeElement, saveAs);

    // One save at a time; the status marks the name it quotes.
    saveAs.click();
    input.value = "Mark‮d";
    input.dispatch("keydown", { key: "Enter" });
    assert.equal(view.status(), "Saving 'Mark⟦U+202E⟧d'…");
    input.dispatch("keydown", { key: "Enter" });
    view.part("name-save").click();
    const first = take("saveSync");
    assert.deepEqual(names(), [], "a running save is not sent twice");
    first.resolve(refused("name-taken"));
    await flush();
    await answer("read", ready([]));
    assert.equal(view.status(),
      "A preset named 'Mark⟦U+202E⟧d' exists. Choose another name, or rename or delete it in Settings.");

    const submit = async (name, outcome) => {
      if (view.part("name-row").hidden) saveAs.click();
      input.value = name;
      input.dispatch("keydown", { key: "Enter" });
      const request = take("saveSync");
      if (outcome instanceof Error) request.reject(outcome);
      else request.resolve(outcome);
      await flush();
      await answer("read", ready([]));
      return request;
    };
    const request = await submit("  Home  ", refused("name-taken"));
    assert.deepEqual(request.args.slice(0, 4), ["Home", slot("1"), slot("2"), OPTIONS], "a trimmed name and the Setup choices");
    assert.equal(view.status(), "A preset named 'Home' exists. Choose another name, or rename or delete it in Settings.");
    assert.equal(view.part("name-row").hidden, false, "a refused name stays editable");
    const wording = {
      limit: "At most 32 presets. Delete one in Settings.",
      "name-invalid": "Use 1 to 64 characters, without control characters.",
      "location-unavailable": "A folder is no longer available. Check Source and Target in Setup.",
      "locations-overlap": "Source and Target overlap. Choose folders that do not contain each other in Setup.",
      "options-invalid": "These options cannot be saved. Check the exclude filters in Setup.",
    };
    for (const [reason, text] of Object.entries(wording)) {
      await submit("Home", refused(reason));
      assert.equal(view.status(), text, reason);
    }
    await submit("Home", new BridgeCommandError("slot_unavailable", "expired"));
    assert.equal(view.status(), "Folder choice expired; reselect folders.");
    // An uncertain save is reconciled by reading the list again (submit takes that read).
    await submit("Home", new BridgeTransportError("lost"));
    assert.equal(view.status(), "Could not confirm; the list shows what is saved.");
    await submit("Home", { disposition: "saved", reason: null, name: "Home", set_aside: null });
    assert.equal(view.status(), "Saved 'Home'.");
    assert.equal(view.part("name-row").hidden, true);
    assert.equal(globalThis.document.activeElement, saveAs);

    view.view.render({ ...view.context, target: choice("target", "2", "ambiguous") });
    saveAs.click();
    input.value = "Home";
    view.part("name-save").click();
    assert.equal(view.status(), "Choose and check both folders first.");
    assert.deepEqual(calls, [], "unresolved folders send nothing");
    view.view.render({ ...view.context, source: choice("target", "1") });
    view.part("name-save").click();
    assert.equal(view.status(), "Choose and check both folders first.");
    assert.deepEqual(calls, [], "a choice made for another purpose sends nothing");

    const root = await card({ kind: "inventory", source: choice("inventory", "5"), target: null });
    await answer("read", ready([]));
    root.part("save-as").click();
    root.part("name").value = "Root";
    root.part("name-save").click();
    const inventoryRequest = take("saveInventory");
    assert.deepEqual(inventoryRequest.args.slice(0, 2), ["Root", slot("5")]);
  },
};

const scenario = process.argv[3];
if (scenario === "--list") {
  console.log(JSON.stringify(Object.keys(cases)));
  process.exit(0);
}
assert.ok(Object.hasOwn(cases, scenario), `unknown presets scenario: ${scenario}`);
await cases[scenario]();
console.log("ok");
