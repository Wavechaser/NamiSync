// Saved presets (M2-B13b): one store of the presets file's listing and
// availability, and the Setup card that lists the selected task type's
// presets, applies one and saves Setup as one. The card renders itself from
// the store, as settings.js does; Setup passes it only its render context.
// Namespace imports of bridge.js and render.js, so a page probe that stubs
// them without the preset wrappers or visibleFilesystemText still links;
// nothing here uses either until a card renders.
import * as bridge from "./bridge.js";
import { createIcon } from "./icons.js";
import * as render from "./render.js";
import { createTree } from "./data_table.js";
import { lease, slot } from "./read_token.js";

const LOCATION_WORD = Object.freeze({ source: "Source", target: "Target", root: "Root" });
const LOCATIONS = Object.freeze({ sync: ["source", "target"], inventory: ["root"] });
// Why a location is not Online, for its row's title.
const STATE_REASON = Object.freeze({
  offline: "Its volume is not connected.",
  missing: "This folder no longer exists.",
  ambiguous: "This volume is mounted more than once.",
  changed: "A different volume is mounted there now.",
  not_directory: "This is no longer a folder.",
  reparse: "This folder is a link or junction.",
  placeholder: "This folder is a cloud placeholder.",
  remote: "This folder is on a network drive.",
  unsupported_volume: "This volume is not supported.",
});
// Why apply changed nothing: "its target folder …".
const NOT_APPLIED = Object.freeze({
  offline: "is offline",
  missing: "is missing",
  ambiguous: "is on a volume mounted more than once",
  changed: "is on a volume that changed",
  not_directory: "is no longer a folder",
});

const quoted = (name) => `'${render.visibleFilesystemText(name)}'`;

function availability(state) {
  return state === "resolved" ? "online"
    : state === "offline" || state === "missing" ? "offline"
      : state === undefined || state === null ? "unknown" : "unavailable";
}

// Availability belongs to a preset's kind and folders, not its name.
const foldersKey = (preset) => JSON.stringify([preset.kind, preset.source, preset.target, preset.root]);

function availabilityLabel(state) {
  return state === "online" ? "Online" : state === "offline" ? "Offline"
    : state === "unavailable" ? "Unavailable" : state === "checking" ? "Checking…" : "Could not check";
}

// The presets file's listing and each preset's availability. A refresh reads
// and then probes, unless every refresh it coalesced asked for the listing
// alone ({ probe: false }, for Settings, which shows no availability): then a
// preset whose kind and folders were listed before, under any name, keeps that
// availability; any other reads Could not check and leaves the store
// unchecked until a probing read is asked for, which Setup's card does when it
// renders.
// Refreshes asked for while one runs coalesce into one more run, and an older
// run's results never replace a newer request's.
export function createPresetsStore() {
  const listeners = new Set();
  let listing = "idle";
  let presets = [];
  let states = new Map();
  let raw = new Map();
  const reads = slot("presets-read");
  let running = false;
  let pending = false;
  let probeWanted = false;
  let unchecked = false;
  // A read asked for has not landed yet.
  let rereading = false;

  const notify = () => listeners.forEach((listener) => listener());

  function refresh({ probe = true } = {}) {
    reads.renew();
    pending = true;
    rereading = true;
    probeWanted ||= probe;
    // A probing read asked for settles the debt now: renders while it runs ask
    // for nothing more, and a superseded run hands its probe on (probeWanted).
    if (probe) unchecked = false;
    if (listing === "idle" || listing === "unavailable") listing = "reading";
    if (probe) for (const preset of presets) states.set(preset.name, "checking");
    notify();
    void run();
  }

  async function run() {
    if (running || !pending) return;
    pending = false;
    running = true;
    const probing = probeWanted;
    probeWanted = false;
    const current = lease(reads);
    try {
      const read = await bridge.readPresets();
      if (!current()) return;
      const before = new Map(presets.filter((preset) => states.has(preset.name))
        .map((preset) => [foldersKey(preset), preset.name]));
      rereading = false;
      listing = read.state;
      presets = read.presets;
      if (probing) {
        states = new Map(presets.map((preset) => [preset.name, "checking"]));
        raw = new Map();
      } else {
        const [kept, keptRaw] = [states, raw];
        const was = (preset) => before.get(foldersKey(preset));
        unchecked ||= presets.some((preset) => was(preset) === undefined);
        states = new Map(presets.map((preset) => [preset.name,
          was(preset) === undefined ? "unknown" : kept.get(was(preset))]));
        raw = new Map(presets.filter((preset) => was(preset) !== undefined)
          .map((preset) => [preset.name, keptRaw.get(was(preset))]));
      }
      notify();
      if (presets.length === 0 || !probing) return;
      try {
        const probe = await bridge.probePresets();
        if (!current()) return;
        const found = new Map(probe.presets.map((item) => [item.name, item]));
        // A probe of another kind under the same name leaves this kind's
        // states null, which reads as Could not check.
        for (const preset of presets) {
          raw.set(preset.name, found.get(preset.name) ?? null);
          states.set(preset.name, "probed");
        }
      } catch (_error) {
        if (current()) for (const preset of presets) states.set(preset.name, "unknown");
      }
    } catch (_error) {
      if (current()) {
        rereading = false;
        listing = "unavailable";
        presets = [];
        states = new Map();
        raw = new Map();
      }
    } finally {
      running = false;
      // A superseded run's probe is still owed to whoever asked for it.
      if (!current()) probeWanted ||= probing;
      if (current()) notify();
      if (pending) void run();
    }
  }

  // One preset's per-location availability: online, offline, unavailable,
  // checking or unknown, with the probed state behind each.
  function locationsOf(preset) {
    const state = states.get(preset.name) ?? "unknown";
    const item = raw.get(preset.name);
    return LOCATIONS[preset.kind].map((location) => {
      if (state !== "probed") return { location, availability: state, state: null };
      const probed = item === null || item === undefined ? undefined : item[`${location}_state`];
      return { location, availability: availability(probed), state: probed ?? null };
    });
  }

  // After every change attempt the list is read again, which is also how an
  // uncertain change is reconciled. Settings' renames and deletes read the
  // listing alone, as its own reads do.
  async function change(send, probe = true) {
    try {
      return await send();
    } finally {
      refresh({ probe });
    }
  }

  return Object.freeze({
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    get listing() { return listing; },
    get presets() { return presets; },
    // A listing-only read left some preset's availability unread.
    get unchecked() { return unchecked; },
    get rereading() { return rereading; },
    locationsOf,
    refresh,
    apply: (name, onDelayed) => bridge.applyPreset(name, onDelayed),
    saveSync: (name, sourceId, targetId, options, onDelayed) => {
      const sending = bridge.saveSyncPreset(name, sourceId, targetId, options, onDelayed);
      return change(() => sending);
    },
    saveInventory: (name, rootId, onDelayed) => {
      const sending = bridge.saveInventoryPreset(name, rootId, onDelayed);
      return change(() => sending);
    },
    rename: (name, newName, onDelayed) => {
      const sending = bridge.renamePreset(name, newName, onDelayed);
      return change(() => sending, false);
    },
    remove: (name, onDelayed) => {
      const sending = bridge.deletePreset(name, onDelayed);
      return change(() => sending, false);
    },
    recover: (onDelayed) => {
      const sending = bridge.recoverPresets(onDelayed);
      return change(() => sending);
    },
  });
}

