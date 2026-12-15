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

function availabilityLabel(state) {
  return state === "online" ? "Online" : state === "offline" ? "Offline"
    : state === "unavailable" ? "Unavailable" : state === "checking" ? "Checking…" : "Could not check";
}

// The presets file's listing and each preset's availability. A refresh reads
// and then probes; refreshes asked for while one runs coalesce into one more
// run, and an older run's results never replace a newer request's.
export function createPresetsStore() {
  const listeners = new Set();
  let listing = "idle";
  let presets = [];
  let states = new Map();
  let raw = new Map();
  const reads = slot("presets-read");
  let running = false;
  let pending = false;

  const notify = () => listeners.forEach((listener) => listener());

  function refresh() {
    reads.renew();
    pending = true;
    if (listing === "idle" || listing === "unavailable") listing = "reading";
    for (const preset of presets) states.set(preset.name, "checking");
    notify();
    void run();
  }

  async function run() {
    if (running || !pending) return;
    pending = false;
    running = true;
    const current = lease(reads);
    try {
      const read = await bridge.readPresets();
      if (!current()) return;
      listing = read.state;
      presets = read.presets;
      states = new Map(presets.map((preset) => [preset.name, "checking"]));
      raw = new Map();
      notify();
      if (presets.length === 0) return;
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
        listing = "unavailable";
        presets = [];
        states = new Map();
        raw = new Map();
      }
    } finally {
      running = false;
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
  // uncertain change is reconciled.
  async function change(send) {
    try {
      return await send();
    } finally {
      refresh();
    }
  }

  return Object.freeze({
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    get listing() { return listing; },
    get presets() { return presets; },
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

function saveRefusal(reason, name, kind) {
  switch (reason) {
    case "name-taken":
      return `A preset named ${quoted(name)} exists. Choose another name, or rename or delete it in Settings.`;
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

function applyRefusal(reason, name) {
  if (reason === "not-found") return `${quoted(name)} was not applied: it no longer exists.`;
  if (reason === "placement") return `${quoted(name)} was not applied: presets cannot be kept in this data folder.`;
  if (reason === "newer-version") return `${quoted(name)} was not applied. Saved by a newer NamiSync; left untouched.`;
  return `${quoted(name)} was not applied: saved presets could not be read.`;
}

// The Setup card. onApplyPreset(application) receives a validated application
// of the clicked preset whose every location is resolved, only while Setup is
// as it was at the click; onApplied runs after it. A page showing several cards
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
  const status = document.createElement("p");
  const viewport = document.createElement("div");
  const table = document.createElement("div");
  const head = document.createElement("div");
  const headerRow = document.createElement("div");
  const body = document.createElement("div");
  const parts = new WeakMap();
  let context = null;
  let refreshedModel = null;
  let naming = false;
  let busy = false;
  let message = "";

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
  status.classList.add("nami-field__hint", "nami-presets__status");
  status.setAttribute("role", "status");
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
  card.append(header, nameRow, stateLine, recover, status, viewport);

  function button(text, classes) {
    const value = document.createElement("button");
    value.type = "button";
    value.classList.add(...classes.split(" "));
    render.renderText(value, text);
    return value;
  }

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
        if (select.ariaDisabled !== "true") void apply(parts.get(row).preset);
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
    for (const { location, availability: shown, state } of locations) {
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
      retained.folders.append(line);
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
          : listing === "unavailable" ? "Presets are unavailable. Use Refresh to try again."
            : listing === "reading" ? "Reading presets…" : "";
    render.renderText(stateLine, stateText);
    stateLine.hidden = stateText.length === 0;
    recover.hidden = listing !== "damaged";
    recover.disabled = !enabled;
    const savable = enabled && listing !== "damaged" && listing !== "newer-version";
    saveAs.disabled = !savable;
    saveAs.ariaExpanded = String(naming);
    refreshButton.disabled = !editable();
    if (naming && !savable && !busy) naming = false;
    nameRow.hidden = !naming;
    nameInput.disabled = !enabled;
    nameInput.readOnly = busy;
    nameSave.disabled = !enabled;
    render.renderText(status, message);
    status.hidden = message.length === 0;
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

  function say(text) {
    message = text;
    paint();
  }

  // Setup is unchanged since the click: the same form, not edited in place
  // (app.js bumps the form's revision on every edit), the same task type.
  function sameContext(token) {
    return context !== null && context.model === token.model && context.model?.revision === token.revision
      && context.kind === token.kind && editable();
  }

  async function apply(preset) {
    if (!editable() || busy || preset.kind !== context.kind) return;
    const locations = store.locationsOf(preset);
    if (!locations.every((item) => item.availability === "online")) return;
    const token = { model: context.model, revision: context.model?.revision, kind: context.kind };
    busy = true;
    say(`Applying ${quoted(preset.name)}…`);
    let text;
    try {
      const application = await store.apply(preset.name, () => {
        if (busy) say(`Applying ${quoted(preset.name)} is taking longer…`);
      });
      if (application.disposition === "refused") {
        text = applyRefusal(application.reason, preset.name);
        store.refresh();
      } else if (application.preset.name !== preset.name) {
        text = `${quoted(preset.name)} was not applied: presets changed meanwhile.`;
        store.refresh();
      } else {
        const choices = LOCATIONS[application.preset.kind].map((location) => [location, application[location]]);
        const failed = choices.find(([, choice]) => choice.state !== "resolved");
        if (failed !== undefined) {
          text = `${quoted(preset.name)} was not applied: its ${LOCATION_WORD[failed[0]].toLowerCase()} folder ${NOT_APPLIED[failed[1].state] ?? "is not available"}.`;
          store.refresh();
        } else if (application.preset.kind !== token.kind || !sameContext(token)) {
          text = `${quoted(preset.name)} was not applied: Setup changed meanwhile.`;
        } else {
          onApplyPreset(application);
          onApplied(application);
          text = application.preset.kind === "sync"
            ? `Applied ${quoted(preset.name)}. Folders and all options were replaced.`
            : `Applied ${quoted(preset.name)}. The root folder was replaced.`;
        }
      }
    } catch (_error) {
      text = `${quoted(preset.name)} was not applied: NamiSync could not confirm it. The list was read again.`;
      store.refresh();
    } finally {
      busy = false;
    }
    say(text);
  }

  function openNaming() {
    if (saveAs.disabled) return;
    naming = true;
    nameInput.value = "";
    say("");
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

  async function save() {
    if (!editable() || busy || !naming) return;
    const name = nameInput.value.trim();
    const kind = context.kind;
    let sending;
    if (kind === "sync") {
      const sourceId = resolvedChoice(context.source, "source");
      const targetId = resolvedChoice(context.target, "target");
      if (sourceId === null || targetId === null || context.options === null) {
        say("Choose and check both folders first.");
        return;
      }
      sending = (onDelayed) => store.saveSync(name, sourceId, targetId, context.options, onDelayed);
    } else {
      const rootId = resolvedChoice(context.source, "inventory");
      if (rootId === null) {
        say("Choose and check the root folder first.");
        return;
      }
      sending = (onDelayed) => store.saveInventory(name, rootId, onDelayed);
    }
    busy = true;
    say(`Saving ${quoted(name)}…`);
    let text;
    try {
      const result = await sending(() => {
        if (busy) say(`Saving ${quoted(name)} is taking longer. Waiting for confirmation…`);
      });
      if (result.disposition === "saved") {
        naming = false;
        text = `Saved ${quoted(result.name)}.`;
      } else {
        text = saveRefusal(result.reason, name, kind);
      }
    } catch (error) {
      text = error instanceof bridge.BridgeCommandError
        ? (error.code === "slot_unavailable" ? "Folder choice expired; reselect folders." : error.message)
        : error instanceof bridge.BridgeTransportError
          ? "Could not confirm; the list shows what is saved."
          // The wrapper refuses before sending: a name past its bound, or options.
          : saveRefusal(name.length > 256 || !name.isWellFormed() ? "name-invalid" : "options-invalid", name, kind);
    } finally {
      busy = false;
    }
    say(text);
    if (!naming) saveAs.focus();
  }

  async function recoverFile() {
    if (!editable() || busy || store.listing !== "damaged") return;
    busy = true;
    say("Setting the damaged file aside…");
    let text;
    try {
      const result = await store.recover(() => {
        if (busy) say("Setting the damaged file aside is taking longer…");
      });
      text = result.disposition === "set-aside"
        ? `Kept as ${render.visibleFilesystemText(result.set_aside)}. The list starts empty.`
        : saveRefusal(result.reason, "", context.kind);
    } catch (_error) {
      text = "Could not confirm; the list shows what is saved.";
    } finally {
      busy = false;
    }
    say(text);
  }

  saveAs.addEventListener("click", openNaming);
  nameCancel.addEventListener("click", closeNaming);
  nameSave.addEventListener("click", () => { void save(); });
  nameInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      void save();
    } else if (event.key === "Escape") {
      event.preventDefault();
      closeNaming();
    }
  });
  refreshButton.addEventListener("click", () => {
    if (editable()) store.refresh();
  });
  recover.addEventListener("click", () => { void recoverFile(); });
  const unsubscribe = store.subscribe(paint);

  // context: what Setup shows now: visible (an editable Setup), editable (its
  // controls take input), kind (sync or inventory), model (the Setup model,
  // whose change reads the presets again), source and target (its locations;
  // source is the root for inventory) and options.
  function renderCard(next) {
    context = next;
    if (editable() && context.model !== refreshedModel) {
      refreshedModel = context.model;
      store.refresh();
      return;
    }
    paint();
  }

  return Object.freeze({ element: card, render: renderCard, dispose: unsubscribe });
}
