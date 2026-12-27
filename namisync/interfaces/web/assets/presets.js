// Setup's Presets card displays the injected listing and owns editing and
// status. Only the command owner talks to the desktop.
import { createIcon } from "./icons.js";
import * as render from "./render.js";
import { createTree } from "./data_table.js";
import { ERROR_MESSAGES } from "./causes.js";

const LOCATION_WORD = Object.freeze({ source: "Source", target: "Target", root: "Root" });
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

function availabilityLabel(state) {
  return state === "online" ? "Online" : state === "offline" ? "Offline"
    : state === "unavailable" ? "Unavailable" : state === "checking" ? "Checking…" : "Could not check";
}

// Names match ignoring case, so a taken name may be spelled otherwise.
const NAME_TAKEN = "A preset with that name already exists (names ignore case). Choose another name";
const UNAVAILABLE = "Presets could not be read. Check that presets.json, beside settings.json, "
  + "is a readable file not in use by another program, then use Refresh.";
// A change the desktop refused outright: the list is read again after it.
const NOT_CHANGED = "Presets could not be changed. The list shows what is saved.";

function saveRefusal(reason, kind) {
  switch (reason) {
    case "name-taken": return `${NAME_TAKEN}, or rename or delete it with Edit presets.`;
    case "limit": return "At most 32 presets. Delete one with Edit presets.";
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

// Keep the complete option summary available even for switches without a glyph.
function indicators(flags) {
  const strip = render.element("span", "nami-presets__flags");
  strip.setAttribute("role", "img");
  function flag(icon, active, title) {
    const item = render.element("span", "nami-presets__flag");
    item.dataset.active = String(active);
    item.title = title;
    item.append(createIcon(document, active ? `${icon}-filled` : icon, "sm"));
    strip.append(item);
    return item;
  }
  const verify = flags.verify_after_execute;
  const additive = flags.deletion_policy === "additive";
  const policy = additive ? "Additive sync" : "Deleted files to trash";
  const count = flags.filter_count;
  const filters = count === 0 ? "No filters" : count === 1 ? "1 filter" : `${count} filters`;
  flag(verify ? "arrow-sync-checkmark" : "arrow-sync", verify, verify ? "Verify execution" : "Verify execution off");
  flag(additive ? "document-add" : "delete", additive, policy);
  flag("archive-arrow-back", flags.trash_on_update,
    flags.trash_on_update ? "Replaced files to trash" : "Replaced files to trash off");
  const counter = document.createElement("span");
  render.renderText(counter, String(count));
  flag("filter", count > 0, filters).append(counter);
  strip.title = [policy, verify && "Verify execution", flags.trash_on_update && "Replaced files to trash",
    flags.preserve_created && "Preserve creation time", flags.preserve_acl && "Preserve ACLs",
    flags.propagate_source_casing && "Use source casing", filters].filter(Boolean).join(" · ");
  strip.ariaLabel = strip.title;
  return strip;
}

// Split at a grapheme boundary. Flex layout trims the middle on resize.
const graphemes = new Intl.Segmenter();
function appendFolder(container, location, path, volume = null) {
  const line = render.element("span", "nami-presets__path");
  const value = render.element("span", "nami-presets__path-value");
  line.setAttribute("role", "group");
  line.ariaLabel = LOCATION_WORD[location];
  if (location === "root") {
    const label = document.createElement("span");
    render.renderText(label, `${LOCATION_WORD.root}: `);
    line.append(label);
  }
  if (volume) {
    const disk = render.element("span", "nami-presets__volume nami-volume-badge");
    const name = document.createElement("span");
    const serial = document.createElement("span");
    render.renderFilesystemText(name, render.volumeLabel(volume));
    render.renderFilesystemText(serial, volume.volume_serial);
    disk.append(name, serial);
    value.append(disk);
    path = path ? "\\" + path + "\\" : "\\";
  }
  const relative = render.element("span", "nami-presets__relative");
  const start = render.element("span", "nami-presets__path-start");
  const end = render.element("span", "nami-presets__path-end");
  const tail = document.createElement("span");
  const middle = graphemes.segment(path).containing(Math.ceil(path.length / 2))?.index ?? path.length;
  render.renderFilesystemText(start, (volume ? " " : "") + path.slice(0, middle));
  render.renderFilesystemText(tail, path.slice(middle));
  end.append(tail);
  relative.append(start, end);
  value.append(relative);
  line.title = line.ariaLabel + ": " + render.visibleFilesystemText(volume ? render.volumeText(volume) + " " + path : path);
  line.append(value);
  container.append(line);
}

function appendFolders(container, preset, locations) {
  for (const item of locations) appendFolder(container, item.location, preset[item.location], item);
  if (preset.kind === "sync") container.append(indicators(preset.flags));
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
const unresolved = (application) => Object.keys(LOCATION_WORD)
  .map((location) => [location, application[location]]).find(([, choice]) => choice !== null && choice.state !== "resolved");

const NOT_CONFIRMED = "Could not confirm; the list shows what is saved.";

// Every text a preset action's status says, and what its reply means. Each
// action has its delayed text, reply (the outcome a reply
// names), a text per outcome and per failure class (expired, rejected,
// unconfirmed, unsent), and optionally: declined (a local precondition its
// inputs failed), install (an outcome the card's install carries out, and the
// outcome it becomes when Setup is no longer as at the start or the host takes
// none), and reread (when Apply should reread the listing). Texts
// take (detail, reply): detail is what the action was about ({ name, kind } or
// the preset), reply the desktop's answer, if any. Each change attempt reads
// the list again, so the texts point at the list.
export const OUTCOMES = Object.freeze({
  save: Object.freeze({
    declined: ({ kind }) => kind === "sync" ? "Choose and check both folders first."
      : "Choose and check the root folder first.",
    delayed: ({ name }) => `Saving ${quoted(name)} is taking longer. Waiting for confirmation…`,
    reply: (result) => result.disposition === "saved" ? "saved" : "refused",
    saved: () => "",
    refused: ({ kind }, { reason }) => saveRefusal(reason, kind),
    install: Object.freeze({ choiceChanged: "stale" }),
    choiceChanged: (_, { code }) => ERROR_MESSAGES[code],
    stale: () => "",
    expired: () => "Folder choice expired; reselect folders.",
    rejected: () => NOT_CHANGED,
    unconfirmed: () => NOT_CONFIRMED,
    // The wrapper refuses before sending: a name past its bound, or options.
    unsent: ({ name, kind }) => saveRefusal(name.length > 256 || !name.isWellFormed() ? "name-invalid" : "options-invalid", kind),
  }),
  rename: Object.freeze({
    delayed: ({ name }) => `Renaming ${quoted(name)} is taking longer. Waiting for confirmation…`,
    reply: (result) => result.disposition === "renamed" ? "renamed" : "refused",
    renamed: () => "",
    // Renaming in edit mode, the name-taken refusal points nowhere else.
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
    delayed: ({ name }) => `Deleting ${quoted(name)} is taking longer. Waiting for confirmation…`,
    reply: (result) => result.disposition === "deleted" ? "deleted" : "refused",
    deleted: () => "",
    refused: ({ name, kind }, { reason }) => reason === "not-found"
      ? `${quoted(name)} no longer exists. The list shows what is saved.` : saveRefusal(reason, kind),
    expired: () => NOT_CHANGED,
    rejected: () => NOT_CHANGED,
    unconfirmed: () => NOT_CONFIRMED,
    unsent: () => NOT_CHANGED,
  }),
  reorder: Object.freeze({
    delayed: () => "Saving the preset order is taking longer. Waiting for confirmation…",
    reply: (result) => result.disposition === "reordered" ? "reordered" : "refused",
    reordered: () => "",
    refused: ({ kind }, { reason }) => reason === "order-changed"
      ? "The preset order changed. Review the refreshed list and try again." : saveRefusal(reason, kind),
    expired: () => NOT_CHANGED,
    rejected: () => NOT_CHANGED,
    unconfirmed: () => NOT_CONFIRMED,
    unsent: () => NOT_CHANGED,
  }),
  recover: Object.freeze({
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
    delayed: ({ name }) => `Applying ${quoted(name)} is taking longer…`,
    reply: (application, preset) => application.disposition === "refused" ? "refused"
      // Another preset, or this one saved again with other folders.
      : application.preset.name !== preset.name || application.preset.folders_key !== preset.folders_key ? "changed"
        : unresolved(application) !== undefined ? "location" : "applied",
    install: Object.freeze({ applied: "stale" }),
    // The rows show what is saved now, not what was listed at the click.
    reread: Object.freeze(["refused", "changed", "location", "applied", "expired", "rejected", "unconfirmed", "unsent"]),
    applied: () => "",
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

// Leaving the editor retires feedback and local effects. The store
// still reconciles every dispatched write.
export function createActionRunner({ store, paint }) {
  const line = document.createElement("p");
  let message = "";
  let running = null;
  line.classList.add("nami-field__hint", "nami-presets__status");
  line.setAttribute("role", "status");

  function say(text) {
    message = text;
    paint();
  }

  function show() {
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
    const ticket = { retired: false };
    running = ticket;
    say("");
    let reply = null;
    let failure = null;
    try {
      reply = await send(() => {
        if (running === ticket && !ticket.retired) say(action.delayed(detail));
      });
    } catch (error) {
      failure = store.failureClass(error, name);
      if (failure === "choiceChanged") reply = { code: error.code };
    }
    try {
      let outcome = failure ?? action.reply(reply, detail);
      const fallback = action.install?.[outcome];
      if (!ticket.retired && fallback !== undefined && effects.install(reply) === false) outcome = fallback;
      if (!ticket.retired) effects.settle?.(outcome, reply);
      if (action.reread?.includes(outcome)) store.read();
      if (!ticket.retired) message = action[outcome](detail, reply);
    } catch (error) {
      message = "";
      throw error;
    } finally {
      running = null;
      paint();
    }
  }

  return Object.freeze({
    line,
    show,
    clear() { say(""); },
    leave() {
      if (running) running.retired = true;
      message = "";
    },
    // A local precondition the action's inputs failed, said for now.
    decline(name, detail) {
      if (running === null) say(OUTCOMES[name].declined(detail));
    },
    run,
    get busy() { return running !== null; },
  });
}

// A presets table as Recent pairs': the card owns the table and its header;
// the shared data table owns the body's rows, keeping each preset's row by its
// name.
function presetsTable(headings) {
  const viewport = document.createElement("div");
  const table = document.createElement("div");
  const head = document.createElement("div");
  const headerRow = document.createElement("div");
  const body = document.createElement("div");
  viewport.classList.add("nami-table-scroll", "nami-presets__viewport");
  table.classList.add("nami-table", "nami-table-layout", "nami-presets__table");
  table.setAttribute("role", "table");
  table.ariaLabel = "Presets";
  head.classList.add("nami-table__header", "nami-presets__head");
  head.setAttribute("role", "rowgroup");
  headerRow.classList.add("nami-presets__header-row");
  headerRow.setAttribute("role", "row");
  for (const text of headings) {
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
  return { viewport, table, body };
}

function iconButton(icon, classes) {
  const value = button("", `nami-button nami-button--clear nami-icon-button nami-presets__action ${classes}`);
  value.append(createIcon(document, icon, "sm"));
  return value;
}

function nameEditor(inputClass, saveClass, cancelClass, commit, discard) {
  const input = document.createElement("input");
  input.classList.add("nami-input", inputClass);
  input.type = "text";
  input.autocomplete = "off";
  input.spellcheck = false;
  const save = iconButton("save", saveClass);
  const cancel = iconButton("dismiss", cancelClass);
  save.ariaLabel = save.title = "Save";
  cancel.ariaLabel = cancel.title = "Cancel";
  save.addEventListener("click", commit);
  cancel.addEventListener("click", discard);
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== "Escape") return;
    event.preventDefault();
    if (event.key === "Enter") commit();
    else discard();
  });
  return { input, save, cancel };
}

function paintPressed(control, glyph, pressed) {
  if (control.ariaPressed === String(pressed)) return;
  control.ariaPressed = String(pressed);
  control.replaceChildren(createIcon(document, pressed ? `${glyph}-filled` : glyph, "sm"));
}

const DELETE_CONFIRM_MS = 5000;

// The Setup card. onApplyPreset(application, model) receives a validated application
// of the clicked preset whose every location is resolved, only while Setup is
// as it was at the click; it returns false when it changed nothing, and
// otherwise onApplied runs after it. A throw from either is the host's: the
// card says nothing of that apply and rethrows. A page showing several cards
// may give each its own store and dispose() of a card it drops.
//
// Edit presets (a toggle beside Refresh) swaps the table for one whose last
// column holds each row's Rename and Delete: rename edits the name inline,
// delete asks inline. While editing, rows are not applied and Setup is not
// saved; leaving edit mode, another task or type, or a list with nothing to
// edit closes an open rename or delete.
export function createPresetsCard({ onApplyPreset, onApplied, onChoiceChanged, store }) {
  if (typeof onApplyPreset !== "function" || typeof onApplied !== "function") {
    throw new TypeError("createPresetsCard requires onApplyPreset and onApplied");
  }
  const card = document.createElement("section");
  const header = document.createElement("div");
  const heading = document.createElement("h2");
  const headerActions = document.createElement("div");
  const saveAs = button("Save preset", "nami-button nami-presets__save-as");
  const editButton = iconButton("edit", "nami-presets__edit");
  const refreshButton = iconButton("arrow-clockwise", "nami-presets__refresh");
  const nameRow = document.createElement("div");
  const nameCell = document.createElement("div");
  const draftFolders = document.createElement("div");
  const draftActions = document.createElement("div");
  const { input: nameInput, save: nameSave, cancel: nameCancel } = nameEditor(
    "nami-presets__name", "nami-presets__name-save", "nami-presets__name-cancel", save, closeNaming);
  const stateLine = document.createElement("p");
  const recover = button("Set damaged file aside", "nami-button nami-presets__recover");
  const drafts = { sync: new WeakMap(), inventory: new WeakMap() };
  const status = createActionRunner({ store, paint });
  const list = presetsTable(["Name", "Folders", "Availability"]);
  const edit = presetsTable(["Name", "Folders", "Actions"]);
  const parts = new WeakMap();
  let context = null;
  let refreshedModel = null;
  let naming = false;
  let savedRow = null;
  // Edit mode, the row whose rename or delete is open in it, and the row owed
  // focus after a change.
  let editMode = false;
  let editing = null;
  let drag = null;
  let focusName = null;
  let focusListed = null;

  card.classList.add("nami-card", "nami-setup__card", "nami-presets");
  header.classList.add("nami-presets__header");
  render.renderText(heading, "Presets");
  headerActions.classList.add("nami-presets__header-actions");
  editButton.title = "Edit presets";
  editButton.ariaLabel = "Edit presets";
  refreshButton.title = "Refresh presets";
  refreshButton.ariaLabel = "Refresh presets";
  headerActions.append(editButton, refreshButton);
  const feedback = document.createElement("div");
  feedback.classList.add("nami-presets__feedback");
  feedback.append(status.line, stateLine);
  header.append(heading, feedback, headerActions);
  nameRow.classList.add("nami-presets__name-row", "nami-data-table__row");
  nameRow.setAttribute("role", "row");
  nameRow.hidden = true;
  nameInput.ariaLabel = "Preset name";
  nameCell.classList.add("nami-presets__edit-name");
  nameCell.append(nameInput);
  draftFolders.classList.add("nami-presets__folders");
  draftActions.classList.add("nami-presets__edit-actions");
  draftActions.append(nameSave, nameCancel);
  for (const cell of [nameCell, draftFolders, draftActions]) {
    cell.setAttribute("role", "cell");
    cell.classList.add("nami-data-table__cell");
    nameRow.append(cell);
  }
  stateLine.classList.add("nami-field__hint", "nami-presets__state");
  edit.viewport.classList.add("nami-presets__edit-viewport");
  const rows = createTree(list.body, {
    mode: "row-action", slots: 5,
    rowKey: ({ preset }) => preset.name,
    decorateRow: decoratePreset,
  }, 56);
  // The table inserts saved rows before this editor and appends fillers after it.
  list.body.append(nameRow);
  const editRows = createTree(edit.body, {
    mode: "flat", slots: 5,
    rowKey: ({ preset }) => preset.name,
    decorateRow: decorateEditRow,
  }, 56);
  card.append(header, recover, list.viewport, edit.viewport);

  const editable = () => context !== null && context.visible && context.editable;

  function decoratePreset(row, { preset, locations, selectable }, kept) {
    row.dataset.shellId = preset.shell_id;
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
      select.addEventListener("click", () => apply(parts.get(row).preset));
      parts.set(row, { select, name, folders, availabilityCell, preset });
    }
    const retained = parts.get(row);
    retained.preset = preset;
    row.dataset.presetKind = preset.kind;
    row.ariaDisabled = String(!selectable);
    retained.select.disabled = !selectable;
    render.renderFilesystemText(retained.name, preset.name);
    retained.select.title = render.visibleFilesystemText(preset.name);
    retained.select.ariaLabel = `Apply preset ${render.visibleFilesystemText(preset.name)}`;
    retained.folders.replaceChildren();
    retained.availabilityCell.replaceChildren();
    const reasons = [];
    appendFolders(retained.folders, preset, locations);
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

  function movePreset(from, to) {
    if (!editMode || !editable() || editing || status.busy || from === to) return;
    const kind = context.kind;
    const names = [...edit.body.children].filter(row => parts.has(row)).map(row => parts.get(row).preset.name);
    if (from < 0 || from >= names.length || to < 0 || to >= names.length) return;
    void status.run("reorder", {kind}, onDelayed => store.reorder(kind, names, from, to, onDelayed));
  }

  // The gap is in the original list. Removing the source shifts later gaps
  // up by one. Only the marker moves until the store publishes its reread.
  function startDrag(event, handle, row) {
    if (drag || event.button !== 0 || !event.isPrimary || handle.ariaDisabled === "true") return;
    const {pointerId} = event;
    const body = edit.body;
    const rows = [...body.children].filter(item => parts.has(item));
    const from = rows.indexOf(row);
    let marker = null;
    let frame = null;
    let target = from;

    function point(x, y) {
      if (frame !== null) cancelAnimationFrame(frame);
      frame = null;
      if (marker) delete marker.dataset.insert;
      target = from;
      const bounds = body.getBoundingClientRect();
      if (x < bounds.left || x > bounds.right || y < bounds.top || y > bounds.bottom) return;
      const edge = y < bounds.top + 20 ? -1 : y > bounds.bottom - 20 ? 1 : 0;
      if (edge && (edge < 0 ? body.scrollTop > 0 : body.scrollTop + body.clientHeight < body.scrollHeight - 1)) {
        frame = requestAnimationFrame(() => {
          body.scrollTop += edge * 6;
          point(x, y);
        });
      }
      let gap = rows.findIndex(item => {
        const rect = item.getBoundingClientRect();
        return y < (rect.top + rect.bottom) / 2;
      });
      if (gap < 0) gap = rows.length;
      target = gap > from ? gap - 1 : gap;
      if (target === from) return;
      marker = rows[target];
      marker.dataset.insert = target < from ? "before" : "after";
    }

    function move(e) {
      if (e.pointerId === pointerId) point(e.clientX, e.clientY);
    }
    function drop(e) {
      if (e.pointerId !== pointerId) return;
      point(e.clientX, e.clientY);
      cancel();
      movePreset(from, target);
    }
    function cancel() {
      if (frame !== null) cancelAnimationFrame(frame);
      if (marker) delete marker.dataset.insert;
      handle.removeEventListener("pointermove", move);
      handle.removeEventListener("pointerup", drop);
      handle.removeEventListener("lostpointercapture", cancel);
      window.removeEventListener("blur", cancel);
      if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
      drag = null;
    }
    handle.setPointerCapture(pointerId);
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", drop);
    handle.addEventListener("lostpointercapture", cancel);
    window.addEventListener("blur", cancel);
    drag = {cancel, list: store.presets};
  }

  // An edit row: the name (or, while open, its new name or the delete
  // question), the folders, and Rename and Delete (or Save and Cancel).
  function decorateEditRow(row, { preset, locations, mode, enabled, movable }, kept) {
    row.dataset.shellId = preset.shell_id;
    if (!kept) {
      const nameCell = document.createElement("div");
      const name = document.createElement("span");
      const current = () => parts.get(row).preset;
      const { input, save, cancel } = nameEditor("nami-presets__new-name", "nami-presets__rename-save",
        "nami-presets__edit-cancel", () => renamePreset(current()), () => end(current()));
      const question = document.createElement("span");
      const folders = document.createElement("div");
      const actions = document.createElement("div");
      const rename = iconButton("rename", "nami-presets__rename");
      const remove = iconButton("delete", "nami-presets__delete");
      const handle = iconButton("re-order-dots-vertical", "nami-presets__handle");
      handle.ariaKeyShortcuts = "ArrowUp ArrowDown";
      handle.addEventListener("pointerdown", event => startDrag(event, handle, row));
      handle.addEventListener("keydown", event => {
        if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
        event.preventDefault();
        if (drag || event.repeat || handle.ariaDisabled === "true") return;
        const from = [...edit.body.children].indexOf(row);
        movePreset(from, from + (event.key === "ArrowUp" ? -1 : 1));
      });
      row.classList.add("nami-presets__edit-row");
      nameCell.classList.add("nami-presets__edit-name");
      name.classList.add("nami-presets__name-value");
      question.classList.add("nami-presets__question");
      nameCell.append(handle, name, input, question);
      folders.classList.add("nami-presets__folders");
      actions.classList.add("nami-presets__edit-actions");
      actions.append(rename, remove, save, cancel);
      row.append(nameCell, folders, actions);
      rename.addEventListener("click", () => begin(current(), "rename"));
      remove.addEventListener("click", () => deletePreset(current()));
      remove.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && event.repeat) event.preventDefault();
      });
      row.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || parts.get(row).mode === null) return;
        event.preventDefault();
        end(current());
      });
      parts.set(row, { name, input, question, folders, handle, rename, remove, save, cancel, preset, mode });
    }
    const retained = parts.get(row);
    const marked = quoted(preset.name);
    retained.preset = preset;
    retained.mode = mode;
    retained.handle.ariaLabel = `Reorder ${marked}`;
    retained.handle.title = `Drag or use Up and Down to move ${marked}`;
    retained.handle.disabled = !enabled || editing !== null || !movable;
    retained.handle.ariaDisabled = String(retained.handle.disabled || status.busy);
    row.dataset.presetKind = preset.kind;
    render.renderFilesystemText(retained.name, preset.name);
    retained.name.title = render.visibleFilesystemText(preset.name);
    retained.name.hidden = mode !== null;
    retained.input.hidden = mode !== "rename";
    retained.input.readOnly = status.busy;
    retained.input.ariaLabel = `New name for ${marked}`;
    retained.folders.replaceChildren();
    appendFolders(retained.folders, preset, locations);
    render.renderText(retained.question, `Delete ${marked}?`);
    retained.question.title = `Delete ${marked}?`;
    retained.question.hidden = mode !== "delete";
    retained.rename.hidden = mode === "rename";
    retained.remove.hidden = mode === "rename";
    retained.save.hidden = mode !== "rename";
    retained.cancel.hidden = mode !== "rename";
    retained.rename.ariaLabel = `Rename ${marked}`;
    retained.rename.title = `Rename ${marked}`;
    const armed = mode === "delete";
    paintPressed(retained.remove, "delete", armed);
    retained.remove.ariaLabel = armed ? `Confirm deletion of ${marked}` : `Delete ${marked}`;
    retained.remove.title = armed ? `Click Delete again within 5 seconds to delete ${marked}.` : retained.remove.ariaLabel;
    for (const control of [retained.rename, retained.remove, retained.save, retained.input]) {
      control.disabled = !enabled;
    }
  }

  // The edit row control of a preset, by name, if it is listed.
  function controlOf(name, part) {
    const row = [...edit.body.children].find((value) => parts.get(value)?.preset.name === name);
    return row === undefined ? null : parts.get(row)[part];
  }

  function closeEdit() {
    if (editing?.mode === "delete") clearTimeout(editing.timer);
    editing = null;
  }

  function leaveEditMode() {
    editMode = false;
    closeEdit();
    focusName = null;
  }

  function paint() {
    if (drag && (!editMode || !editable() || editing || status.busy || drag.list !== store.presets)) drag.cancel();
    status.show();
    saveAs.hidden = !context?.visible;
    if (context === null || !context.visible) {
      card.hidden = true;
      return;
    }
    card.hidden = false;
    const active = card.ownerDocument?.activeElement ?? null;
    const focused = active === saveAs || (active !== null && card.contains(active)) ? active : null;
    const kind = context.kind;
    // A running action is guarded by its handlers, not by disabling its
    // controls, so the control the user pressed keeps focus.
    const enabled = editable();
    const listing = store.listing;
    const shown = listing === "ready" ? store.presets.filter((preset) => preset.kind === kind) : [];
    // Edit mode needs presets of this type to edit and a Setup that takes
    // input; it ends otherwise, as an open rename or delete does when its
    // preset leaves the list, unless an action is running.
    const editAllowed = enabled && shown.length > 0;
    if (editMode && !editAllowed && !status.busy) leaveEditMode();
    if (editing !== null && !status.busy && !shown.some((preset) =>
      editing.mode === "delete" ? preset === editing.preset : preset.name === editing.name)) closeEdit();
    const items = shown.map(preset => ({ preset, locations: store.locationsOf(preset), selectable: enabled }));
    rows.setRows(items);
    const moving = focused?.classList.contains("nami-presets__handle") ? focused.closest('[role="row"]') : null;
    const oldIndex = moving ? [...edit.body.children].indexOf(moving) : -1;
    editRows.setRows(editMode ? items.map(({ preset, locations }) => ({
      preset, locations, mode: editing?.name === preset.name ? editing.mode : null,
      enabled: editAllowed, movable: items.length > 1,
    })) : []);
    if (moving && document.activeElement === focused && edit.body.contains(moving)
        && [...edit.body.children].indexOf(moving) !== oldIndex) {
      moving.scrollIntoView({block: "nearest", inline: "nearest"});
    }
    // Keep the editor's place until the saved row replaces it on reread.
    const confirmed = savedRow && savedRow.list !== store.presets ? savedRow : null;
    if (confirmed) savedRow = null;
    list.viewport.hidden = editMode || (listing !== "ready" && !naming && !savedRow);
    edit.viewport.hidden = shown.length === 0 || !editMode;
    const stateText = listing === "damaged"
      ? (kind === "sync"
        ? "Saved presets could not be read. Recent pairs and Create still work. Set the damaged file aside to start a new list; it is kept, not deleted."
        : "Saved presets could not be read. Create still works. Set the damaged file aside to start a new list; it is kept, not deleted.")
      : listing === "newer-version" ? "Saved by a newer NamiSync; left untouched."
        : listing === "unavailable" ? UNAVAILABLE : "";
    render.renderText(stateLine, stateText);
    stateLine.hidden = stateText.length === 0;
    recover.hidden = listing !== "damaged";
    recover.disabled = !enabled;
    const savable = enabled && !editMode && listing === "ready";
    saveAs.disabled = !savable;
    editButton.disabled = !editAllowed;
    paintPressed(editButton, "edit", editMode);
    refreshButton.disabled = !enabled;
    // A failed reread disables Save but never discards a typed draft.
    if (editMode) naming = false;
    saveAs.ariaExpanded = String(naming);
    nameRow.hidden = !naming && !savedRow;
    if (naming) {
      const model = context.model;
      const locations = kind === "sync" ? ["source", "target"] : ["root"];
      draftFolders.replaceChildren();
      for (const location of locations) {
        const path = model[location === "root" ? "source" : location]?.text || "—";
        appendFolder(draftFolders, location, path);
      }
    }
    nameInput.disabled = !enabled;
    if (!status.busy) nameInput.readOnly = !!savedRow;
    nameSave.disabled = !savable || (status.busy && !nameInput.readOnly);
    if (confirmed && nameRow.contains(focused)) {
      const index = shown.findIndex(preset => preset.name === confirmed.name);
      if (index >= 0 && enabled && !editMode) {
        parts.get(list.body.children[index]).select.focus({preventScroll: true});
        return;
      }
    }
    keepFocus(focused);
  }

  // Focus follows the preset it was on: to a renamed row's Rename, to the row
  // after a deleted one. The aimed row is owed focus once: at the first paint
  // that lists it, or else until a re-read has painted, wherever focus is by
  // then (a re-read can land before or after the change's reply), so it never
  // takes focus later. A focused control this paint removed, hid or disabled
  // hands focus to a stable one: Save preset after recovery or naming, Edit
  // presets in edit mode, otherwise Refresh.
  function aim(name) {
    focusName = name;
    focusListed = store.presets;
  }

  function keepFocus(focused) {
    const aimed = focusName === null ? null : controlOf(focusName, "rename");
    if (aimed !== null || store.presets !== focusListed) {
      focusName = null;
      if (focused !== null && aimed !== null && !aimed.disabled) {
        if (focused !== aimed) aimed.focus();
        return;
      }
    }
    if (focused === null || ((focused === saveAs || card.contains(focused)) && !focused.disabled && focused.checkVisibility())) return;
    const preferred = focused === recover || nameRow.contains(focused) ? [saveAs] : editMode ? [editButton] : [];
    const target = [...preferred, refreshButton].find((control) => !control.disabled);
    target?.focus();
  }

  function apply(preset) {
    if (!editable() || editMode || preset.kind !== context.kind) return;
    if (!store.presets.includes(preset)) return;
    const { model, source, target } = context;
    const revision = model.revision;
    void status.run("apply", preset, (onDelayed) => store.apply(preset.name, onDelayed), {
      install(application) {
        if (!editable() || context.model !== model || model.revision !== revision
            || context.source !== source || context.target !== target
            || onApplyPreset(application, model) === false) return false;
        onApplied(application);
        return true;
      },
    });
  }

  function retireVisit() {
    drag?.cancel();
    savedRow = null;
    if (editing?.mode === "delete") closeEdit();
    status.leave();
    nameInput.readOnly = false;
    focusName = null;
  }

  function openNaming() {
    if (saveAs.disabled) return;
    if (!naming) {
      retireVisit();
      naming = true;
      nameInput.value = "";
      paint();
    }
    nameInput.focus({preventScroll: true});
    const bottom = Math.min(list.body.getBoundingClientRect().bottom, document.defaultView.innerHeight);
    if (nameRow.getBoundingClientRect().bottom > bottom + 1) {
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      nameRow.scrollIntoView({block: "nearest", inline: "nearest", behavior: reduced ? "instant" : "smooth"});
    }
  }

  function closeNaming() {
    if (!naming) return;
    retireVisit();
    naming = false;
    paint();
    (saveAs.disabled ? refreshButton : saveAs).focus();
  }

  function resolvedChoice(location, purpose) {
    return location?.state === "resolved" && location.purpose === purpose
      && typeof location.choice_id === "string" ? location.choice_id : null;
  }

  function save() {
    if (!editable() || !naming || nameSave.disabled || status.busy) return;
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
    const origin = context;
    nameInput.readOnly = true;
    void status.run("save", detail, send, {
      install({ code }) {
        const field = code === "target_choice_changed" ? "target" : "source";
        if (!editable() || context.model !== origin.model || context[field] !== origin[field]) return false;
        onChoiceChanged?.(origin.model, code);
        return true;
      },
      settle(outcome, result) {
        if (outcome === "saved") {
          naming = false;
          savedRow = {name: result.name, list: store.presets};
        }
      },
    });
  }

  function recoverFile() {
    if (!editable() || store.listing !== "damaged") return;
    void status.run("recover", { name: null, kind: context.kind }, (onDelayed) => store.recover(onDelayed));
  }

  // Entering or leaving edit mode closes an open rename or delete; the toggle
  // keeps focus. Not while an action runs.
  function toggleEditMode() {
    if (status.busy) return;
    savedRow = null;
    const entering = !editMode;
    leaveEditMode();
    editMode = entering;
    status.clear();
  }

  function begin(preset, mode) {
    if (status.busy || store.listing !== "ready") return;
    closeEdit();
    editing = { name: preset.name, mode };
    if (mode === "delete") {
      editing.preset = preset;
      editing.deadline = performance.now() + DELETE_CONFIRM_MS;
      editing.timer = setTimeout(() => {
        closeEdit();
        paint();
      }, DELETE_CONFIRM_MS);
    }
    focusName = null;
    status.clear();
    const target = controlOf(preset.name, mode === "rename" ? "input" : "remove");
    if (mode === "rename") target.value = preset.name;
    target.focus();
  }

  function end(preset) {
    if (status.busy || editing?.name !== preset.name) return;
    const mode = editing.mode;
    closeEdit();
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
    if (status.busy || !editMode || !editable() || store.listing !== "ready") return;
    if (editing?.name !== preset.name || editing.mode !== "delete" || performance.now() >= editing.deadline) {
      begin(preset, "delete");
      return;
    }
    closeEdit();
    const shown = [...edit.body.children].map((row) => parts.get(row)?.preset.name).filter((name) => name !== undefined);
    const next = shown[shown.indexOf(preset.name) + 1] ?? null;
    void status.run("delete", preset, (onDelayed) => store.remove(preset.name, onDelayed), {
      settle() {
        if (next === null && document.activeElement === controlOf(preset.name, "remove")) editButton.focus();
        aim(next);
      },
    });
  }

  saveAs.addEventListener("click", openNaming);
  nameRow.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeNaming();
  });
  editButton.addEventListener("click", toggleEditMode);
  card.addEventListener("keydown", (event) => {
    if (drag && event.key === "Escape") {
      event.preventDefault();
      drag.cancel();
      return;
    }
    if (event.key !== "Escape" || editing?.mode !== "delete") return;
    event.preventDefault();
    closeEdit();
    paint();
  });
  refreshButton.addEventListener("click", () => {
    if (editing?.mode === "delete") closeEdit();
    if (editable()) store.refresh();
  });
  recover.addEventListener("click", recoverFile);
  const unsubscribe = store.subscribe(paint);

  function suspend() {
    if (context === null) return;
    retireVisit();
    context = { ...context, visible: false };
    paint();
  }

  function renderCard(next) {
    if (context !== null && (next.model !== context.model || next.kind !== context.kind)) {
      retireVisit();
      leaveEditMode();
      if (naming) drafts[context.kind].set(context.model, nameInput.value);
      const saved = drafts[next.kind];
      naming = saved.has(next.model);
      nameInput.value = saved.get(next.model) ?? "";
      saved.delete(next.model);
    }
    context = next;
    if (editable() && context.model !== refreshedModel) {
      refreshedModel = context.model;
      store.read();
      return;
    }
    paint();
  }

  return Object.freeze({ element: card, saveAs, render: renderCard, suspend, dispose() {
    drag?.cancel();
    closeEdit();
    unsubscribe();
  }});
}