let sharedStore = null;
export function presetsStore() {
  sharedStore ??= createPresetsStore();
  return sharedStore;
}

// Names match ignoring case, so a taken name may be spelled otherwise.
const NAME_TAKEN = "A preset with that name already exists (names ignore case). Choose another name";
const UNAVAILABLE = "Presets could not be read. Check that presets.json, beside settings.json, "
  + "is a readable file not in use by another program, then use Refresh.";
// A change the desktop refused outright: the list is read again after it.
const NOT_CHANGED = "Presets could not be changed. The list shows what is saved.";

function saveRefusal(reason, kind) {
  switch (reason) {
    case "name-taken": return `${NAME_TAKEN}, or rename or delete it in Settings.`;
    case "limit": return "At most 32 presets. Delete one in Settings.";
    case "name-invalid": return "Use 1 to 64 characters, without control characters.";
    case "location-unavailable":
      return kind === "sync"
        ? "A folder is no longer available. Check Source and Target in Setup."
        : "The root folder is no longer available. Check Root in Setup.";
    case "locations-overlap":
      return "Source and Target overlap. Choose folders that do not contain each other in Setup.";
    case "options-invalid": return "These options cannot be saved. Check the exclude filters in Setup.";
    case "damaged": return "Saved presets could not be read. Set the damaged file aside first.";
    case "newer-version": return "Saved by a newer NamiSync; left untouched.";
    case "placement": return "Presets cannot be kept in this data folder.";
    default: return "The presets changed. The list shows what is saved.";
  }
}

// A Sync preset's options in Setup's words, shortened, for one line under its
// folders: the deletion policy always, a switch only when on, then the
// filter count.
const FLAG_WORDS = Object.freeze([
  ["verify_after_execute", "Verify execution"],
  ["trash_on_update", "Replaced files to trash"],
  ["preserve_created", "Preserve creation time"],
  ["preserve_acl", "Preserve ACLs"],
  ["propagate_source_casing", "Use source casing"],
]);

function flagsText(flags) {
  const count = flags.filter_count;
  return [flags.deletion_policy === "additive" ? "Additive sync" : "Deleted files to trash",
    ...FLAG_WORDS.filter(([key]) => flags[key]).map(([, words]) => words),
    count === 0 ? "No filters" : count === 1 ? "1 filter" : `${count} filters`].join(" · ");
}

// A preset's folders, one line per location: volume-relative and marked; a
// Sync preset's options follow on one more line.
function appendFolders(container, preset) {
  for (const location of LOCATIONS[preset.kind]) {
    const line = document.createElement("span");
    const label = document.createElement("span");
    const value = document.createElement("span");
    const path = preset[location];
    line.classList.add("nami-presets__path");
    label.classList.add("nami-presets__path-label");
    value.classList.add("nami-presets__path-value");
    render.renderText(label, `${LOCATION_WORD[location]}: `);
    if (path === "") render.renderText(value, "(volume root)");
    else render.renderFilesystemText(value, path);
    line.title = path === "" ? "(volume root)" : render.visibleFilesystemText(path);
    line.append(label, value);
    container.append(line);
  }
  if (preset.kind !== "sync") return;
  const flags = document.createElement("span");
  const text = flagsText(preset.flags);
  flags.classList.add("nami-presets__flags");
  render.renderText(flags, text);
  flags.title = text;
  container.append(flags);
}

function button(text, classes) {
  const value = document.createElement("button");
  value.type = "button";
  value.classList.add(...classes.split(" "));
  render.renderText(value, text);
  return value;
}

function applyRefusal(reason, name) {
  if (reason === "not-found") return `${quoted(name)} was not applied: it no longer exists.`;
  if (reason === "placement") return `${quoted(name)} was not applied: presets cannot be kept in this data folder.`;
  if (reason === "newer-version") return `${quoted(name)} was not applied. Saved by a newer NamiSync; left untouched.`;
  return `${quoted(name)} was not applied: saved presets could not be read.`;
}

