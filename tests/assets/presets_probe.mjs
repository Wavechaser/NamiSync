// Presets store and Setup card (M2-B13b) against a bridge whose every call
// the probe answers: coalesced refresh, listing states, availability, apply,
// save wording, edit mode's rename and delete, reconciliation after
// uncertainty and recovery.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { assetModules } from "./asset_modules.mjs";
import { FakeDocument, FakeElement } from "./fake_dom.mjs";
import { assertSameNode } from "./fake_dom_assertions.mjs";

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
    if (name === this.refuseBeforeSend) throw new TypeError("refused before sending");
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
    export const renamePreset = call("rename");
    export const deletePreset = call("delete");
    export const reorderPresets = call("reorder");
    export const recoverPresets = call("recover");`,
});
const { BridgeCommandError, BridgeTransportError } = await modules.load("bridge.js");
const { createPresetsStore } = await modules.load("preset_commands.js");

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
// A Sync preset's listed options (PresetFlags); an Integrity preset has none.
const FLAGS = Object.freeze({
  deletion_policy: "trash", trash_on_update: false, preserve_created: true, preserve_acl: false,
  propagate_source_casing: false, verify_after_execute: false, filter_count: 0,
});
const foldersKey = (...folders) => createHash("sha256").update(JSON.stringify(folders)).digest("hex");
const sync = (name, source = "src", target = "dst", flags = FLAGS, volume = "A") =>
  ({ name, kind: "sync", source, target, root: null, flags, folders_key: foldersKey(volume, source, "B", target),
    source_serial: volume, target_serial: "B", root_serial: null });
const inventory = (name, root = "root") => ({
  name, kind: "inventory", source: null, target: null, root, flags: null, folders_key: foldersKey("A", root),
  source_serial: null, target_serial: null, root_serial: "A",
});
const syncState = (name, source_state, target_state, preset = sync(name)) =>
  ({ name, source_state, target_state, root_state: null, folders_key: preset.folders_key });
const rootState = (name, root_state, preset = inventory(name)) =>
  ({ name, source_state: null, target_state: null, root_state, folders_key: preset.folders_key });
const ready = (presets) => ({ state: "ready", presets });
const applied = (preset, source, target) => ({
  disposition: "applied", reason: null, preset, source, target, root: null, options: OPTIONS,
});
const refused = (reason) => ({ disposition: "refused", reason, name: null, set_aside: null });

const { createPresetsCard } = await modules.load("presets.js");
async function card(patch = {}, { refuse = false } = {}) {
  calls.length = 0;
  const store = createPresetsStore();
  const appliedEvents = [];
  const expanded = [];
  const hooks = { apply: null, applied: null, choiceChanged: null };
  const view = createPresetsCard({
    store,
    onApplyPreset: (value, model) => { appliedEvents.push(value); hooks.apply?.(model); return refuse ? false : undefined; },
    onApplied: (value) => { expanded.push(value); hooks.applied?.(value); },
    onChoiceChanged: (model, code) => hooks.choiceChanged?.(model, code),
  });
  const context = {
    visible: true, editable: true, kind: "sync", model: { revision: 0 },
    source: choice("source", "1"), target: choice("target", "2"), options: OPTIONS, ...patch,
  };
  view.render(context);
  const element = view.element;
  const part = (name) => name === "save-as" ? view.saveAs : byClass(element, `nami-presets__${name}`);
  return {
    view, store, context, element, part, applied: appliedEvents, expanded, hooks,
    status: () => part("status").textContent,
    state: () => part("state").textContent,
    rows: () => allByClass(element, "nami-presets__row"),
  };
}
const rowName = (row) => byClass(row, "nami-presets__name-value").textContent;
const labels = (row) => allByClass(row, "nami-setup__availability").map((item) => item.children[1].textContent);
const iconOf = (control) => control.children.find((child) => child.dataset?.icon !== undefined)?.dataset.icon;
const folders = (row) => allByClass(row, "nami-presets__path").map((item) => item.textContent);

// Setup's card with its edit mode's rows: each row's controls by preset name
// (rename, delete, new-name, rename-save, edit-cancel, question).
async function editing(patch = {}, options = {}) {
  const view = await card(patch, options);
  const rows = () => allByClass(view.element, "nami-presets__edit-row");
  const row = (name) => rows().find((item) => rowName(item) === name) ?? null;
  return {
    ...view,
    editRows: rows, row,
    control: (name, kind) => byClass(row(name), `nami-presets__${kind}`),
    names: () => rows().map(rowName),
    toggle: () => view.part("edit").click(),
  };
}
// Setup's card in edit mode over a listed, probed list.
async function edit(presets, patch = {}) {
  const view = await editing(patch);
  await settle(presets);
  view.toggle();
  assert.equal(view.part("edit").ariaPressed, "true");
  return view;
}
// Answer the listing and any requested check. Probe counts have dedicated cases.
async function settle(presets) {
  await answer("read", ready(presets));
  if (names().includes("probe")) {
    await answer("probe", ready(presets.map((item) => item.kind === "sync"
      ? syncState(item.name, "resolved", "resolved", item) : rootState(item.name, "resolved", item))));
  }
  assert.ok(!names().includes("probe"), `a probe left unanswered: ${JSON.stringify(names())}`);
}
const active = () => globalThis.document.activeElement;
const changed = (disposition, name = null) => ({ disposition, reason: null, name, set_aside: null });
const UNAVAILABLE = "Presets could not be read. Check that presets.json, beside settings.json, "
  + "is a readable file not in use by another program, then use Refresh.";
const NAME_TAKEN = "A preset with that name already exists (names ignore case). Choose another name";
const NOT_CHANGED = "Presets could not be changed. The list shows what is saved.";

// BUG-0404: a broken subscriber and a failed reread cannot change the
// answer to a write or prevent other subscribers seeing the new state.
async function failReread(view, command, result, status) {
  const seen = [];
  view.store.subscribe(() => { throw new Error("broken subscriber"); });
  view.store.subscribe(() => seen.push(view.store.listing));
  assert.deepEqual(names(), [command]);
  await answer(command, result);
  assert.equal(view.status(), status);
  assert.deepEqual(names(), ["read"]);
  assert.deepEqual(seen, ["ready"]);
  take("read").reject(new BridgeTransportError("lost"));
  await flush();
  assert.equal(view.status(), status);
  assert.equal(view.state(), UNAVAILABLE);
  assert.equal(seen.at(-1), "unavailable");
  assert.deepEqual(names(), [], "neither failure sends another write");
}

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
    for (let count = 0; count < 3; count += 1) {
      store.refresh();
      await answer("read", ready([sync("New")]));
      assert.deepEqual(names(), ["probe"], "refreshes while checking do not fan out probes");
    }
    await answer("probe", ready([syncState("New", "resolved", "resolved")]));
    assert.deepEqual(store.locationsOf(store.presets[0]).map((item) => item.availability), ["checking", "checking"],
      "a superseded probe's states are not shown");
    assert.deepEqual(names(), ["probe"]);
    await answer("probe", ready([{ ...syncState("New", "resolved", "offline"), source_label: "Windows" }]));
    assert.deepEqual(store.locationsOf(store.presets[0]).map(item => [item.volume_label, item.volume_serial]),
      [["Windows", "A"], [null, "B"]]);
    assert.deepEqual(store.locationsOf(store.presets[0]).map((item) => item.availability), ["online", "offline"]);
    assert.deepEqual(calls, []);
    assert.ok(notified > 0);

    const shownStates = (index) => store.locationsOf(store.presets[index]).map((item) => item.availability);
    const renaming = store.rename("New", "Renamed", () => {});
    take("rename").resolve(changed("renamed", "Renamed"));
    await renaming;
    await answer("read", ready([sync("Renamed")]));
    assert.deepEqual(names(), [], "renaming the same folders requires no probe");
    assert.deepEqual(shownStates(0), ["online", "offline"]);
    store.read();
    const other = sync("Other", "elsewhere");
    await answer("read", ready([sync("Renamed"), other]));
    assert.deepEqual(names(), ["probe"], "a new folder triggers one whole-list check");
    await answer("probe", ready([syncState("Renamed", "resolved", "offline"), syncState("Other", "offline", "resolved", other)]));
    assert.deepEqual([shownStates(0), shownStates(1)], [["online", "offline"], ["offline", "online"]]);
    const deleting = store.remove("Other", () => {});
    take("delete").resolve(changed("deleted"));
    await deleting;
    await answer("read", ready([sync("Renamed")]));
    assert.deepEqual(names(), [], "deleting an entry retains the remaining indications");
    assert.deepEqual(shownStates(0), ["online", "offline"]);
    assert.deepEqual(calls, []);
    store.refresh();
    take("read").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(store.listing, "unavailable");
    assert.deepEqual(store.presets, []);

    // A card may show its own store, and stops painting once disposed.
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

  async "availability-reuse"() {
    const view = await card();
    const first = sync("Home", "", "");
    const renamed = { ...first, name: "Trip" };
    await answer("read", ready([first]));
    assert.deepEqual(names(), ["probe"]);
    const pending = take("probe");
    view.view.render({ ...view.context, model: { revision: 0 } });
    await answer("read", ready([first]));
    view.view.render(view.context);
    await answer("read", ready([first]));
    const rename = view.store.rename("Home", "Trip", () => {});
    await answer("rename", changed("renamed", "Trip"));
    await rename;
    await answer("read", ready([renamed]));
    assert.deepEqual(names(), [], "navigation and rename share the pending check");
    pending.resolve(ready([syncState("Home", "offline", "resolved", first)]));
    await flush();
    assert.deepEqual(labels(view.rows()[0]), ["Offline", "Online"]);
    view.store.read();
    await answer("read", ready([renamed]));
    assert.deepEqual(names(), [], "an unchanged reread reuses the settled check");
    view.part("refresh").click();
    await answer("read", ready([renamed]));
    const stale = take("probe");
    const replacement = sync("Trip", "", "", FLAGS, "C");
    view.store.read();
    await answer("read", ready([replacement]));
    assert.equal(view.store.presets[0].folders_key, replacement.folders_key);
    assert.deepEqual(names(), [], "rereads can publish while the old check is pending");
    stale.resolve(ready([syncState("Trip", "offline", "offline", renamed)]));
    await flush();
    assert.deepEqual(labels(view.rows()[0]), ["Checking…", "Checking…"]);
    assert.deepEqual(names(), ["probe"], "identical relative paths on a different drive need a fresh check");
    await answer("probe", ready([syncState("Trip", "resolved", "resolved", replacement)]));
    assert.deepEqual(labels(view.rows()[0]), ["Online", "Online"]);
    assert.deepEqual(names(), []);
  },

  async "listing-states"() {
    let view = await card();
    await answer("read", ready([inventory("Only inventory")]));
    assert.equal(view.state(), "");
    assert.equal(view.part("viewport").hidden, false);
    assert.equal(allByClass(view.part("viewport"), "nami-data-table__row--filler").length, 5);
    view.view.render({ ...view.context, kind: "inventory", target: null });
    assert.equal(view.rows().length, 1, "the other kind's presets show under their own type");
    view = await card({ kind: "inventory", target: null });
    await answer("read", ready([]));
    assert.deepEqual(calls, [], "an empty list is not probed");
    assert.equal(view.state(), "");
    assert.equal(view.part("viewport").hidden, false);
    assert.equal(allByClass(view.part("viewport"), "nami-data-table__row--filler").length, 5);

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
    assert.equal(view.status(), "Kept as presets.json.damaged-20261215T000000Z. The list starts empty.",
      "a message outlives the read its own action asked for");
    assert.equal(view.part("recover").hidden, true);
    assert.equal(view.part("save-as").disabled, false);
    assert.equal(globalThis.document.activeElement, view.part("save-as"),
      "the hidden recovery button hands focus to Save preset");

    // Unavailable listings disable saving. An open editor keeps focus,
    // while a disabled trigger still hands focus to Refresh.
    for (const state of ["damaged", "newer-version", "unavailable"]) {
      for (const focus of ["name", "save-as"]) {
        view = await card();
        await answer("read", ready([]));
        view.part("save-as").click();
        view.part(focus).focus();
        view.part("refresh").click();
        if (state === "unavailable") {
          take("read").reject(new BridgeCommandError("internal_error", "NamiSync could not complete the desktop action."));
          await flush();
        } else {
          await answer("read", { state, presets: [] });
        }
        assert.equal(view.part("name-row").hidden, false);
        assert.equal(view.part("name-save").disabled, true);
        assert.equal(active(), view.part(focus === "name" ? "name" : "refresh"), state);
        view.part("name-cancel").click();
        assert.equal(view.part("name-row").hidden, true);
        assert.equal(active(), view.part("refresh"), state);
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
    assert.equal(view.state(), UNAVAILABLE);
    assert.equal(view.part("save-as").disabled, true, "an unreadable file is not saved to");
    view.part("refresh").click();
    await answer("read", ready([sync("Back")]));
    assert.deepEqual(view.rows().map(rowName), ["Back"]);
    assert.equal(view.state(), "");
    assert.equal(view.part("save-as").disabled, false, "a readable file is saved to again");
  },

  async "rows-and-availability"() {
    const view = await card();
    const mark = sync("Mark\u202Ed", "dir\u202E\u200B", "");
    const missingPreset = sync("Missing", "missing");
    await answer("read", ready([mark, inventory("Inv"), sync("Ambiguous"), missingPreset, sync("Mixed", "mixed")]));
    const [marked, ambiguous, missing, mixed] = view.rows();
    assert.deepEqual(view.rows().map(rowName), ["Mark⟦U+202E⟧d", "Ambiguous", "Missing", "Mixed"],
      "only this type's presets, names marked");
    assert.deepEqual(folders(marked), ["A \\dir⟦U+202E⟧⟦U+200B⟧\\", "B \\"]);
    assert.deepEqual(allByClass(marked, "nami-presets__path").map((item) => item.title),
      ["Source: A \\dir⟦U+202E⟧⟦U+200B⟧\\", "Target: B \\"], "path tooltips are marked");
    assert.equal(byClass(marked, "nami-presets__select").ariaLabel, "Apply preset Mark⟦U+202E⟧d");
    assert.equal(byClass(marked, "nami-presets__select").title, "Mark⟦U+202E⟧d");
    assert.deepEqual(labels(marked), ["Checking…", "Checking…"]);
    assert.notEqual(byClass(marked, "nami-presets__select").ariaDisabled, "true");
    await answer("probe", ready([{ ...syncState(mark.name, "resolved", "resolved", mark), source_label: "OS\u202E" },
      rootState("Inv", "resolved"),
      syncState("Ambiguous", "resolved", "ambiguous"), syncState("Missing", "missing", "resolved", missingPreset),
      rootState("Mixed", "resolved")]));
    assert.deepEqual(labels(missing), ["Offline", "Online"], "a missing folder reads Offline");
    assert.equal(missing.title, "Source: This folder no longer exists.");
    assert.deepEqual(labels(mixed), ["Could not check", "Could not check"], "a probe of another kind is not trusted");
    assert.deepEqual(labels(marked), ["Online", "Online"]);
    assert.equal(folders(marked)[0], "OS⟦U+202E⟧ A \\dir⟦U+202E⟧⟦U+200B⟧\\");
    assert.equal(byClass(marked, "nami-presets__select").disabled, false);
    assert.equal(marked.title, "");
    assert.deepEqual(labels(ambiguous), ["Online", "Unavailable"]);
    assert.equal(byClass(ambiguous, "nami-presets__select").disabled, false);
    assert.equal(ambiguous.title, "Target: This volume is mounted more than once.");
    view.part("refresh").click();
    await answer("read", ready([sync("Ambiguous")]));
    take("probe").reject(new BridgeTransportError("lost"));
    await flush();
    assert.deepEqual(labels(view.rows()[0]), ["Could not check", "Could not check"]);
    const select = byClass(view.rows()[0], "nami-presets__select");
    assert.equal(select.disabled, false);
    view.view.render({ ...view.context, editable: false });
    assert.deepEqual(calls, [], "a render of the same Setup reads nothing");
    select.click();
    assert.deepEqual(names(), [], "a frozen form still refuses Apply");
    assert.equal(view.part("refresh").disabled, true);
    view.view.render({ ...view.context, model: {} });
    assert.deepEqual(names(), ["read"], "a new Setup model reads again");
  },

  async "apply-advisory"() {
    const home = sync("Home");
    const application = applied(home, choice("source", "3"), choice("target", "4"));
    const offline = ready([syncState("Home", "offline", "resolved")]);
    for (const state of ["checking", "offline", "failed"]) {
      const view = await card();
      await answer("read", ready([home]));
      const probe = take("probe");
      if (state === "offline") probe.resolve(offline);
      if (state === "failed") probe.reject(new BridgeTransportError("lost"));
      await flush();
      const select = byClass(view.rows()[0], "nami-presets__select");
      select.click();
      assert.deepEqual(names(), ["apply"], state);
      if (state === "checking") {
        probe.resolve(offline);
        await flush();
      }
      await answer("apply", application);
      assert.deepEqual(view.applied, [application], state);
      await answer("read", ready([home]));
      assert.deepEqual(names(), []);
      view.store.read();
      await answer("read", ready([]));
      select.click();
      assert.deepEqual(names(), [], "a removed entry cannot apply");
    }
  },

  async "apply"() {
    const view = await card();
    const gonePreset = sync("Gone", "gone");
    await answer("read", ready([sync("Home"), gonePreset]));
    await answer("probe", ready([syncState("Home", "resolved", "resolved"), syncState("Gone", "resolved", "resolved", gonePreset)]));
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
    assert.equal(view.status(), "");
    assert.deepEqual(names(), ["read"], "the list is read again after applying");
    const moved = sync("Home", "moved");
    await answer("read", ready([moved, gonePreset]));
    await answer("probe", ready([syncState("Home", "resolved", "resolved", moved), syncState("Gone", "resolved", "resolved", gonePreset)]));
    assert.deepEqual(folders(view.rows()[0]), ["A \\moved\\", "B \\dst\\"], "rows show what is saved now");
    assert.equal(view.status(), "",
      "a successful application stays silent through its reread");

    byClass(gone, "nami-presets__select").click();
    await answer("apply", applied(gonePreset, choice("source", "3"), choice("target", "4", "missing")));
    assert.equal(view.applied.length, 1, "a location that is not resolved applies nothing");
    assert.equal(view.status(), "'Gone' was not applied: its target folder is missing.");
    assert.deepEqual(names(), ["read"], "and the list is checked again");
    await answer("read", ready([sync("Home"), gonePreset]));
    await answer("probe", ready([syncState("Home", "resolved", "resolved"), syncState("Gone", "resolved", "offline", gonePreset)]));

    byClass(home, "nami-presets__select").click();
    await answer("apply", { disposition: "refused", reason: "not-found", preset: null,
      source: null, target: null, root: null, options: null });
    assert.equal(view.status(), "'Home' was not applied: it no longer exists.");
    assert.equal(view.applied.length, 1);
    await answer("read", ready([sync("Home")]));
    assert.deepEqual(names(), []);

    byClass(home, "nami-presets__select").click();
    const late = take("apply");
    view.view.render({ ...view.context, model: {} });
    late.resolve(application);
    await flush();
    assert.equal(view.applied.length, 1, "an answer for a replaced Setup applies nothing");
    assert.equal(view.status(), "", "nor says anything in the Setup that replaced it");
    await answer("read", ready([sync("Home")]));
    await settle([sync("Home")]);
    assert.deepEqual(names(), []);

    // app.js edits one form per task in place and bumps its revision: an edit
    // between the click and the answer applies nothing.
    const model = { revision: 4, options: structuredClone(OPTIONS) };
    const edited = { ...view.context, model };
    view.view.render(edited);
    await settle([sync("Home")]);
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
    await answer("apply", applied(sync("HOME"), choice("source", "3"), choice("target", "4")));
    assert.equal(view.applied.length, 1, "another preset's answer applies nothing");
    assert.equal(view.status(), "'Home' was not applied: presets changed meanwhile.");
    await settle([sync("Home")]);
    for (const resaved of [sync("Home", "elsewhere"), sync("Home", "src", "elsewhere"),
      sync("Home", "src", "dst", FLAGS, "C")]) {
      byClass(view.rows()[0], "nami-presets__select").click();
      await answer("apply", applied(resaved, choice("source", "3"), choice("target", "4")));
      assert.equal(view.applied.length, 1, "the clicked name saved again with other folders applies nothing");
      assert.equal(view.status(), "'Home' was not applied: presets changed meanwhile.");
      assert.deepEqual(names(), ["read"], "and the list is read again");
      await settle([sync("Home")]);
    }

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
    assert.equal(root.status(), "", "Integrity names no options");
    await answer("read", ready([inventory("Archive")]));
    assert.deepEqual(names(), []);
    byClass(root.rows()[0], "nami-presets__select").click();
    await answer("apply", { ...rootApplication, preset: inventory("Archive", "moved") });
    assert.equal(root.applied.length, 1, "a root saved again elsewhere applies nothing");
    assert.equal(root.status(), "'Archive' was not applied: presets changed meanwhile.");

    // A host that cannot take it (false) changed nothing, and the card says so.
    const refusing = await card({}, { refuse: true });
    await answer("read", ready([sync("Home")]));
    await answer("probe", ready([syncState("Home", "resolved", "resolved")]));
    byClass(refusing.rows()[0], "nami-presets__select").click();
    await answer("apply", application);
    assert.deepEqual(refusing.applied, [application], "the host was asked");
    assert.deepEqual(refusing.expanded, [], "a refused application expands nothing");
    assert.equal(refusing.status(), "'Home' was not applied: Setup changed meanwhile.");
  },

  async "save"() {
    const view = await card();
    await answer("read", ready([]));
    const saveAs = view.part("save-as");
    const input = view.part("name");
    saveAs.click();
    assert.equal(view.part("name-row").hidden, false);
    assert.equal(saveAs.ariaExpanded, "true");
    assert.equal(view.part("name-row").getAttribute("role"), "row");
    assert.ok(view.part("table").contains(input));
    assert.equal(iconOf(view.part("name-save")), "save");
    assert.equal(iconOf(view.part("name-cancel")), "dismiss");
    assert.ok(view.part("header").contains(view.part("status")));
    assert.equal(globalThis.document.activeElement, input);
    input.dispatch("keydown", { key: "Escape" });
    assert.equal(view.part("name-row").hidden, true, "Escape closes the name row");
    assert.equal(globalThis.document.activeElement, saveAs);

    // One save at a time, silent until delayed or refused.
    saveAs.click();
    input.value = "Mark‮d";
    input.dispatch("keydown", { key: "Enter" });
    assert.equal(view.status(), "");
    assert.equal(input.readOnly, true, "the name is not edited while it is saved");
    input.dispatch("keydown", { key: "Enter" });
    view.part("name-save").click();
    const first = take("saveSync");
    assert.deepEqual(names(), [], "a running save is not sent twice");
    first.resolve(refused("name-taken"));
    await flush();
    assert.equal(input.readOnly, false, "a refused name is editable again with its answer");
    await answer("read", ready([]));
    assert.equal(view.status(), `${NAME_TAKEN}, or rename or delete it with Edit presets.`,
      "names match ignoring case, so the typed spelling is not claimed to exist");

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
    assert.equal(view.status(), `${NAME_TAKEN}, or rename or delete it with Edit presets.`);
    assert.equal(view.part("name-row").hidden, false, "a refused name stays editable");
    const wording = {
      limit: "At most 32 presets. Delete one with Edit presets.",
      "name-invalid": "Use 1 to 64 characters, without control characters.",
      "location-unavailable": "A folder is no longer available. Check Source and Target in Setup.",
      "locations-overlap": "Source and Target overlap. Choose folders that do not contain each other in Setup.",
      "options-invalid": "These options cannot be saved. Check the exclude filters in Setup.",
    };
    for (const [reason, text] of Object.entries(wording)) {
      await submit("Home", refused(reason));
      assert.equal(view.status(), text, reason);
    }
    const changedChoices = [];
    view.hooks.choiceChanged = (model, code) => {
      assert.equal(model, view.context.model);
      changedChoices.push(code);
    };
    for (const side of ["source", "target"]) {
      await submit("Home", new BridgeCommandError(side + "_choice_changed", "private"));
      assert.equal(view.status(), "The " + side + " folder changed. Check it again or choose another folder.");
    }
    await submit("Home", new BridgeCommandError("slot_unavailable", "expired"));
    assert.deepEqual(changedChoices, ["source_choice_changed", "target_choice_changed"]);
    assert.equal(view.status(), "Folder choice expired; reselect folders.");
    // Any other command error (presets.json held open, say) changed nothing;
    // submit takes the read that follows it.
    await submit("Home", new BridgeCommandError("internal_error", "NamiSync could not complete the desktop action."));
    assert.equal(view.status(), NOT_CHANGED);
    // An uncertain save is reconciled by reading the list again (submit takes that read).
    await submit("Home", new BridgeTransportError("lost"));
    assert.equal(view.status(), "Could not confirm; the list shows what is saved.");
    await submit("Home", { disposition: "saved", reason: null, name: "Home", set_aside: null });
    assert.equal(view.status(), "");
    assert.equal(view.part("name-row").hidden, true);
    assert.equal(globalThis.document.activeElement, saveAs);
    // Focus taken outside the card meanwhile stays there.
    saveAs.click();
    input.value = "Away";
    input.dispatch("keydown", { key: "Enter" });
    const elsewhere = globalThis.document.createElement("button");
    elsewhere.focus();
    view.part("refresh").click();
    await answer("read", ready([]));
    take("saveSync").resolve(changed("saved", "Away"));
    await flush();
    assert.equal(view.part("viewport").hidden, false, "the first save keeps the table until the reread");
    assert.equal(view.state(), "", "no stale empty-list guidance after save");
    await answer("read", ready([]));
    assert.equal(view.status(), "");
    assert.equal(globalThis.document.activeElement, elsewhere, "a save's answer takes no focus from outside the card");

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
    root.hooks.choiceChanged = (model, code) => {
      assert.equal(model, root.context.model);
      changedChoices.push(code);
    };
    inventoryRequest.reject(new BridgeCommandError("inventory_choice_changed", "private"));
    await flush();
    assert.equal(root.status(), "The root folder changed. Check it again or choose another folder.");
    assert.equal(changedChoices.at(-1), "inventory_choice_changed");
    await answer("read", ready([]));
    root.part("name-save").click();
    root.view.render({ ...root.context, source: choice("inventory", "6") });
    take("saveInventory").reject(new BridgeCommandError("inventory_choice_changed", "private"));
    await flush();
    assert.equal(root.status(), "");
    assert.equal(changedChoices.length, 3, "a stale refusal cannot invalidate a fresh choice");

    const saved = await card();
    await settle([]);
    saved.part("save-as").click();
    saved.part("name").value = "Home";
    saved.part("name-save").click();
    await failReread(saved, "saveSync", changed("saved", "Home"), "");
  },

  // Edit presets toggles edit mode on this type's rows: Name, Folders and
  // Actions, each row's Rename and Delete named for its preset, and no
  // availability. Rows are not applied and Setup is not saved meanwhile;
  // leaving, another type or another task ends it and closes what was open.
  async "edit-listing"() {
    const view = await editing();
    const toggle = view.part("edit");
    assert.equal(toggle.disabled, true, "nothing to edit before the list is read");
    await answer("read", ready([sync("Mark‮d", "dir‮", ""), inventory("Archive", ""), sync("Off")]));
    await answer("probe", ready([syncState("Mark‮d", "resolved", "resolved", sync("Mark‮d", "dir‮", "")),
      rootState("Archive", "resolved", inventory("Archive", "")),
      syncState("Off", "offline", "resolved")]));
    assert.equal(toggle.ariaLabel, "Edit presets");
    assert.equal(toggle.title, "Edit presets");
    assert.equal(iconOf(toggle), "edit");
    assert.equal(toggle.ariaPressed, "false");
    assert.equal(toggle.disabled, false);
    assert.equal(view.part("edit-viewport").hidden, true, "edit rows show only in edit mode");
    assert.equal(view.editRows().length, 0);
    toggle.focus();
    toggle.click();
    assert.equal(toggle.ariaPressed, "true");
    assert.equal(active(), toggle, "the toggle keeps focus");
    assert.equal(iconOf(toggle), "edit-filled");
    assert.equal(view.part("viewport").hidden, true, "the table of availability gives way");
    assert.equal(view.part("edit-viewport").hidden, false);
    assert.deepEqual(view.names(), ["Mark⟦U+202E⟧d", "Off"], "this type's presets, names marked, offline ones too");
    assert.deepEqual(allByClass(view.part("edit-viewport"), "nami-presets__heading").map((item) => item.textContent),
      ["Name", "Folders", "Actions"]);
    assert.equal(allByClass(view.part("edit-viewport"), "nami-setup__availability").length, 0, "edit rows show no availability");
    assert.deepEqual(folders(view.row("Mark⟦U+202E⟧d")), ["A \\dir⟦U+202E⟧\\", "B \\"]);
    const marked = view.row("Mark⟦U+202E⟧d");
    for (const [kind, icon, label] of [["rename", "rename", "Rename 'Mark⟦U+202E⟧d'"], ["delete", "delete", "Delete 'Mark⟦U+202E⟧d'"]]) {
      const control = byClass(marked, `nami-presets__${kind}`);
      assert.equal(control.ariaLabel, label);
      assert.equal(control.title, label, `${kind}: its tooltip`);
      assert.equal(iconOf(control), icon);
      assert.equal(control.disabled, false);
    }
    assert.equal(view.control("Off", "rename").disabled, false, "an offline preset is renamed and deleted too");
    assert.equal(byClass(marked, "nami-presets__new-name").ariaLabel, "New name for 'Mark⟦U+202E⟧d'");
    assert.equal(byClass(marked, "nami-presets__name-value").title, "Mark⟦U+202E⟧d");
    byClass(marked, "nami-presets__delete").click();
    assert.equal(byClass(marked, "nami-presets__question").textContent, "Delete 'Mark⟦U+202E⟧d'?");
    assert.equal(byClass(marked, "nami-presets__question").hidden, false);
    assert.equal(byClass(marked, "nami-presets__name-value").hidden, true, "the question stands in for the name");

    // Rows are not applied and Setup is not saved while editing.
    byClass(view.rows()[0], "nami-presets__select").click();
    view.part("save-as").click();
    assert.deepEqual(calls, [], "a row applies nothing in edit mode");
    assert.equal(view.part("save-as").disabled, true);
    assert.equal(view.part("name-row").hidden, true);

    // Leaving closes the open delete, and coming back opens nothing.
    toggle.focus();
    toggle.click();
    assert.equal(toggle.ariaPressed, "false");
    assert.equal(active(), toggle);
    assert.equal(view.part("viewport").hidden, false);
    assert.equal(view.part("edit-viewport").hidden, true);
    assert.equal(view.part("save-as").disabled, false);
    toggle.click();
    assert.equal(view.control("Mark⟦U+202E⟧d", "delete").ariaPressed, "false", "re-entering opens nothing");
    assert.equal(view.control("Mark⟦U+202E⟧d", "name-value").hidden, false);
    view.view.render(view.context);
    assert.equal(toggle.ariaPressed, "true", "a render of the same Setup keeps edit mode");
    view.view.render({ ...view.context, visible: false });
    view.view.render(view.context);
    assert.equal(toggle.ariaPressed, "true", "and so does Setup hidden and shown again");
    toggle.click();
    view.part("save-as").click();
    assert.equal(view.part("name-row").hidden, false);
    toggle.focus();
    toggle.click();
    assert.equal(view.part("name-row").hidden, true, "entering edit mode closes the name row");
    assert.equal(active(), toggle);
    assert.deepEqual(calls, []);

    // Each type's page edits its own presets, and another type ends edit mode.
    view.control("Off", "rename").click();
    view.view.render({ ...view.context, kind: "inventory", target: null });
    assert.equal(toggle.ariaPressed, "false", "another type leaves edit mode");
    toggle.click();
    assert.deepEqual(view.names(), ["Archive"]);
    assert.deepEqual(folders(view.row("Archive")), ["Root: A \\"]);
    view.view.render(view.context);
    assert.equal(toggle.ariaPressed, "false", "and the first type's page is not left editing");
    assert.equal(view.row("Off"), null, "no edit rows outside edit mode");
    toggle.click();
    view.control("Off", "rename").click();
    view.view.render({ ...view.context, model: { revision: 0 } });
    assert.equal(toggle.ariaPressed, "false", "another task leaves edit mode");
    await settle([sync("Off")]);
    toggle.click();
    assert.equal(view.control("Off", "new-name").hidden, true, "and its open rename");
  },

  // Fixed Sync indicators keep the full summary in the tooltip in both modes.
  async "flags"() {
    const ALL_ON = { deletion_policy: "additive", trash_on_update: true, preserve_created: true, preserve_acl: true,
      propagate_source_casing: true, verify_after_execute: true, filter_count: 64 };
    const ALL_OFF = { deletion_policy: "trash", trash_on_update: false, preserve_created: false, preserve_acl: false,
      propagate_source_casing: false, verify_after_execute: false, filter_count: 0 };
    const only = (key, filter_count = 1) => ({ ...ALL_OFF, [key]: true, filter_count });
    const listed = [sync("All on", "src", "dst", ALL_ON), sync("All off", "src", "dst", ALL_OFF),
      sync("ACL", "src", "dst", only("preserve_acl")), inventory("Inv")];
    const first = [
      ["All on", "Additive sync · Verify execution · Replaced files to trash · Preserve creation time · "
        + "Preserve ACLs · Use source casing · 64 filters"],
      ["All off", "Deleted files to trash · No filters"],
      ["ACL", "Deleted files to trash · Preserve ACLs · 1 filter"],
    ];
    const lines = (rows) => rows.map((row) => [rowName(row),
      allByClass(row, "nami-presets__flags").map((item) => [item.ariaLabel, item.title])]);
    const expect = (entries) => entries.map(([name, text]) => [name, text === null ? [] : [[text, text]]]);
    const cells = (rows) => rows.map((row) => [...byClass(row, "nami-presets__folders").children]
      .map((item) => item.classList.contains("nami-presets__flags") ? "flags" : "path"));

    const view = await card();
    await answer("read", ready(listed));
    assert.deepEqual(lines(view.rows()), expect(first), "Setup: each Sync preset's options, label and tooltip");
    const icons = row => allByClass(row, "nami-presets__flag").map(item =>
      [iconOf(item), item.dataset.active, item.textContent]);
    assert.deepEqual(icons(view.rows()[0]), [
      ["arrow-sync-checkmark-filled", "true", ""], ["document-add-filled", "true", ""],
      ["archive-arrow-back-filled", "true", ""], ["filter-filled", "true", "64"],
    ]);
    assert.deepEqual(icons(view.rows()[1]), [
      ["arrow-sync", "false", ""], ["delete", "false", ""],
      ["archive-arrow-back", "false", ""], ["filter", "false", "0"],
    ]);
    assert.deepEqual(cells(view.rows()), Array(3).fill(["path", "path", "flags"]), "the options follow the folders");
    await answer("probe", ready([syncState("All on", "resolved", "resolved"), syncState("All off", "resolved", "resolved"),
      syncState("ACL", "resolved", "resolved"), rootState("Inv", "resolved")]));
    view.part("refresh").click();
    await answer("read", ready([sync("All on", "src", "dst", only("verify_after_execute", 0)),
      sync("All off", "src", "dst", { ...only("trash_on_update", 0), deletion_policy: "additive" }),
      sync("Created", "src", "dst", only("preserve_created")),
      sync("Casing", "src", "dst", only("propagate_source_casing", 2)), inventory("Inv")]));
    assert.deepEqual(lines(view.rows()), expect([
      ["All on", "Deleted files to trash · Verify execution · No filters"],
      ["All off", "Additive sync · Replaced files to trash · No filters"],
      ["Created", "Deleted files to trash · Preserve creation time · 1 filter"],
      ["Casing", "Deleted files to trash · Use source casing · 2 filters"],
    ]), "a re-read repaints kept rows' options");
    view.view.render({ ...view.context, kind: "inventory", target: null });
    assert.deepEqual(lines(view.rows()), expect([["Inv", null]]), "Setup: an Integrity preset shows no options");
    assert.deepEqual(cells(view.rows()), [["path"]]);

    const editView = await editing();
    await answer("read", ready(listed));
    await answer("probe", ready([syncState("All on", "resolved", "resolved"), syncState("All off", "resolved", "resolved"),
      syncState("ACL", "resolved", "resolved"), rootState("Inv", "resolved")]));
    editView.toggle();
    assert.deepEqual(lines(editView.editRows()), expect(first), "edit mode: same Sync summary");
    assert.deepEqual(cells(editView.editRows()), Array(3).fill(["path", "path", "flags"]));
    editView.view.render({ ...editView.context, kind: "inventory", target: null });
    editView.toggle();
    assert.deepEqual(lines(editView.editRows()), expect([["Inv", null]]), "edit mode: none for an Integrity preset");
    assert.deepEqual(cells(editView.editRows()), [["path"]]);
  },

  async "edit-rename"() {
    const view = await edit([sync("Home"), sync("Away")]);
    const input = view.control("Home", "new-name");
    assert.equal(input.hidden, true);
    view.control("Home", "rename").click();
    assert.equal(input.hidden, false);
    assert.equal(input.value, "Home");
    assert.equal(active(), input);
    assert.equal(view.control("Home", "name-value").hidden, true);
    assert.equal(view.control("Home", "rename").hidden, true);
    assert.equal(view.control("Home", "rename-save").hidden, false);
    assert.equal(iconOf(view.control("Home", "rename-save")), "save");
    assert.equal(iconOf(view.control("Home", "edit-cancel")), "dismiss");
    view.row("Home").dispatch("keydown", { key: "Escape" });
    assert.equal(input.hidden, true, "Escape cancels");
    assert.equal(view.part("edit").ariaPressed, "true", "and stays in edit mode");
    assert.equal(active(), view.control("Home", "rename"));
    view.control("Home", "rename").click();
    view.control("Home", "edit-cancel").click();
    assert.equal(input.hidden, true, "Cancel cancels");
    assert.equal(active(), view.control("Home", "rename"));
    view.control("Home", "rename").click();
    input.value = "  Home ";
    input.dispatch("keydown", { key: "Enter" });
    assert.equal(input.hidden, true, "the same name closes the edit");
    assert.equal(active(), view.control("Home", "rename"));
    assert.deepEqual(calls, [], "the same name is not sent");
    view.control("Home", "rename").click();
    input.value = "home";
    view.control("Home", "rename-save").click();
    assert.deepEqual(names(), ["rename"], "a name that differs only in case is a change");
    take("rename").resolve(refused("name-invalid"));
    await flush();
    await settle([sync("Home"), sync("Away")]);
    view.row("Home").dispatch("keydown", { key: "Escape" });
    assert.deepEqual(calls, []);

    const attempt = async (typed, outcome) => {
      if (input.hidden) view.control("Home", "rename").click();
      input.value = typed;
      input.dispatch("keydown", { key: "Enter" });
      const request = take("rename");
      if (outcome instanceof Error) request.reject(outcome);
      else request.resolve(outcome);
      await flush();
      return request;
    };
    view.control("Home", "rename").click();
    input.value = "  Trip  ";
    input.dispatch("keydown", { key: "Enter" });
    const first = take("rename");
    assert.deepEqual(first.args.slice(0, 2), ["Home", "Trip"], "the trimmed new name");
    assert.equal(view.status(), "");
    input.dispatch("keydown", { key: "Enter" });
    view.control("Home", "rename-save").click();
    view.control("Away", "delete").click();
    view.row("Home").dispatch("keydown", { key: "Escape" });
    view.toggle();
    assert.deepEqual(names(), [], "a running rename is not sent twice, and starts nothing else");
    assert.equal(input.hidden, false, "the running rename keeps its row");
    assert.equal(view.control("Away", "delete").ariaPressed, "false", "no delete starts while it runs");
    assert.equal(view.part("edit").ariaPressed, "true", "nor does edit mode end");
    first.resolve(refused("name-taken"));
    await flush();
    assert.equal(view.status(), `${NAME_TAKEN}.`, "no pointer elsewhere");
    assert.equal(input.hidden, false, "a refused name stays editable");
    await settle([sync("Home"), sync("Away")]);
    const wording = {
      "name-invalid": "Use 1 to 64 characters, without control characters.",
      damaged: "Saved presets could not be read. Set the damaged file aside first.",
      "newer-version": "Saved by a newer NamiSync; left untouched.",
    };
    for (const [reason, text] of Object.entries(wording)) {
      await attempt("Trip", refused(reason));
      assert.equal(view.status(), text, reason);
      await settle([sync("Home"), sync("Away")]);
    }
    await attempt("Trip", new BridgeCommandError("internal_error", "NamiSync could not complete the desktop action."));
    assert.equal(view.status(), NOT_CHANGED);
    assert.deepEqual(names(), ["read"], "a refused rename is followed by a read");
    await settle([sync("Home"), sync("Away")]);
    await attempt("Trip", refused("not-found"));
    assert.equal(view.status(), "'Home' no longer exists. The list shows what is saved.");
    assert.equal(input.hidden, true);
    await settle([sync("Home"), sync("Away")]);

    // An uncertain rename is reconciled by reading the list again.
    view.control("Home", "rename").click();
    await attempt("Trip", new BridgeTransportError("lost"));
    assert.equal(view.status(), "Could not confirm; the list shows what is saved.");
    assert.equal(input.hidden, true, "an uncertain rename closes its edit");
    assert.equal(active(), view.control("Home", "rename"), "and focus goes to the row's Rename while it is listed");
    assert.deepEqual(names(), ["read"]);
    await settle([sync("Trip"), sync("Away")]);
    assert.equal(active(), view.part("edit"), "the renamed-away row's focus goes to Edit presets");

    view.control("Away", "rename").click();
    const awayInput = view.control("Away", "new-name");
    awayInput.value = "Holiday";
    view.control("Away", "rename-save").click();
    take("rename").resolve(changed("renamed", "Holiday"));
    await flush();
    assert.equal(view.status(), "");
    await settle([sync("Trip"), sync("Holiday")]);
    assert.equal(active(), view.control("Holiday", "rename"), "focus returns to the renamed row's Rename");
    view.control("Trip", "rename").click();
    view.part("refresh").click();
    await settle([sync("Holiday")]);
    view.part("refresh").click();
    await settle([sync("Trip"), sync("Holiday")]);
    assert.equal(view.control("Trip", "new-name").hidden, true, "an edit ends when its preset leaves the list");

    // A renamed row is owed focus only until the re-read has painted: focus
    // taken elsewhere meanwhile is not pulled back by a later Refresh.
    view.control("Trip", "rename").click();
    view.control("Trip", "new-name").value = "Road";
    view.control("Trip", "rename-save").click();
    take("rename").resolve(changed("renamed", "Road"));
    await flush();
    const outside = globalThis.document.createElement("button");
    outside.focus();
    await settle([sync("Road"), sync("Holiday")]);
    assert.equal(active(), outside, "focus elsewhere stays elsewhere");
    view.part("refresh").focus();
    view.part("refresh").click();
    await settle([sync("Road"), sync("Holiday")]);
    assert.equal(active(), view.part("refresh"), "a later Refresh keeps its focus");

    // A renamed row the re-read does not list (changed elsewhere meanwhile) is
    // not owed focus when a preset of that name appears later.
    view.control("Holiday", "rename").click();
    view.control("Holiday", "new-name").value = "Lake";
    view.control("Holiday", "rename-save").click();
    take("rename").resolve(changed("renamed", "Lake"));
    await flush();
    await settle([sync("Road"), sync("Holiday")]);
    view.part("refresh").focus();
    view.part("refresh").click();
    await settle([sync("Road"), sync("Lake")]);
    assert.equal(active(), view.part("refresh"), "a name listed only later takes no focus");

    // Leaving edit mode before the re-read drops the renamed row's claim on
    // focus, even when edit mode is entered again before it lands.
    view.control("Road", "rename").click();
    view.control("Road", "new-name").value = "Path";
    view.control("Road", "rename-save").click();
    take("rename").resolve(changed("renamed", "Path"));
    await flush();
    view.part("edit").focus();
    view.toggle();
    view.toggle();
    await settle([sync("Path"), sync("Lake")]);
    assert.equal(active(), view.part("edit"), "the toggle keeps focus");
  },

  async "edit-reorder"() {
    const a = sync("A"), b = sync("B"), other = inventory("Other");
    const view = await edit([a, other, b]);
    const handle = view.control("A", "handle");
    assert.equal(iconOf(handle), "re-order-dots-vertical");
    assert.equal(handle.ariaLabel, "Reorder 'A'");
    handle.dispatch("keydown", {key: "ArrowUp"});
    assert.deepEqual(names(), [], "no wrap at the first row");
    handle.dispatch("keydown", {key: "ArrowDown"});
    const request = take("reorder");
    assert.deepEqual(request.args.slice(0, 4), ["sync", ["A", "B"], 0, 1]);
    request.args[4]();
    assert.match(view.status(), /taking longer/);
    handle.dispatch("keydown", {key: "ArrowDown"});
    assert.deepEqual(names(), [], "the pending move is never replayed");
    assert.deepEqual(view.names(), ["A", "B"], "only the reread changes the list");
    request.resolve(changed("reordered"));
    await flush();
    await settle([b, other, a]);
    assert.deepEqual(view.names(), ["B", "A"]);
    assert.equal(view.status(), "");
    handle.dispatch("keydown", {key: "ArrowUp"});
    await answer("reorder", refused("order-changed"));
    assert.match(view.status(), /order changed/);
    await settle([a]);
    assert.equal(view.control("A", "handle").disabled, true);
  },

  async "edit-delete"() {
    const view = await edit([sync("A"), sync("B"), sync("C")]);
    view.control("B", "delete").click();
    assert.equal(view.control("B", "question").hidden, false);
    assert.equal(view.control("B", "question").textContent, "Delete 'B'?");
    const remove = view.control("B", "delete");
    assert.equal(remove.ariaPressed, "true");
    assert.equal(remove.ariaLabel, "Confirm deletion of 'B'");
    assert.equal(iconOf(remove), "delete-filled");
    let blocked = false;
    remove.dispatch("keydown", {key: "Enter", repeat: true, preventDefault() { blocked = true; }});
    assert.equal(blocked, true, "holding Enter cannot confirm deletion");
    assertSameNode(active(), remove);
    view.row("B").dispatch("keydown", { key: "Escape" });
    assert.equal(remove.ariaPressed, "false", "Escape disarms");
    assert.equal(iconOf(remove), "delete");
    const schedule = globalThis.setTimeout;
    let expire;
    globalThis.setTimeout = (callback, delay) => {
      assert.equal(delay, 5000);
      expire = callback;
    };
    remove.click();
    globalThis.setTimeout = schedule;
    expire();
    assert.equal(remove.ariaPressed, "false", "the timer resets the button");
    remove.click();
    view.part("refresh").click();
    assert.equal(remove.ariaPressed, "false", "Refresh disarms");
    await settle([sync("A"), sync("B"), sync("C")]);
    remove.click();
    view.element.dispatch("keydown", {key: "Escape"});
    assert.equal(remove.ariaPressed, "false", "Escape elsewhere in the card disarms");
    const original = globalThis.performance;
    let now = 0;
    globalThis.performance = { now: () => now };
    remove.click();
    now = 5000;
    remove.click();
    assert.equal(remove.ariaPressed, "true", "an expired second click only rearms");
    globalThis.performance = original;
    view.control("A", "delete").click();
    assert.equal(remove.ariaPressed, "false", "arming a different row disarms B");
    remove.focus();
    assertSameNode(active(), view.control("B", "delete"));
    assert.deepEqual(calls, []);

    view.control("B", "delete").click();
    view.control("B", "delete").focus();
    view.control("B", "delete").click();
    const request = take("delete");
    assert.deepEqual(request.args.slice(0, 1), ["B"]);
    view.control("B", "delete").click();
    view.control("A", "rename").click();
    view.toggle();
    assert.deepEqual(names(), [], "a running delete is not sent twice, and starts nothing else");
    assert.equal(view.control("A", "new-name").hidden, true, "no rename starts while it runs");
    assert.equal(view.part("edit").ariaPressed, "true", "nor does edit mode end");
    request.resolve(changed("deleted"));
    await flush();
    assert.equal(view.status(), "");
    assertSameNode(active(), view.control("C", "rename"), "focus moves to the next row");
    await settle([sync("A"), sync("C")]);
    assert.deepEqual(view.names(), ["A", "C"]);

    view.control("C", "delete").click();
    view.control("C", "delete").focus();
    view.control("C", "delete").click();
    take("delete").resolve(changed("deleted"));
    await flush();
    assertSameNode(active(), view.part("edit"), "after the last row, focus moves to Edit presets");
    await settle([sync("A")]);

    view.control("A", "delete").click();
    view.control("A", "delete").click();
    take("delete").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(view.status(), "Could not confirm; the list shows what is saved.");
    assert.deepEqual(names(), ["read"], "an uncertain delete is reconciled by reading again");
    await settle([sync("A")]);
    view.control("A", "delete").click();
    view.control("A", "delete").click();
    take("delete").resolve(refused("not-found"));
    await flush();
    assert.equal(view.status(), "'A' no longer exists. The list shows what is saved.");
    await settle([sync("A")]);
    view.control("A", "delete").click();
    view.control("A", "delete").click();
    take("delete").reject(new BridgeCommandError("internal_error", "NamiSync could not complete the desktop action."));
    await flush();
    assert.equal(view.status(), NOT_CHANGED);
    assert.deepEqual(names(), ["read"], "a refused delete is followed by a read");

    // The next row is owed focus only at the delete's end: focus taken
    // elsewhere meanwhile is not pulled back by a later Refresh.
    await settle([sync("A"), sync("B")]);
    view.control("A", "delete").click();
    view.control("A", "delete").click();
    const away = globalThis.document.createElement("button");
    away.focus();
    take("delete").resolve(changed("deleted"));
    await flush();
    assertSameNode(active(), away, "focus elsewhere stays elsewhere");
    await settle([sync("B")]);
    view.part("refresh").focus();
    view.part("refresh").click();
    await settle([sync("B")]);
    assertSameNode(active(), view.part("refresh"), "a later Refresh keeps its focus");

    // Deleting this type's last preset ends edit mode: focus goes to Refresh.
    view.control("B", "delete").click();
    view.control("B", "delete").click();
    take("delete").resolve(changed("deleted"));
    await flush();
    await settle([inventory("Inv")]);
    assert.equal(view.part("edit").ariaPressed, "false", "nothing left to edit ends edit mode");
    assert.equal(view.part("edit").disabled, true);
    assert.equal(view.status(), "", "the final deletion is silent");
    assert.equal(active(), view.part("refresh"));
  },

  // Edit presets is off with nothing to edit: an empty type, an unread,
  // damaged or newer list, or a Setup that takes no input. Edit mode ends when
  // the list becomes one of these, unless an action is running.
  async "edit-states"() {
    let view = await editing();
    await answer("read", ready([inventory("Inv")]));
    assert.equal(view.part("edit").disabled, true, "no presets of this type");
    for (const state of ["damaged", "newer-version", "unavailable"]) {
      view = await edit([sync("Home")]);
      view.control("Home", "rename").click();
      assert.equal(active(), view.control("Home", "new-name"));
      view.part("refresh").click();
      if (state === "unavailable") {
        take("read").reject(new BridgeCommandError("internal_error", "NamiSync could not complete the desktop action."));
        await flush();
      } else {
        await answer("read", { state, presets: [] });
      }
      assert.equal(view.part("edit").ariaPressed, "false", `${state}: edit mode ends`);
      assert.equal(view.part("edit").disabled, true, `${state}: nothing to edit`);
      assert.equal(view.editRows().length, 0, `${state}: no row to rename or delete`);
      assert.equal(active(), view.part("refresh"), `${state}: focus moves from the open rename to Refresh`);
    }

    // A Setup that takes no input (a Create checking, a batch running) ends
    // edit mode, which does not return with it.
    view = await edit([sync("Home")]);
    view.control("Home", "delete").click();
    view.view.render({ ...view.context, editable: false });
    assert.equal(view.part("edit").ariaPressed, "false", "a Setup that takes no input leaves edit mode");
    assert.equal(view.part("edit").disabled, true);
    view.view.render(view.context);
    assert.equal(view.part("edit").disabled, false);
    assert.equal(view.part("edit").ariaPressed, "false", "and does not return to it");

    // A running rename keeps its row until its answer, which a Setup that
    // took no input meanwhile then ends.
    view.toggle();
    view.control("Home", "rename").click();
    view.control("Home", "new-name").value = "Trip";
    view.control("Home", "rename-save").click();
    const running = take("rename");
    view.view.render({ ...view.context, editable: false });
    assert.equal(view.part("edit").ariaPressed, "true", "a running rename keeps edit mode");
    assert.equal(view.control("Home", "new-name").hidden, false);
    assert.equal(view.control("Home", "new-name").disabled, true, "with its controls off");
    running.resolve(changed("renamed", "Trip"));
    await flush();
    assert.equal(view.status(), "");
    assert.equal(view.part("edit").ariaPressed, "false", "its answer ends edit mode in a Setup that takes no input");
  },

  // Outcomes belong to one visit to this task and kind in Setup.
  async "status-context"() {
    const view = await card();
    const taskA = view.context;
    const taskB = { ...view.context, model: { revision: 0 } };
    const both = [sync("P"), sync("Other", "elsewhere")];
    const settleBoth = () => settle(both);
    const applyRow = async (index) => {
      const preset = both[index];
      byClass(view.rows()[index], "nami-presets__select").click();
      await answer("apply", applied(preset, choice("source", "3"), choice("target", "4")));
      await settleBoth();
    };
    await settleBoth();
    await applyRow(0);
    assert.equal(view.status(), "");
    // New task: an empty Setup on a new model.
    view.view.render(taskB);
    assert.equal(view.status(), "", "a new task does not show the last task's apply");
    await settleBoth();
    await applyRow(1);
    assert.equal(view.status(), "");
    view.view.render(taskA);
    assert.equal(view.status(), "", "task A does not show what was applied in task B");
    await settleBoth();
    view.view.render(taskB);
    assert.equal(view.status(), "", "nor does task B show it again on return");
    await settleBoth();

    // Another kind: the message was said for Sync.
    await applyRow(0);
    view.view.render({ ...taskB, kind: "inventory", target: null });
    assert.equal(view.status(), "", "another kind does not show a Sync apply");
    view.view.render(taskB);
    assert.equal(view.status(), "", "nor does Sync again");

    const save = async (name) => {
      view.part("save-as").click();
      view.part("name").value = name;
      view.part("name-save").click();
      take("saveSync").resolve(changed("saved", name));
      await flush();
    };
    // Beside a later listing state: a newer file, an unreadable one.
    await save("One");
    await answer("read", ready([...both, sync("One")]));
    assert.deepEqual(names(), [], "the new name already has checked folders");
    assert.equal(view.status(), "");
    view.part("refresh").click();
    await answer("read", { state: "newer-version", presets: [] });
    assert.equal(view.status(), "");
    view.part("refresh").click();
    await settleBoth();
    await save("One");
    await settleBoth();
    assert.equal(view.status(), "");
    view.part("refresh").click();
    take("read").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(view.status(), "");

    // A failed reread and subsequent recovery preserve the write's outcome.
    view.part("refresh").click();
    await settleBoth();
    await save("One");
    take("read").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(view.status(), "");
    view.part("refresh").click();
    assert.equal(view.state(), "");
    assert.equal(view.status(), "");
    await settleBoth();
    assert.equal(view.status(), "");

    // A later list in the same state: a Refresh that lists something else.
    view.part("refresh").click();
    await settleBoth();
    await save("One");
    await settleBoth();
    view.part("refresh").click();
    await answer("read", ready([sync("P")]));
    await answer("probe", ready([syncState("P", "resolved", "resolved")]));
    assert.equal(view.status(), "");

    // A save started in one task and answered in another says nothing there.
    view.part("save-as").click();
    view.part("name").value = "Late";
    view.part("name-save").click();
    const late = take("saveSync");
    view.view.render(taskA);
    late.resolve(changed("saved", "Late"));
    await flush();
    assert.equal(view.status(), "", "a save answered after a task switch says nothing in the other task");
  },

  // A rename's reread can discover new folders saved elsewhere.
  async "edit-availability"() {
    const view = await edit([sync("Home"), sync("Away")]);
    view.control("Home", "rename").click();
    view.control("Home", "new-name").value = "Trip";
    view.control("Home", "rename-save").click();
    take("rename").resolve(changed("renamed", "Trip"));
    await flush();
    await answer("read", ready([sync("Trip"), sync("Away"), sync("Fresh", "elsewhere", "other")]));
    assert.deepEqual(names(), ["probe"], "the new folders in the listing trigger a check");
    view.toggle();
    assert.deepEqual(view.rows().map(labels), [["Checking…", "Checking…"], ["Checking…", "Checking…"],
      ["Checking…", "Checking…"]], "every row is checked again");
    await answer("probe", ready([syncState("Trip", "resolved", "resolved"), syncState("Away", "resolved", "resolved"),
      syncState("Fresh", "resolved", "offline", sync("Fresh", "elsewhere", "other"))]));
    assert.deepEqual(view.rows().map(labels), [["Online", "Online"], ["Online", "Online"], ["Online", "Offline"]],
      "a preset listed for the first time is checked too");
    assert.equal(byClass(view.rows()[0], "nami-presets__select").disabled, false, "the renamed row applies");
    assert.equal(byClass(view.rows()[2], "nami-presets__select").disabled, false, "offline rows still apply");
    view.view.render(view.context);
    assert.deepEqual(calls, [], "once probed, a render reads nothing");

    view.toggle();
    view.control("Away", "delete").click();
    view.control("Away", "delete").click();
    take("delete").resolve(changed("deleted"));
    await flush();
    await answer("read", ready([sync("Trip"), sync("Fresh", "elsewhere", "other")]));
    assert.deepEqual(names(), [], "deleting one row reuses the remaining checks");
    view.toggle();
    assert.deepEqual(view.rows().map(labels), [["Online", "Online"], ["Online", "Offline"]]);
    view.view.render(view.context);
    assert.deepEqual(calls, []);
  },

  // A visit ends even if a command is still running.
  async "status-owner"() {
    calls.length = 0;
    const { createActionRunner } = await modules.load("presets.js");
    const store = createPresetsStore();
    let paints = 0;
    let runner = null;
    runner = createActionRunner({ store, paint: () => { paints += 1; runner.show(); } });
    const { line } = runner;
    assert.ok(Object.isFrozen(runner));
    assert.deepEqual(Object.keys(runner).sort(), ["busy", "clear", "decline", "leave", "line", "run", "show"]);
    assert.equal(line.getAttribute("role"), "status");
    assert.ok(line.classList.contains("nami-presets__status"));
    const both = "Choose and check both folders first.";
    runner.decline("save", { name: "", kind: "sync" });
    assert.equal(paints, 1, "a message repaints its card");
    assert.equal(line.textContent, both);
    assert.equal(line.hidden, false);
    runner.leave();
    runner.show();
    assert.equal(line.textContent, "", "another task drops it");
    assert.equal(line.hidden, true);
    runner.decline("save", { name: "", kind: "inventory" });
    assert.equal(line.textContent, "Choose and check the root folder first.");
    runner.clear();
    assert.equal(line.textContent, "", "clearing repaints its card");

    // A run is said for the context it started in, from the action's texts.
    let delayed = null;
    const sending = deferred();
    const running = runner.run("save", { name: "N", kind: "sync" }, (onDelayed) => {
      delayed = onDelayed;
      return sending.promise;
    });
    assert.equal(runner.busy, true);
    assert.equal(line.hidden, true);
    runner.decline("save", { name: "", kind: "sync" });
    assert.equal(line.textContent, "", "nothing else is said while it runs");
    void runner.run("delete", { name: "N", kind: "sync" }, () => assert.fail("a second action is not sent"));
    delayed();
    assert.equal(line.textContent, "Saving 'N' is taking longer. Waiting for confirmation…");
    runner.leave();
    runner.show();
    delayed();
    assert.equal(line.textContent, "", "its delay is not said in another task");
    sending.resolve({ disposition: "saved", reason: null, name: "N", set_aside: null });
    await running;
    assert.equal(runner.busy, false);
    assert.equal(line.textContent, "", "nor its answer");
    runner.show();
    assert.equal(line.textContent, "", "a message dropped stays dropped");
    runner.decline("save", { name: "", kind: "sync" });
    delayed();
    assert.equal(line.textContent, both, "a delay after the answer says nothing");
  },

  async "edit-status"() {
    const view = await edit([sync("A"), sync("Gone")]);
    view.control("Gone", "delete").click();
    view.control("Gone", "delete").click();
    take("delete").resolve(changed("deleted"));
    await flush();
    await settle([sync("A")]);
    assert.equal(view.status(), "", "the reread confirms deletion without another message");
    assert.deepEqual(view.names(), ["A"]);
    view.part("refresh").click();
    assert.equal(view.status(), "");
    await settle([sync("A")]);
    assert.equal(view.status(), "", "a later listing preserves the outcome");

    view.control("A", "rename").click();
    view.control("A", "new-name").value = "B";
    view.control("A", "rename-save").click();
    take("rename").resolve(changed("renamed", "B"));
    await flush();
    await settle([sync("B")]);
    assert.equal(view.status(), "", "the new name is the success feedback");
    assert.deepEqual(view.names(), ["B"]);
    view.toggle();
    assert.equal(view.status(), "", "toggling edit mode clears the outcome");
    view.toggle();
    view.control("B", "rename").click();
    assert.equal(view.status(), "", "opening another rename clears it");
    view.control("B", "new-name").value = "C";
    view.control("B", "rename-save").click();
    await failReread(view, "rename", changed("renamed", "C"), "");

    const deleting = await edit([sync("Home")]);
    deleting.control("Home", "delete").click();
    deleting.control("Home", "delete").click();
    await failReread(deleting, "delete", changed("deleted"), "");
  },

  async "status-elsewhere"() {
    const view = await card();
    await settle([sync("A")]);
    view.part("save-as").click();
    view.part("name").value = "B";
    view.part("name-save").click();
    const saving = take("saveSync");
    // Setup is left before the save is answered; the answer and its read land
    // while it is hidden.
    view.view.suspend();
    saving.resolve(changed("saved", "B"));
    await flush();
    await settle([sync("A"), sync("B")]);
    view.view.render(view.context);
    assert.deepEqual(calls, []);
    assert.equal(view.status(), "", "a hidden answer stays silent on return");
    // Setup rendered for another task drops it, even while hidden.
    view.view.render({ ...view.context, visible: false, model: { revision: 0 } });
    view.view.render(view.context);
    assert.equal(view.status(), "", "a hidden visit to another task drops the save's answer");

    // A recovery started in one task and answered in another says nothing there.
    const other = await card();
    await answer("read", { state: "damaged", presets: [] });
    other.part("recover").click();
    const recovery = take("recover");
    other.view.render({ ...other.context, model: { revision: 0 } });
    recovery.resolve({ disposition: "set-aside", reason: null, name: null,
      set_aside: "presets.json.damaged-20261215T000000Z" });
    await flush();
    assert.equal(other.status(), "", "a recovery answered after a task switch says nothing in the other task");
  },

  // Every action words each failure class from one table: the desktop said a
  // folder choice expired, refused outright, the reply was not confirmed, or
  // the page refused it before sending. Each card's action uses its own.
  async "failure-texts"() {
    const { OUTCOMES } = await modules.load("presets.js");
    const CLASSES = ["expired", "rejected", "unconfirmed", "unsent"];
    const errors = {
      expired: () => new BridgeCommandError("slot_unavailable", "Folder choice expired."),
      rejected: () => new BridgeCommandError("internal_error", "NamiSync could not complete the desktop action."),
      unconfirmed: () => new BridgeTransportError("lost"),
      unsent: () => new TypeError("refused before sending"),
    };
    const NOT_CONFIRMED = "Could not confirm; the list shows what is saved.";
    const appliedRefused = "'Home' was not applied: the desktop refused it. The list was read again.";
    const appliedUnconfirmed = "'Home' was not applied: NamiSync could not confirm it. The list was read again.";
    const expected = {
      save: { expired: "Folder choice expired; reselect folders.", rejected: NOT_CHANGED, unconfirmed: NOT_CONFIRMED,
        unsent: "These options cannot be saved. Check the exclude filters in Setup." },
      rename: { expired: NOT_CHANGED, rejected: NOT_CHANGED, unconfirmed: NOT_CONFIRMED,
        unsent: "Use 1 to 64 characters, without control characters." },
      delete: { expired: NOT_CHANGED, rejected: NOT_CHANGED, unconfirmed: NOT_CONFIRMED, unsent: NOT_CHANGED },
      reorder: { expired: NOT_CHANGED, rejected: NOT_CHANGED, unconfirmed: NOT_CONFIRMED, unsent: NOT_CHANGED },
      recover: { expired: NOT_CHANGED, rejected: NOT_CHANGED, unconfirmed: NOT_CONFIRMED, unsent: NOT_CHANGED },
      apply: { expired: appliedRefused, rejected: appliedRefused, unconfirmed: appliedUnconfirmed,
        unsent: appliedUnconfirmed },
    };

    // The table is total: every action words delays, every class, its
    // refusals and every outcome its reply, install, current or reread names.
    assert.ok(Object.isFrozen(OUTCOMES));
    assert.deepEqual(Object.keys(OUTCOMES).sort(), Object.keys(expected).sort());
    const detail = { name: "Home", kind: "sync" };
    for (const [action, texts] of Object.entries(expected)) {
      const entry = OUTCOMES[action];
      assert.ok(Object.isFrozen(entry), action);
      const named = [...CLASSES, "refused", "delayed", "reply", ...(entry.reread ?? []), ...(entry.current ?? []),
        ...Object.entries(entry.install ?? {}).flat()];
      for (const name of named) assert.equal(typeof entry[name], "function", `${action} ${name}`);
      for (const failure of CLASSES) assert.equal(entry[failure](detail, null), texts[failure], `${action} ${failure}`);
      assert.equal(typeof entry.refused(detail, { reason: "damaged" }), "string", action);
    }
    assert.equal(OUTCOMES.save.unsent({ name: "x".repeat(257), kind: "sync" }),
      "Use 1 to 64 characters, without control characters.", "a name past its bound is the unsent save's guess");
    const local = await card();
    await settle([]);
    local.part("save-as").click();
    local.part("name").value = "x".repeat(257);
    globalThis.presetsProbe.refuseBeforeSend = "saveSync";
    local.part("name-save").click();
    delete globalThis.presetsProbe.refuseBeforeSend;
    await flush();
    assert.equal(local.status(), "Use 1 to 64 characters, without control characters.");
    assert.deepEqual(names(), [], "a synchronous validation failure sends nothing and needs no reconciliation");
    for (const [action, reason, text] of [
      ["save", "name-taken", `${NAME_TAKEN}, or rename or delete it with Edit presets.`],
      ["rename", "name-taken", `${NAME_TAKEN}.`],
      ["rename", "not-found", "'Home' no longer exists. The list shows what is saved."],
      ["delete", "not-found", "'Home' no longer exists. The list shows what is saved."],
      ["delete", "damaged", "Saved presets could not be read. Set the damaged file aside first."],
      ["recover", "placement", "Presets cannot be kept in this data folder."],
      ["apply", "not-found", "'Home' was not applied: it no longer exists."],
    ]) {
      assert.equal(OUTCOMES[action].refused(detail, { reason }), text, `${action} refused ${reason}`);
    }
    // A refused recovery says why.
    const refusedRecovery = await card();
    await answer("read", { state: "damaged", presets: [] });
    refusedRecovery.part("recover").click();
    await answer("recover", refused("placement"));
    assert.equal(refusedRecovery.status(), "Presets cannot be kept in this data folder.");
    // Each action words its own failure, and its own re-read keeps it.
    const drivers = {
      async save(error) {
        const view = await card();
        await answer("read", ready([]));
        view.part("save-as").click();
        view.part("name").value = "Home";
        view.part("name-save").click();
        take("saveSync").reject(error);
        await flush();
        const shown = view.status();
        await answer("read", ready([]));
        return [shown, view.status()];
      },
      async apply(error) {
        const view = await card();
        await answer("read", ready([sync("Home")]));
        await answer("probe", ready([syncState("Home", "resolved", "resolved")]));
        byClass(view.rows()[0], "nami-presets__select").click();
        take("apply").reject(error);
        await flush();
        const shown = view.status();
        await answer("read", ready([sync("Home")]));
        assert.deepEqual(names(), []);
        return [shown, view.status()];
      },
      async recover(error) {
        const view = await card();
        await answer("read", { state: "damaged", presets: [] });
        view.part("recover").click();
        take("recover").reject(error);
        await flush();
        const shown = view.status();
        await answer("read", { state: "damaged", presets: [] });
        return [shown, view.status()];
      },
      async rename(error) {
        const view = await edit([sync("Home")]);
        view.control("Home", "rename").click();
        view.control("Home", "new-name").value = "Trip";
        view.control("Home", "rename-save").click();
        take("rename").reject(error);
        await flush();
        const shown = view.status();
        await settle([sync("Home")]);
        return [shown, view.status()];
      },
      async reorder(error) {
        const view = await edit([sync("Home"), sync("Away")]);
        view.control("Home", "handle").dispatch("keydown", {key: "ArrowDown"});
        take("reorder").reject(error);
        await flush();
        const shown = view.status();
        await settle([sync("Home"), sync("Away")]);
        return [shown, view.status()];
      },
      async delete(error) {
        const view = await edit([sync("Home")]);
        view.control("Home", "delete").click();
        view.control("Home", "delete").click();
        take("delete").reject(error);
        await flush();
        const shown = view.status();
        await settle([sync("Home")]);
        return [shown, view.status()];
      },
    };
    for (const [driver, run] of Object.entries(drivers)) {
      const texts = expected[driver];
      for (const failure of CLASSES) {
        const [shown, kept] = await run(errors[failure]());
        assert.equal(shown, texts[failure], `${driver} ${failure}`);
        assert.equal(kept, texts[failure], `${driver} ${failure}: its own re-read keeps it`);
      }
    }
  },

  // Edits and rechecks change prerequisites but preserve feedback.
  async "status-form"() {
    let view = await card({ source: choice("source", "1", "unchecked") });
    await answer("read", ready([]));
    view.part("save-as").click();
    view.part("name").value = "Home";
    view.part("name-save").click();
    assert.equal(view.status(), "Choose and check both folders first.");
    assert.deepEqual(calls, [], "unchecked folders send nothing");
    const checked = { ...view.context, source: choice("source", "1") };
    view.view.render(checked);
    assert.equal(view.status(), "Choose and check both folders first.");
    view.part("name-save").click();
    take("saveSync").reject(new BridgeCommandError("slot_unavailable", "expired"));
    await flush();
    assert.equal(view.status(), "Folder choice expired; reselect folders.");
    view.view.render({ ...checked, target: choice("target", "3") });
    assert.equal(view.status(), "Folder choice expired; reselect folders.");

    view = await card({ kind: "inventory", source: choice("inventory", "5", "unchecked"), target: null });
    await answer("read", ready([]));
    view.part("save-as").click();
    view.part("name").value = "Root";
    view.part("name-save").click();
    assert.equal(view.status(), "Choose and check the root folder first.");
    view.context.model.revision += 1;
    view.view.render(view.context);
    assert.equal(view.status(), "Choose and check the root folder first.");

    // Enter and the blur on opening Save can check the same folder twice.
    view = await card();
    await answer("read", ready([]));
    view.part("save-as").click();
    view.part("name").value = "Home";
    view.part("name-save").click();
    view.view.render({ ...view.context, target: choice("target", "4") });
    take("saveSync").resolve(changed("saved", "Home"));
    await flush();
    await settle([sync("Home")]);
    assert.equal(view.status(), "");
    view.context.model.revision += 1;
    view.view.render(view.context);
    assert.equal(view.status(), "");

    // A refusal delayed past an edit, a folder recheck and another listing.
    for (const [answered, text] of [
      [(call) => call.resolve(refused("name-taken")), NAME_TAKEN],
      [(call) => call.reject(new BridgeTransportError("lost")), "Could not confirm; the list shows what is saved."],
      [(call) => call.reject(new BridgeCommandError("slot_unavailable", "expired")), "Folder choice expired; reselect folders."],
    ]) {
      view = await card();
      await answer("read", ready([]));
      view.part("save-as").click();
      view.part("name").value = "Home";
      view.part("name-save").click();
      const pending = take("saveSync");
      view.context.model.revision += 1;
      view.view.render({ ...view.context, source: choice("source", "4") });
      view.store.read();
      await settle([]);
      assert.equal(view.status(), "", "a folder check keeps the pending save silent");
      answered(pending);
      await flush();
      assert.ok(view.status().startsWith(text), `${text}: ${view.status()}`);
      await settle([]);
      assert.ok(view.status().startsWith(text));
      assert.equal(view.part("name").value, "Home");
      assert.deepEqual(names(), []);
      assert.equal(view.part("name-row").hidden, false, "an unsaved name stays editable");
    }

    // The host changes the form on purpose, as Setup does: it bumps the
    // revision and renders Setup again before it returns.
    view = await card();
    await settle([sync("Home")]);
    view.hooks.apply = (model) => {
      assert.equal(model, view.context.model);
      view.context.model.revision += 1;
      view.view.render(view.context);
    };
    byClass(view.rows()[0], "nami-presets__select").click();
    await answer("apply", applied(sync("Home"), choice("source", "3"), choice("target", "4")));
    assert.equal(view.applied.length, 1);
    assert.equal(view.status(), "",
      "apply's own change to the form keeps its answer");
    await settle([sync("Home")]);
    assert.equal(view.status(), "", "past its own re-read");
    view.hooks.apply = null;
    view.context.model.revision += 1;
    view.view.render(view.context);
    assert.equal(view.status(), "");
  },

  async "name-drafts"() {
    const { view, context, part, status } = await card();
    const other = { ...context, model: { revision: 0 }, source: choice("source", "3") };
    const field = part("name");
    await settle([]);
    part("save-as").click();
    field.value = "First";
    part("name-save").click();
    const saving = take("saveSync");
    view.render(other);
    await settle([]);
    assert.equal(part("name-row").hidden, true, "another task starts with its own editor");
    part("save-as").click();
    assert.equal(field.value, "");
    assert.equal(field.readOnly, false);
    field.value = "Second";
    view.render(context);
    await settle([]);
    assert.equal(field.value, "First");
    assert.equal(part("name-row").hidden, false);
    field.focus();
    saving.args[4]();
    assert.equal(status(), "", "a return cannot revive a delay");
    saving.resolve(changed("saved", "First"));
    await flush();
    await settle([sync("First")]);
    assert.equal(status(), "");
    assert.equal(active(), field);
    assert.equal(part("name-row").hidden, false, "the old save cannot close the restored editor");
    view.render(other);
    await settle([sync("First")]);
    assert.equal(field.value, "Second");
    part("name-save").click();
    const second = take("saveSync");
    assert.deepEqual(second.args.slice(0, 3), ["Second", slot("3"), slot("2")]);
    part("name-cancel").click();
    part("save-as").click();
    assert.equal(field.readOnly, false);
    second.resolve(changed("saved", "Second"));
    await flush();
    take("read").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(part("name-row").hidden, false, "the failed reread cannot close a reopened blank editor");
    assert.equal(active(), field);
    field.value = "Third";
    part("refresh").click();
    await settle([sync("First"), sync("Second")]);
    assert.equal(status(), "", "reopening the editor ended the earlier action");
    assert.equal(active(), field);
    assert.equal(field.value, "Third");
    assert.equal(part("name-row").hidden, false);
    part("name-save").click();
    const third = take("saveSync");
    view.render(context);
    await settle([sync("First"), sync("Second")]);
    field.focus();
    third.resolve(changed("saved", "Third"));
    await flush();
    take("read").reject(new BridgeTransportError("lost"));
    await flush();
    assert.equal(part("name-row").hidden, false, "a failed reread preserves another editor");
    assert.equal(field.value, "First");
    assert.equal(active(), field);
    assert.equal(part("name-save").disabled, true);
    field.dispatch("keydown", { key: "Enter" });
    assert.deepEqual(names(), []);
    part("refresh").click();
    await settle([sync("First"), sync("Second"), sync("Third")]);
    assert.equal(part("name-save").disabled, false);
    assert.equal(field.value, "First");
    part("name-save").click();
    context.model.revision += 1;
    view.render(context);
    await answer("saveSync", changed("saved", "First"));
    assert.equal(field.readOnly, true, "a confirmed save holds its place until reread");
    assert.equal(status(), "");
    await settle([sync("First")]);
    assert.equal(part("name-row").hidden, true, "the saved row replaces the editor");
    assertSameNode(active(), byClass(part("row"), "nami-presets__select"), "focus follows the confirmed row");
    assert.deepEqual(names(), []);
  },

  async "late-effects"() {
    const home = sync("Home");
    const view = await card();
    await settle([home]);
    const select = byClass(view.rows()[0], "nami-presets__select");
    const result = applied(home, choice("source", "3"), choice("target", "4"));
    select.click();
    view.view.render({ ...view.context, target: choice("target", "5") });
    await answer("apply", result);
    assert.deepEqual(view.applied, [], "a new folder choice alone invalidates Apply");
    assert.equal(view.status(), "'Home' was not applied: Setup changed meanwhile.");
    select.click();
    view.view.render({ ...view.context, model: { revision: 0 } });
    await settle([home]);
    view.view.render(view.context);
    await settle([home]);
    await answer("apply", result);
    assert.deepEqual(view.applied, [], "switching back cannot revive Apply");
    assert.equal(view.status(), "");
    await answer("read", ready([home]));
    assert.deepEqual(names(), []);

    for (const command of ["rename", "delete"]) {
      const editor = await edit([home, sync("Next")]);
      editor.control("Home", command).click();
      editor.control("Home", "new-name").value = "Trip";
      editor.control("Home", command === "rename" ? "rename-save" : "delete").click();
      editor.view.suspend();
      editor.view.render(editor.context);
      const refresh = editor.part("refresh");
      refresh.focus();
      await answer(command, command === "rename" ? changed("renamed", "Trip") : changed("deleted"));
      await settle(command === "rename" ? [sync("Trip"), sync("Next")] : [sync("Next")]);
      assert.equal(editor.status(), "");
      assert.equal(active(), refresh, command);
      assert.deepEqual(names(), []);
    }
  },

  async "status-late"() {
    const view = await card();
    await settle([sync("Home")]);
    const taskA = view.context;
    const taskB = { ...view.context, model: { revision: 0 } };
    view.part("save-as").click();
    view.part("name").value = "New";
    view.part("name-save").click();
    const saving = take("saveSync");
    view.view.render(taskB);
    await settle([sync("Home")]);
    saving.args[4]();
    assert.equal(view.status(), "", "a save's delay is not said in another task");
    saving.resolve(changed("saved", "New"));
    await flush();
    assert.equal(view.status(), "", "nor its answer");
    await settle([sync("Home"), sync("New")]);
    assert.equal(view.status(), "");

    view.view.render(taskA);
    await settle([sync("Home"), sync("New")]);
    byClass(view.rows()[0], "nami-presets__select").click();
    const applying = take("apply");
    view.view.render(taskB);
    await settle([sync("Home"), sync("New")]);
    applying.args[1]();
    assert.equal(view.status(), "", "an apply's delay is not said in another task");
    applying.resolve(applied(sync("Home"), choice("source", "3"), choice("target", "4")));
    await flush();
    assert.deepEqual(view.applied, [], "an answer for another task applies nothing");
    assert.equal(view.status(), "", "nor says anything there");
    await answer("read", ready([sync("Home"), sync("New")]));
    assert.deepEqual(names(), []);

    // Apply's feedback survives the edit while installation is refused.
    view.view.render(taskA);
    await settle([sync("Home"), sync("New")]);
    byClass(view.rows()[0], "nami-presets__select").click();
    const edited = take("apply");
    taskA.model.revision += 1;
    view.view.render(taskA);
    edited.args[1]();
    assert.equal(view.status(), "Applying 'Home' is taking longer…");
    edited.resolve(applied(sync("Home"), choice("source", "3"), choice("target", "4")));
    await flush();
    assert.deepEqual(view.applied, []);
    assert.equal(view.status(), "'Home' was not applied: Setup changed meanwhile.",
      "the answer that Setup changed is said for the edited form");

    // Edit mode: a delete delayed and answered after a task switch says
    // nothing there; a rename is about the list, so an edit of the form keeps
    // its delay and answer.
    const editView = await edit([sync("A"), sync("B")]);
    editView.control("A", "delete").click();
    editView.control("A", "delete").click();
    const deleting = take("delete");
    const taskC = { ...editView.context, model: { revision: 0 } };
    editView.view.render(taskC);
    deleting.args[1]();
    assert.equal(editView.status(), "", "a delete's delay is not said in another task");
    deleting.resolve(changed("deleted"));
    await flush();
    assert.equal(editView.status(), "", "nor its answer");
    // The new task's read is superseded by the delete's.
    await answer("read", ready([sync("B")]));
    await settle([sync("B")]);
    assert.equal(editView.status(), "");
    editView.toggle();
    editView.control("B", "rename").click();
    editView.control("B", "new-name").value = "C";
    editView.control("B", "rename-save").click();
    const renaming = take("rename");
    taskC.model.revision += 1;
    editView.view.render(taskC);
    assert.equal(editView.part("edit").ariaPressed, "true", "an edit of the form keeps edit mode");
    renaming.args[2]();
    assert.equal(editView.status(), "Renaming 'B' is taking longer. Waiting for confirmation…",
      "a rename's delay is said past an edit of the form");
    renaming.resolve(changed("renamed", "C"));
    await flush();
    assert.equal(editView.status(), "", "and its answer");
    await settle([sync("C")]);
    assert.equal(editView.status(), "", "past the read it asked for");
    assert.deepEqual(editView.names(), ["C"], "the list shows the truth");

    // A refused rename after an edit of the form (review R1): the refusal is
    // said and the name stays editable; another task then drops it.
    const refusedView = await edit([sync("Home"), sync("Away")]);
    refusedView.control("Home", "rename").click();
    refusedView.control("Home", "new-name").value = "away";
    refusedView.control("Home", "rename-save").click();
    const taken = take("rename");
    refusedView.context.model.revision += 1;
    refusedView.view.render(refusedView.context);
    taken.resolve({ disposition: "refused", reason: "name-taken", name: null, set_aside: null });
    await flush();
    assert.equal(refusedView.status(), `${NAME_TAKEN}.`, "a taken name is said past an edit of the form");
    assert.equal(refusedView.control("Home", "new-name").hidden, false, "and the name stays editable");
    await settle([sync("Home"), sync("Away")]);
    assert.equal(refusedView.status(), `${NAME_TAKEN}.`, "past the read it asked for");
    refusedView.view.render({ ...refusedView.context, model: { revision: 0 } });
    await settle([sync("Home"), sync("Away")]);
    assert.equal(refusedView.status(), "", "another task drops it");

    // A Refresh does not bring back progress or success feedback.
    const kept = await edit([sync("D")]);
    kept.control("D", "rename").click();
    kept.control("D", "new-name").value = "E";
    kept.control("D", "rename-save").click();
    const renamingKept = take("rename");
    kept.part("refresh").click();
    assert.equal(kept.status(), "", "a Refresh leaves the rename silent");
    renamingKept.resolve(changed("renamed", "E"));
    await flush();
    assert.equal(kept.status(), "", "and its answer");
    await answer("read", ready([sync("D")]));
    await settle([sync("E")]);
    assert.equal(kept.status(), "", "past the read it asked for");
  },

  // A host callback that throws is the page's fault, not a desktop outcome:
  // apply claims nothing, the error surfaces, and the card runs the next action.
  async "status-host"() {
    const surfaced = [];
    const listener = (reason) => surfaced.push(reason);
    process.on("unhandledRejection", listener);
    try {
      for (const hook of ["apply", "applied"]) {
        const view = await card();
        await settle([sync("Home")]);
        const bug = new Error(`host bug in ${hook}`);
        view.hooks[hook] = () => { throw bug; };
        byClass(view.rows()[0], "nami-presets__select").click();
        await answer("apply", applied(sync("Home"), choice("source", "3"), choice("target", "4")));
        await new Promise((resolve) => setImmediate(resolve));
        assert.deepEqual(surfaced.splice(0), [bug], `${hook}: the host's error surfaces`);
        assert.equal(view.status(), "", `${hook}: no outcome is claimed`);
        assert.deepEqual(calls, [], `${hook}: nothing else is sent`);
        view.hooks[hook] = null;
        byClass(view.rows()[0], "nami-presets__select").click();
        await answer("apply", applied(sync("Home"), choice("source", "3"), choice("target", "4")));
        assert.equal(view.status(), "",
          `${hook}: the card runs the next action`);
        assert.deepEqual(names(), ["read"], "the successful retry requested reconciliation");
      }
    } finally {
      process.off("unhandledRejection", listener);
    }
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