// The first of an application's locations that did not resolve, as
// [location, choice], if any.
const unresolved = (application) => LOCATIONS[application.preset.kind]
  .map((location) => [location, application[location]]).find(([, choice]) => choice.state !== "resolved");

// What failed when a preset action's bridge call threw: the desktop said a
// folder choice expired, or refused the command outright; the reply could not
// be confirmed (lost, timed out or malformed: bridge.js rejects a reply its
// validator refuses as a transport error); or the page refused it before
// sending. This is the only place that tells them apart.
function failureClass(error) {
  if (error instanceof bridge.BridgeCommandError) return error.code === "slot_unavailable" ? "expired" : "rejected";
  return error instanceof bridge.BridgeTransportError ? "unconfirmed" : "unsent";
}
const NOT_CONFIRMED = "Could not confirm; the list shows what is saved.";

// Every text a preset action's status says, and what its reply means. Each
// action has its progress and delayed texts, reply (the outcome a reply
// names), a text per outcome and per failure class (expired, rejected,
// unconfirmed, unsent), and optionally: declined (a local precondition its
// inputs failed), install (an outcome the card's install carries out, and the
// outcome it becomes when Setup is no longer as at the start or the host takes
// none), current (outcomes said for Setup as it is when said, within the task
// the action started in) and reread (outcomes after which the list is read
// again; save, rename, delete and recover read it again in the store). Texts
// take (detail, reply): detail is what the action was about ({ name, kind } or
// the preset), reply the desktop's answer, if any. Each change attempt reads
// the list again, so the texts point at the list.
export const OUTCOMES = Object.freeze({
  save: Object.freeze({
    declined: ({ kind }) => kind === "sync" ? "Choose and check both folders first."
      : "Choose and check the root folder first.",
    progress: ({ name }) => `Saving ${quoted(name)}…`,
    delayed: ({ name }) => `Saving ${quoted(name)} is taking longer. Waiting for confirmation…`,
    reply: (result) => result.disposition === "saved" ? "saved" : "refused",
    saved: (_detail, result) => `Saved ${quoted(result.name)}.`,
    refused: ({ kind }, { reason }) => saveRefusal(reason, kind),
    expired: () => "Folder choice expired; reselect folders.",
    rejected: () => NOT_CHANGED,
    unconfirmed: () => NOT_CONFIRMED,
    // The wrapper refuses before sending: a name past its bound, or options.
    unsent: ({ name, kind }) => saveRefusal(name.length > 256 || !name.isWellFormed() ? "name-invalid" : "options-invalid", kind),
  }),
  rename: Object.freeze({
    progress: ({ name }) => `Renaming ${quoted(name)}…`,
    delayed: ({ name }) => `Renaming ${quoted(name)} is taking longer. Waiting for confirmation…`,
    reply: (result) => result.disposition === "renamed" ? "renamed" : "refused",
    renamed: ({ name }, result) => `Renamed ${quoted(name)} to ${quoted(result.name)}.`,
    // In Settings, the name-taken refusal points nowhere else.
    refused: ({ name, kind }, { reason }) => reason === "name-taken" ? `${NAME_TAKEN}.`
      : reason === "not-found" ? `${quoted(name)} no longer exists. The list shows what is saved.`
        : saveRefusal(reason, kind),
    expired: () => NOT_CHANGED,
    rejected: () => NOT_CHANGED,
    unconfirmed: () => NOT_CONFIRMED,
    // The wrapper refuses before sending: the new name is past its bound.
    unsent: ({ kind }) => saveRefusal("name-invalid", kind),
  }),
  delete: Object.freeze({
    progress: ({ name }) => `Deleting ${quoted(name)}…`,
    delayed: ({ name }) => `Deleting ${quoted(name)} is taking longer. Waiting for confirmation…`,
    reply: (result) => result.disposition === "deleted" ? "deleted" : "refused",
    deleted: ({ name }) => `Deleted ${quoted(name)}.`,
    refused: ({ name, kind }, { reason }) => reason === "not-found"
      ? `${quoted(name)} no longer exists. The list shows what is saved.` : saveRefusal(reason, kind),
    expired: () => NOT_CHANGED,
    rejected: () => NOT_CHANGED,
    unconfirmed: () => NOT_CONFIRMED,
    unsent: () => NOT_CHANGED,
  }),
  recover: Object.freeze({
    progress: () => "Setting the damaged file aside…",
    delayed: () => "Setting the damaged file aside is taking longer…",
    reply: (result) => result.disposition === "set-aside" ? "setAside" : "refused",
    // What was kept, and that the new list is empty.
    setAside: (_detail, result) => `Kept as ${render.visibleFilesystemText(result.set_aside)}. The list starts empty.`,
    refused: ({ kind }, { reason }) => saveRefusal(reason, kind),
    expired: () => NOT_CHANGED,
    rejected: () => NOT_CHANGED,
    unconfirmed: () => NOT_CONFIRMED,
    unsent: () => NOT_CHANGED,
  }),
  apply: Object.freeze({
    progress: ({ name }) => `Applying ${quoted(name)}…`,
    delayed: ({ name }) => `Applying ${quoted(name)} is taking longer…`,
    reply: (application, preset) => application.disposition === "refused" ? "refused"
      // Another preset, or this one saved again with other folders.
      : application.preset.name !== preset.name || foldersKey(application.preset) !== foldersKey(preset) ? "changed"
        : unresolved(application) !== undefined ? "location" : "applied",
    install: Object.freeze({ applied: "stale" }),
    // Applied changed Setup on purpose; stale is about Setup's change itself.
    current: Object.freeze(["applied", "stale"]),
    // The rows show what is saved now, not what was listed at the click.
    reread: Object.freeze(["refused", "changed", "location", "applied", "expired", "rejected", "unconfirmed", "unsent"]),
    applied: ({ name }, application) => application.preset.kind === "sync"
      ? `Applied ${quoted(name)}. Folders and all options were replaced.`
      : `Applied ${quoted(name)}. The root folder was replaced.`,
    stale: ({ name }) => `${quoted(name)} was not applied: Setup changed meanwhile.`,
    changed: ({ name }) => `${quoted(name)} was not applied: presets changed meanwhile.`,
    location: ({ name }, application) => {
      const [location, choice] = unresolved(application);
      return `${quoted(name)} was not applied: its ${LOCATION_WORD[location].toLowerCase()} folder ${NOT_APPLIED[choice.state] ?? "is not available"}.`;
    },
    refused: ({ name }, { reason }) => applyRefusal(reason, name),
    expired: ({ name }) => `${quoted(name)} was not applied: the desktop refused it. The list was read again.`,
    rejected: ({ name }) => `${quoted(name)} was not applied: the desktop refused it. The list was read again.`,
    unconfirmed: ({ name }) => `${quoted(name)} was not applied: NamiSync could not confirm it. The list was read again.`,
    unsent: ({ name }) => `${quoted(name)} was not applied: NamiSync could not confirm it. The list was read again.`,
  }),
});

// A card's status line and the one runner of its preset actions: the only
// writer of the line, saying only OUTCOMES' texts. A card names an action,
// gives what it is about and its bridge call, and its non-text effects; it
// cannot word or place a message.
//
// task() names what the card shows (Setup: its model and type; Settings: the
// visit) and form() its form's revision, if any. A message is said for the
// context an action started in (a declined one: for the context now) and
// beside the listing it was said with; an action that read the list again is
// said beside the read it asked for, once that lands. Another context, or any
// later listing state or list, drops it, so it never shows beside a task, form,
// visit or list it was not about. The runner repaints the card (paint) on each
// message; the card's paint calls show once.
export function createActionRunner({ store, paint, task, form = () => null }) {
  const line = document.createElement("p");
  let message = "";
  let said = null;
  let running = null;
  line.classList.add("nami-field__hint", "nami-presets__status");
  line.setAttribute("role", "status");

  const context = () => Object.freeze({ task: Object.freeze([...task()]), form: form() });
  const sameTask = (one, other) => one.task.length === other.task.length
    && one.task.every((value, index) => value === other.task[index]);
  const same = (one, other) => sameTask(one, other) && one.form === other.form;

  function say(text, key) {
    message = text;
    said = { key, awaiting: store.rereading, listing: store.listing, presets: store.presets };
    paint();
  }

  function clear() {
    message = "";
    said = null;
    paint();
  }

  function show() {
    if (said !== null) {
      if (said.awaiting && !store.rereading) {
        said = { ...said, awaiting: false, listing: store.listing, presets: store.presets };
      }
      if (!same(said.key, context())
          || (!said.awaiting && (store.listing !== said.listing || store.presets !== said.presets))) {
        message = "";
        said = null;
      }
    }
    render.renderText(line, message);
    line.hidden = message.length === 0;
  }

  // Runs one action: name (an OUTCOMES entry), detail (what it is about),
  // send(onDelayed) (its bridge call), and effects: settle(outcome, reply), the
  // card's effects before its answer is said, and install(reply), which
  // carries out an installing outcome and returns false when the host took none.
  // One action runs at a time: another is refused while it runs. Only send's
  // failure is the desktop's: a throw from an effect drops the action's message
  // and rethrows.
  async function run(name, detail, send, effects = {}) {
    if (running !== null) return;
    const action = OUTCOMES[name];
    const ticket = {};
    let key = context();
    running = ticket;
    say(action.progress(detail), key);
    let reply = null;
    let failure = null;
    try {
      reply = await send(() => {
        if (running === ticket) say(action.delayed(detail), key);
      });
    } catch (error) {
      failure = failureClass(error);
    }
    try {
      let outcome = failure ?? action.reply(reply, detail);
      const fallback = action.install?.[outcome];
      if (fallback !== undefined && (!same(key, context()) || effects.install(reply) === false)) outcome = fallback;
      if (action.current?.includes(outcome) && sameTask(key, context())) key = context();
      effects.settle?.(outcome, reply);
      if (action.reread?.includes(outcome)) store.refresh();
      running = null;
      say(action[outcome](detail, reply), key);
    } catch (error) {
      running = null;
      if (said?.key === key) clear();
      throw error;
    }
  }

  return Object.freeze({
    line,
    show,
    clear,
    // A local precondition the action's inputs failed, said for now.
    decline(name, detail) {
      if (running === null) say(OUTCOMES[name].declined(detail), context());
    },
    run,
    get busy() { return running !== null; },
  });
}

// The Setup card. onApplyPreset(application) receives a validated application
// of the clicked preset whose every location is resolved, only while Setup is
// as it was at the click; it returns false when it changed nothing, and
// otherwise onApplied runs after it. A throw from either is the host's: the
// card says nothing of that apply and rethrows. A page showing several cards
// may give each its own store and dispose() of a card it drops.
export function createPresetsCard({ onApplyPreset, onApplied, store = presetsStore() }) {
  if (typeof onApplyPreset !== "function" || typeof onApplied !== "function") {
    throw new TypeError("createPresetsCard requires onApplyPreset and onApplied");
  }
  const card = document.createElement("section");
  const header = document.createElement("div");
  const heading = document.createElement("h2");
  const headerActions = document.createElement("div");
  const saveAs = button("Save as preset", "nami-button nami-button--subtle nami-presets__save-as");
  const refreshButton = button("", "nami-button nami-button--subtle nami-button--icon nami-presets__refresh");
  const nameRow = document.createElement("div");
  const nameLabel = document.createElement("label");
  const nameCaption = document.createElement("span");
  const nameInput = document.createElement("input");
  const nameSave = button("Save", "nami-button nami-button--primary nami-presets__name-save");
  const nameCancel = button("Cancel", "nami-button nami-presets__name-cancel");
  const stateLine = document.createElement("p");
  const recover = button("Set damaged file aside", "nami-button nami-presets__recover");
  // One card serves every task, so a message is said for the Setup it was
  // about: its model and type, and its form's revision.
  const status = createActionRunner({
    store, paint, task: () => [context?.model, context?.kind], form: () => context?.model?.revision,
  });
  const viewport = document.createElement("div");
  const table = document.createElement("div");
  const head = document.createElement("div");
  const headerRow = document.createElement("div");
  const body = document.createElement("div");
  const parts = new WeakMap();
  let context = null;
  let refreshedModel = null;
  let naming = false;

  card.classList.add("nami-card", "nami-setup__card", "nami-presets");
  header.classList.add("nami-presets__header");
  render.renderText(heading, "Presets");
  headerActions.classList.add("nami-presets__header-actions");
  refreshButton.title = "Refresh presets";
  refreshButton.ariaLabel = "Refresh presets";
  refreshButton.append(createIcon(document, "arrow-clockwise", "sm"));
  headerActions.append(saveAs, refreshButton);
  header.append(heading, headerActions);
  nameRow.classList.add("nami-presets__name-row");
  nameRow.hidden = true;
  nameLabel.classList.add("nami-presets__name-label");
  render.renderText(nameCaption, "Preset name");
  nameInput.classList.add("nami-input", "nami-presets__name");
  nameInput.type = "text";
  nameInput.autocomplete = "off";
  nameInput.spellcheck = false;
  nameLabel.append(nameCaption, nameInput);
  nameRow.append(nameLabel, nameSave, nameCancel);
  stateLine.classList.add("nami-field__hint", "nami-presets__state");
  viewport.classList.add("nami-table-scroll", "nami-presets__viewport");
  // As Recent pairs: the page owns the table and its header; the shared data
  // table owns the body's rows, keeping each preset's row by its name.
  table.classList.add("nami-table", "nami-table-layout", "nami-presets__table");
  table.setAttribute("role", "table");
  table.ariaLabel = "Presets";
  head.classList.add("nami-table__header", "nami-presets__head");
  head.setAttribute("role", "rowgroup");
  headerRow.classList.add("nami-presets__header-row");
  headerRow.setAttribute("role", "row");
  for (const text of ["Name", "Folders", "Availability"]) {
    const cell = document.createElement("div");
    cell.classList.add("nami-presets__heading");
    cell.setAttribute("role", "columnheader");
    render.renderText(cell, text);
    headerRow.append(cell);
  }
  head.append(headerRow);
  body.classList.add("nami-table__body");
  table.append(head, body);
  viewport.append(table);
  const rows = createTree(body, {
    mode: "row-action", slots: 5,
    rowKey: ({ preset }) => preset.name,
    decorateRow: decoratePreset,
  }, 56);
  card.append(header, nameRow, stateLine, recover, status.line, viewport);

  const editable = () => context !== null && context.visible && context.editable;

  function decoratePreset(row, { preset, locations, selectable, checking }, kept) {
    if (!kept) {
      const nameCell = document.createElement("div");
      const select = document.createElement("button");
      const name = document.createElement("span");
      const folders = document.createElement("div");
      const availabilityCell = document.createElement("div");
      row.classList.add("nami-presets__row");
      nameCell.classList.add("nami-presets__name-cell");
      select.type = "button";
      select.classList.add("nami-button", "nami-presets__select");
      select.dataset.rowAction = "";
      name.classList.add("nami-presets__name-value");
      select.append(name);
      nameCell.append(select);
      folders.classList.add("nami-presets__folders");
      availabilityCell.classList.add("nami-setup__availability-cell");
      row.append(nameCell, folders, availabilityCell);
      select.addEventListener("click", () => {
        if (select.ariaDisabled !== "true") apply(parts.get(row).preset);
      });
      parts.set(row, { select, name, folders, availabilityCell, preset });
    }
    const retained = parts.get(row);
    retained.preset = preset;
    row.dataset.presetKind = preset.kind;
    row.ariaDisabled = String(!selectable);
    retained.select.disabled = !selectable && !checking;
    retained.select.ariaDisabled = String(checking);
    render.renderFilesystemText(retained.name, preset.name);
    retained.select.title = render.visibleFilesystemText(preset.name);
    retained.select.ariaLabel = `Apply preset ${render.visibleFilesystemText(preset.name)}`;
    retained.folders.replaceChildren();
    retained.availabilityCell.replaceChildren();
    const reasons = [];
    appendFolders(retained.folders, preset);
    for (const { location, availability: shown, state } of locations) {
      const layout = document.createElement("span");
      const dot = document.createElement("span");
      const text = document.createElement("span");
      layout.classList.add("nami-setup__availability");
      layout.dataset.location = location;
      layout.dataset.availability = shown;
      dot.classList.add("nami-setup__availability-dot");
      dot.ariaHidden = "true";
      render.renderText(text, availabilityLabel(shown));
      layout.append(dot, text);
      retained.availabilityCell.append(layout);
      if (shown !== "online" && shown !== "checking") {
        const reason = shown === "unknown" ? "Availability could not be checked."
          : STATE_REASON[state] ?? "This folder is not available.";
        reasons.push(`${LOCATION_WORD[location]}: ${reason}`);
      }
    }
    row.title = reasons.join(" ");
  }

  function paint() {
    status.show();
    if (context === null || !context.visible) {
      card.hidden = true;
      return;
    }
    card.hidden = false;
    const active = card.ownerDocument?.activeElement ?? null;
    const focused = active !== null && card.contains(active) ? active : null;
    const kind = context.kind;
    // A running action is guarded by its handlers, not by disabling its
    // controls, so the control the user pressed keeps focus.
    const enabled = editable();
    const listing = store.listing;
    const shown = listing === "ready" ? store.presets.filter((preset) => preset.kind === kind) : [];
    rows.setRows(shown.map((preset) => {
      const locations = store.locationsOf(preset);
      const online = locations.every((item) => item.availability === "online");
      const checking = locations.every((item) => item.availability === "checking");
      return { preset, locations, selectable: enabled && online, checking: enabled && checking };
    }));
    viewport.hidden = shown.length === 0;
    const stateText = listing === "ready" && shown.length === 0
      ? (kind === "sync"
        ? "No Sync presets yet. Set folders and options, then Save as preset."
        : "No Integrity presets yet. Set a root folder, then Save as preset.")
      : listing === "damaged"
        ? (kind === "sync"
          ? "Saved presets could not be read. Recent pairs and Create still work. Set the damaged file aside to start a new list; it is kept, not deleted."
          : "Saved presets could not be read. Create still works. Set the damaged file aside to start a new list; it is kept, not deleted.")
        : listing === "newer-version" ? "Saved by a newer NamiSync; left untouched."
          : listing === "unavailable" ? UNAVAILABLE
            : listing === "reading" ? "Reading presets…" : "";
    render.renderText(stateLine, stateText);
    stateLine.hidden = stateText.length === 0;
    recover.hidden = listing !== "damaged";
    recover.disabled = !enabled;
    const savable = enabled && listing !== "damaged" && listing !== "newer-version" && listing !== "unavailable";
    saveAs.disabled = !savable;
    saveAs.ariaExpanded = String(naming);
    refreshButton.disabled = !editable();
    if (naming && !savable && !status.busy) naming = false;
    nameRow.hidden = !naming;
    nameInput.disabled = !enabled;
    nameInput.readOnly = status.busy;
    nameSave.disabled = !enabled;
    keepFocus(focused);
  }

  // A focused control this paint removed, hid or disabled hands focus to a
  // stable one: Save as preset after recovery or naming, otherwise Refresh.
  function keepFocus(focused) {
    if (focused === null || (card.contains(focused) && !focused.disabled && focused.checkVisibility())) return;
    const preferSave = focused === recover || nameRow.contains(focused);
    const target = [...(preferSave ? [saveAs] : []), refreshButton].find((control) => !control.disabled);
    target?.focus();
  }

  function apply(preset) {
    if (!editable() || preset.kind !== context.kind) return;
    if (!store.locationsOf(preset).every((item) => item.availability === "online")) return;
    void status.run("apply", preset, (onDelayed) => store.apply(preset.name, onDelayed), {
      // Only while Setup is as at the click (the runner checks its model, type
      // and revision) and still takes input; the host may refuse it unchanged.
      install(application) {
        if (!editable() || onApplyPreset(application) === false) return false;
        onApplied(application);
        return true;
      },
    });
  }

  function openNaming() {
    if (saveAs.disabled) return;
    naming = true;
    nameInput.value = "";
    status.clear();
    nameInput.focus();
  }

  function closeNaming() {
    if (!naming) return;
    naming = false;
    paint();
    saveAs.focus();
  }

  function resolvedChoice(location, purpose) {
    return location?.state === "resolved" && location.purpose === purpose
      && typeof location.choice_id === "string" ? location.choice_id : null;
  }

  function save() {
    if (!editable() || !naming) return;
    const name = nameInput.value.trim();
    const detail = { name, kind: context.kind };
    let send;
    if (detail.kind === "sync") {
      const sourceId = resolvedChoice(context.source, "source");
      const targetId = resolvedChoice(context.target, "target");
      const options = context.options;
      if (sourceId !== null && targetId !== null && options !== null) {
        send = (onDelayed) => store.saveSync(name, sourceId, targetId, options, onDelayed);
      }
    } else {
      const rootId = resolvedChoice(context.source, "inventory");
      if (rootId !== null) send = (onDelayed) => store.saveInventory(name, rootId, onDelayed);
    }
    if (send === undefined) {
      status.decline("save", detail);
      return;
    }
    void status.run("save", detail, send, {
      settle(outcome) {
        if (outcome === "saved") naming = false;
      },
    });
  }

  function recoverFile() {
    if (!editable() || store.listing !== "damaged") return;
    void status.run("recover", { name: null, kind: context.kind }, (onDelayed) => store.recover(onDelayed));
  }

  saveAs.addEventListener("click", openNaming);
  nameCancel.addEventListener("click", closeNaming);
  nameSave.addEventListener("click", save);
  nameInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      save();
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeNaming();
    }
  });
  refreshButton.addEventListener("click", () => {
    if (editable()) store.refresh();
  });
  recover.addEventListener("click", recoverFile);
  const unsubscribe = store.subscribe(paint);

  // context: what Setup shows now: visible (an editable Setup), editable (its
  // controls take input), kind (sync or inventory), model (the Setup model,
  // whose change reads the presets again, as does a store left unchecked by
  // Settings' listing-only reads), source and target (its locations;
  // source is the root for inventory) and options.
  function renderCard(next) {
    context = next;
    if (editable() && (context.model !== refreshedModel || store.unchecked)) {
      refreshedModel = context.model;
      store.refresh();
      return;
    }
    paint();
  }

  return Object.freeze({ element: card, render: renderCard, dispose: unsubscribe });
}

const KIND_LABEL = Object.freeze({ sync: "Sync", inventory: "Integrity" });

// The Settings section: every preset of both types, each renamed or deleted
// inline in its row, with the same recovery as Setup's card. It shares the
// store, so a change here repaints Setup's card and the other way round.
// open() reads the presets again (with their availability, which only
// Setup's card shows); dispose() stops painting from the store.
export function installPresetsSettings(section, { store = presetsStore() } = {}) {
  const header = document.createElement("div");
  const heading = document.createElement("h2");
  const refreshButton = button("", "nami-button nami-button--subtle nami-button--icon nami-presets__refresh");
  const stateLine = document.createElement("p");
  const recover = button("Set damaged file aside", "nami-button nami-presets__recover");
  // Each open() of Settings is a visit: a message is said for the visit its
  // action started in.
  let visit = 0;
  const status = createActionRunner({ store, paint, task: () => [visit] });
  const viewport = document.createElement("div");
  const table = document.createElement("div");
  const head = document.createElement("div");
  const headerRow = document.createElement("div");
  const body = document.createElement("div");
  const parts = new WeakMap();
  let editing = null;
  let focusName = null;
  let focusListed = null;

  header.classList.add("nami-presets-settings__header");
  render.renderText(heading, "Presets");
  refreshButton.title = "Refresh presets";
  refreshButton.ariaLabel = "Refresh presets";
  refreshButton.append(createIcon(document, "arrow-clockwise", "sm"));
  header.append(heading, refreshButton);
  stateLine.classList.add("nami-field__hint", "nami-presets__state");
  viewport.classList.add("nami-table-scroll", "nami-presets__viewport");
  table.classList.add("nami-table", "nami-table-layout", "nami-presets-settings__table");
  table.setAttribute("role", "table");
  table.ariaLabel = "Presets";
  head.classList.add("nami-table__header", "nami-presets__head");
  head.setAttribute("role", "rowgroup");
  headerRow.classList.add("nami-presets__header-row");
  headerRow.setAttribute("role", "row");
  for (const text of ["Type", "Name", "Folders", "Actions"]) {
    const cell = document.createElement("div");
    cell.classList.add("nami-presets__heading");
    cell.setAttribute("role", "columnheader");
    render.renderText(cell, text);
    headerRow.append(cell);
  }
  head.append(headerRow);
  body.classList.add("nami-table__body");
  table.append(head, body);
  viewport.append(table);
  const rows = createTree(body, {
    mode: "flat", slots: 5,
    rowKey: ({ preset }) => preset.name,
    decorateRow: decoratePreset,
  }, 56);
  section.classList.add("nami-presets-settings");
  section.replaceChildren(header, stateLine, recover, status.line, viewport);

  function decoratePreset(row, { preset, mode, enabled }, kept) {
    if (!kept) {
      const type = document.createElement("div");
      const nameCell = document.createElement("div");
      const name = document.createElement("span");
      const input = document.createElement("input");
      const folders = document.createElement("div");
      const actions = document.createElement("div");
      const rename = button("Rename", "nami-button nami-presets-settings__rename");
      const remove = button("Delete", "nami-button nami-presets-settings__delete");
      const question = document.createElement("span");
      const confirm = button("Delete", "nami-button nami-button--primary nami-presets-settings__confirm");
      const save = button("Save", "nami-button nami-button--primary nami-presets-settings__save");
      const cancel = button("Cancel", "nami-button nami-presets-settings__cancel");
      row.classList.add("nami-presets-settings__row");
      type.classList.add("nami-presets-settings__type");
      name.classList.add("nami-presets__name-value");
      input.classList.add("nami-input", "nami-presets-settings__name");
      input.type = "text";
      input.autocomplete = "off";
      input.spellcheck = false;
      nameCell.append(name, input);
      folders.classList.add("nami-presets__folders");
      question.classList.add("nami-presets-settings__question");
      actions.classList.add("nami-presets-settings__actions");
      actions.append(question, rename, remove, confirm, save, cancel);
      row.append(type, nameCell, folders, actions);
      const current = () => parts.get(row).preset;
      rename.addEventListener("click", () => begin(current(), "rename"));
      remove.addEventListener("click", () => begin(current(), "delete"));
      save.addEventListener("click", () => { renamePreset(current()); });
      confirm.addEventListener("click", () => { deletePreset(current()); });
      cancel.addEventListener("click", () => end(current()));
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          renamePreset(current());
        }
      });
      row.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || parts.get(row).mode === null) return;
        event.preventDefault();
        end(current());
      });
      parts.set(row, { type, name, input, folders, question, rename, remove, confirm, save, cancel, preset, mode });
    }
    const retained = parts.get(row);
    const marked = quoted(preset.name);
    retained.preset = preset;
    retained.mode = mode;
    row.dataset.presetKind = preset.kind;
    render.renderText(retained.type, KIND_LABEL[preset.kind]);
    render.renderFilesystemText(retained.name, preset.name);
    retained.name.title = render.visibleFilesystemText(preset.name);
    retained.name.hidden = mode === "rename";
    retained.input.hidden = mode !== "rename";
    retained.input.ariaLabel = `New name for ${marked}`;
    retained.folders.replaceChildren();
    appendFolders(retained.folders, preset);
    render.renderText(retained.question, `Delete ${marked}?`);
    retained.question.title = `Delete ${marked}?`;
    retained.question.hidden = mode !== "delete";
    retained.rename.hidden = mode !== null;
    retained.remove.hidden = mode !== null;
    retained.confirm.hidden = mode !== "delete";
    retained.save.hidden = mode !== "rename";
    retained.cancel.hidden = mode === null;
    retained.rename.ariaLabel = `Rename ${marked}`;
    retained.remove.ariaLabel = `Delete ${marked}`;
    retained.confirm.ariaLabel = `Delete ${marked}`;
    for (const control of [retained.rename, retained.remove, retained.confirm, retained.save, retained.input]) {
      control.disabled = !enabled;
    }
  }

  // The row control of a preset, by name, if it is listed.
  function controlOf(name, part) {
    const row = [...body.children].find((value) => parts.get(value)?.preset.name === name);
    return row === undefined ? null : parts.get(row)[part];
  }

  function paint() {
    const active = section.ownerDocument?.activeElement ?? null;
    const focused = active !== null && section.contains(active) ? active : null;
    const listing = store.listing;
    const presets = listing === "ready" ? store.presets : [];
    if (editing !== null && !status.busy && !presets.some((preset) => preset.name === editing.name)) editing = null;
    rows.setRows(presets.map((preset) => ({
      preset, mode: editing?.name === preset.name ? editing.mode : null, enabled: listing === "ready",
    })));
    viewport.hidden = presets.length === 0;
    const stateText = listing === "ready" && presets.length === 0 ? "No presets yet. Save one from Setup."
      : listing === "damaged"
        ? "Saved presets could not be read. Set the damaged file aside to start a new list; it is kept, not deleted. Setup still works without presets."
        : listing === "newer-version" ? "Saved by a newer NamiSync; left untouched."
          : listing === "unavailable" ? UNAVAILABLE
            : listing === "reading" ? "Reading presets…" : "";
    render.renderText(stateLine, stateText);
    stateLine.hidden = stateText.length === 0;
    recover.hidden = listing !== "damaged";
    status.show();
    keepFocus(focused);
  }

  // Focus follows the preset it was on: to a renamed row's Rename, to the row
  // after a deleted one; a focused control that vanished hands it to Refresh.
  // The aimed row is owed focus once: at the first paint that lists it, or
  // else until a re-read has painted, wherever focus is by then (a re-read can
  // land before or after the change's reply), so it never takes focus later.
  function aim(name) {
    focusName = name;
    focusListed = store.presets;
  }

  function keepFocus(focused) {
    const target = focusName === null ? null : controlOf(focusName, "rename");
    if (target !== null || store.presets !== focusListed) {
      focusName = null;
      if (focused !== null && target !== null && !target.disabled) {
        if (focused !== target) target.focus();
        return;
      }
    }
    if (focused === null) return;
    if (section.contains(focused) && !focused.disabled && focused.checkVisibility()) return;
    refreshButton.focus();
  }

  function begin(preset, mode) {
    if (status.busy || store.listing !== "ready") return;
    editing = { name: preset.name, mode };
    focusName = null;
    status.clear();
    const target = controlOf(preset.name, mode === "rename" ? "input" : "cancel");
    if (mode === "rename") target.value = preset.name;
    target.focus();
  }

  function end(preset) {
    if (status.busy || editing?.name !== preset.name) return;
    const mode = editing.mode;
    editing = null;
    paint();
    controlOf(preset.name, mode === "rename" ? "rename" : "remove")?.focus();
  }

  function renamePreset(preset) {
    if (editing?.name !== preset.name || editing.mode !== "rename") return;
    const newName = controlOf(preset.name, "input").value.trim();
    // The same name exactly is no change: nothing is sent or rewritten.
    if (newName === preset.name) {
      end(preset);
      return;
    }
    void status.run("rename", preset, (onDelayed) => store.rename(preset.name, newName, onDelayed), {
      settle(outcome, result) {
        if (outcome === "renamed") {
          editing = null;
          aim(result.name);
        } else if (outcome === "unconfirmed") {
          editing = null;
          aim(preset.name);
        } else if (outcome === "refused" && result.reason === "not-found") {
          // A refused name stays editable; a preset no longer listed does not.
          editing = null;
        }
      },
    });
  }

  function deletePreset(preset) {
    if (editing?.name !== preset.name || editing.mode !== "delete") return;
    const shown = [...body.children].map((row) => parts.get(row)?.preset.name).filter((name) => name !== undefined);
    const next = shown[shown.indexOf(preset.name) + 1] ?? null;
    void status.run("delete", preset, (onDelayed) => store.remove(preset.name, onDelayed), {
      settle() {
        editing = null;
        aim(next);
      },
    });
  }

  function recoverFile() {
    if (store.listing !== "damaged") return;
    void status.run("recover", { name: null, kind: null }, (onDelayed) => store.recover(onDelayed));
  }

  // Settings reads the listing alone: it shows no availability.
  const read = () => store.refresh({ probe: false });
  // Opening Settings starts a visit, dropping a message from an earlier one
  // before the read lands.
  function open() {
    visit += 1;
    read();
  }
  refreshButton.addEventListener("click", read);
  recover.addEventListener("click", recoverFile);
  const unsubscribe = store.subscribe(paint);
  paint();
  return Object.freeze({ open, dispose: unsubscribe });
}