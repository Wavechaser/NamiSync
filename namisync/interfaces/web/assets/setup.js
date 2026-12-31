import { createIcon } from "./icons.js";
import { renderFilesystemText, renderText } from "./render.js";
import { wording } from "./causes.js";
import { createTree } from "./data_table.js";
import { createViewSelector } from "./view_selector.js";
import { createPresetsCard } from "./presets.js";
import { createVolumeCards } from "./volumes.js";

const CALLBACKS = ["onEdit", "onValidate", "onPick", "onRecent", "onRecentPair", "onRefreshRecents", "onMode", "onOption", "onAddFilter", "onRemoveFilter", "onMount", "onPlanAgainMount", "onStartPlan", "onStartInventory", "onAddPair", "onRemoveBatchRow", "onClearBatchResults", "onStartBatch", "onPlanAgain"];

const DRAFT_NOTE = "Starting replaces this task with a new one. Going back discards the changes here; the task stays as it is.";

function createButton(text, classes = "nami-button") {
  const button = document.createElement("button");
  button.type = "button";
  button.classList.add(...classes.split(" "));
  renderText(button, text);
  return button;
}

function createToggle(text, key, handler) {
  const label = document.createElement("label");
  const input = document.createElement("input");
  const caption = document.createElement("span");
  label.classList.add("nami-toggle", "nami-setup__option");
  input.classList.add("nami-toggle__control");
  input.type = "checkbox";
  input.setAttribute("role", "switch");
  input.dataset.option = key;
  renderText(caption, text);
  input.addEventListener("change", () => handler(key, input.checked));
  label.append(input, caption);
  return { label, input };
}

function createPathLine(purpose, title, handlers) {
  const field = document.createElement("div");
  const label = document.createElement("label");
  const line = document.createElement("div");
  const pathControl = document.createElement("div");
  const input = document.createElement("input");
  const clear = createButton("", "nami-button nami-button--clear nami-button--icon nami-setup__clear");
  const picker = createButton("", "nami-button nami-button--clear nami-button--icon nami-setup__picker");

  field.classList.add("nami-field", "nami-setup__location");
  field.dataset.purpose = purpose;
  line.classList.add("nami-setup__location-line");
  pathControl.classList.add("nami-setup__path-control");
  input.classList.add("nami-input", "nami-setup__path");
  input.type = "text";
  input.autocomplete = "off";
  input.spellcheck = false;
  input.id = `setup-${purpose}-path`;
  label.htmlFor = input.id;
  renderText(label, title);
  clear.title = `Clear ${purpose} folder`;
  clear.ariaLabel = `Clear ${purpose} folder`;
  clear.append(createIcon(document, "dismiss", "sm"));
  picker.title = picker.ariaLabel = `Browse for ${purpose} folder`;
  picker.append(createIcon(document, "folder-open", "sm"));
  pathControl.append(input, clear);
  line.append(label, pathControl, picker);
  field.append(line);
  input.addEventListener("input", () => {
    clear.hidden = input.value.length === 0;
    handlers.onEdit(purpose, input.value);
  });
  picker.addEventListener("click", () => handlers.onPick(purpose));
  const acceptsDrop = target => !input.disabled && !handlers.pickerBusy?.()
    && !target.closest(".nami-setup__recent-popup");
  const clearDrop = () => pathControl.classList.remove("nami-setup__path-control--drop");
  pathControl.addEventListener("dragover", event => {
    if (!acceptsDrop(event.target)) return clearDrop();
    event.dataTransfer.dropEffect = "copy";
    pathControl.classList.add("nami-setup__path-control--drop");
  });
  pathControl.addEventListener("dragleave", event => {
    if (!pathControl.contains(event.relatedTarget)) clearDrop();
  });
  pathControl.addEventListener("drop", event => {
    clearDrop();
    if (acceptsDrop(event.target)) handlers.onPick(purpose, event.dataTransfer.files);
  });
  clear.addEventListener("pointerdown", (event) => event.preventDefault());
  clear.addEventListener("click", () => {
    input.value = "";
    clear.hidden = true;
    handlers.onEdit(purpose, "");
    input.focus();
  });
  return { field, line, pathControl, label, input, clear, picker };
}

function createLocationRow(purpose, handlers) {
  const { field, pathControl, label, input, clear, picker } = createPathLine(
    purpose, purpose === "source" ? "Source" : "Target", handlers,
  );
  const recentTrigger = createButton("", "nami-button nami-button--clear nami-setup__recent-trigger");
  const caretDown = createIcon(document, "chevron-down", "sm");
  const caretUp = createIcon(document, "chevron-up", "sm");
  const popup = document.createElement("div");
  const status = document.createElement("p");
  const mounts = document.createElement("div");
  let locations = [];
  let active = -1;
  let recentSignature = "";
  input.setAttribute("aria-describedby", `setup-${purpose}-status`);
  recentTrigger.id = `setup-${purpose}-recent-trigger`;
  recentTrigger.ariaHasPopup = "listbox";
  recentTrigger.ariaExpanded = "false";
  recentTrigger.setAttribute("aria-controls", `setup-${purpose}-recent-popup`);
  recentTrigger.title = `Choose a recent ${purpose} folder`;
  recentTrigger.ariaLabel = `Choose a recent ${purpose} folder`;
  caretDown.classList.add("nami-setup__caret", "nami-setup__caret--down");
  caretUp.classList.add("nami-setup__caret", "nami-setup__caret--up");
  recentTrigger.append(caretDown, caretUp);
  popup.id = `setup-${purpose}-recent-popup`;
  popup.classList.add("nami-combobox__popup", "nami-setup__recent-popup");
  popup.setAttribute("role", "listbox");
  popup.ariaLabel = `Recent ${purpose} folders`;
  popup.hidden = true;
  status.id = `setup-${purpose}-status`;
  status.classList.add("nami-field__hint", "nami-setup__location-status");
  mounts.classList.add("nami-setup__mounts");
  pathControl.append(recentTrigger, popup);
  field.append(mounts);

  function setOpen(open, focus = false, restoreFocus = false) {
    const focusWasInside = !popup.hidden && popup.contains(document.activeElement);
    const allowed = open && !recentTrigger.disabled && locations.length > 0;
    const options = [...popup.querySelectorAll("[role=option]")];
    popup.hidden = !allowed;
    recentTrigger.ariaExpanded = String(allowed);
    if (!allowed) {
      active = -1;
      options.forEach((option) => option.removeAttribute("data-active"));
      if (focusWasInside && restoreFocus) {
        if (!recentTrigger.disabled) recentTrigger.focus();
        else if (!input.disabled) input.focus();
      }
      return focusWasInside;
    }
    options.forEach((option, index) => option.toggleAttribute("data-active", index === active));
    if (focus) options[active]?.focus();
    return false;
  }
  function choose(index) {
    if (recentTrigger.disabled || locations[index] === undefined) return;
    const location = locations[index];
    setOpen(false);
    handlers.onRecent(purpose, location);
    recentTrigger.focus();
  }
  function move(delta) {
    const options = [...popup.querySelectorAll("[role=option]")];
    const focused = options.indexOf(document.activeElement);
    const anchor = active >= 0 ? active : focused;
    active = anchor < 0
      ? (delta > 0 ? 0 : locations.length - 1)
      : (anchor + delta + locations.length) % locations.length;
    setOpen(true, true);
  }
  recentTrigger.addEventListener("click", () => setOpen(popup.hidden));
  recentTrigger.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      active = event.key === "ArrowDown" ? 0 : locations.length - 1;
      setOpen(true, true);
    } else if (event.key === "Escape" && !popup.hidden) { event.preventDefault(); setOpen(false); }
    else if (event.key === "Tab") setOpen(false);
  });
  popup.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); move(event.key === "ArrowDown" ? 1 : -1); }
    else if (event.key === "Home" || event.key === "End") { event.preventDefault(); active = event.key === "Home" ? 0 : locations.length - 1; setOpen(true, true); }
    else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      const options = [...popup.querySelectorAll("[role=option]")];
      choose(active >= 0 ? active : options.indexOf(document.activeElement));
    }
    else if (event.key === "Escape") { event.preventDefault(); setOpen(false); recentTrigger.focus(); }
    else if (event.key === "Tab") setOpen(false);
  });
  document.addEventListener?.("pointerdown", (event) => { if (!popup.hidden && !field.contains(event.target)) setOpen(false); });
  document.addEventListener?.("focusin", (event) => { if (!popup.hidden && !field.contains(event.target)) setOpen(false); });
  const validate = () => handlers.onValidate(purpose);
  clear.addEventListener("click", () => setOpen(false));
  input.addEventListener("blur", (event) => {
    if (event.relatedTarget !== clear) validate();
  });
  clear.addEventListener("blur", (event) => {
    if (event.relatedTarget !== input && input.value) validate();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); handlers.onValidate(purpose, true); }
  });
  input.addEventListener("paste", () => queueMicrotask(validate));

  function renderRecents(values, editable) {
    locations = values;
    recentTrigger.disabled = !editable || values.length === 0;
    const signature = values.map((location) => `${location.shell_id}\u0000${location.location_id}\u0000${location.display}`).join("\u0001");
    if (signature !== recentSignature) {
      setOpen(false, false, true);
      recentSignature = signature;
      popup.replaceChildren();
      values.forEach((location, index) => {
        const option = createButton("", "nami-combobox__option nami-setup__recent");
        option.setAttribute("role", "option");
        option.dataset.locationId = location.location_id;
        option.dataset.shellId = location.shell_id;
        option.tabIndex = -1;
        renderFilesystemText(option, location.display);
        option.addEventListener("pointerenter", () => {
          active = -1;
          popup.querySelectorAll("[role=option]").forEach((item) => item.removeAttribute("data-active"));
        });
        option.addEventListener("click", () => choose(index));
        popup.append(option);
      });
    }
    if (recentTrigger.disabled) setOpen(false);
  }
  return { field, label, input, clear, picker, status, mounts, renderRecents, setOpen };
}

function locationStatus(location, mountsOffered) {
  if (location == null) return "";
  if (location.state === "resolved") return "";
  if (location.state === "missing") return "Folder not found. Check the path or choose another folder.";
  // A saved folder comes with no choice of mount; browsing for it brings one.
  if (location.state === "ambiguous" && !mountsOffered) {
    return "This volume is mounted more than once. Browse for the folder to choose one.";
  }
  return location.detail ?? "Check folder access or choose another folder.";
}

function availabilityLabel(state) {
  return state === "online" ? "Online" : state === "offline" ? "Offline"
    : state === "unavailable" ? "Unavailable" : state === "checking" ? "Checking…" : "Could not check";
}

function batchStatus(row) {
  if (row.state === "queued") return "Ready";
  if (row.state === "created") return "Created";
  if (row.state === "refused") return "Failed";
  if (row.state === "stopped") return "Stopped";
  if (row.state === "unknown") return "Outcome unknown";
  if (row.recovery?.checking) return "Checking outcome";
  if (row.recovery?.state === "unavailable") return "Outcome unavailable";
  if (row.stage === "creating") return "Creating task";
  if (row.stage === "starting") return "Creating plan";
  return "Checking settings";
}

function createBrowse(callbacks) {
  const compare = document.createElement("section");
  const storage = document.createElement("section");
  const fields = [];
  const handlers = { onEdit: callbacks.editBrowse, onPick: callbacks.pickBrowse, pickerBusy: callbacks.pickerBusy };
  for (const [card, title] of [[compare, "Compare folders"], [storage, "Storage"]]) {
    card.classList.add("nami-card", "nami-setup__card", "nami-browse");
    const heading = document.createElement("h2");
    renderText(heading, title);
    card.append(heading);
  }
  for (const [name, label] of [["a", "A"], ["b", "B"], ["storage", "Folder"]]) {
    const row = createPathLine(name, label, handlers);
    fields.push(row);
    (name === "storage" ? storage : compare).append(row.field);
  }
  const start = createButton("Compare", "nami-button nami-button--primary");
  const record = createToggle("Record in Inventory", "record", callbacks.editBrowse);
  const scan = createButton("Scan", "nami-button nami-button--primary");
  scan.addEventListener("click", () => callbacks.scanStorage());
  const swap = createButton("Swap", "nami-button nami-button--clear");
  const back = createButton("Back to comparison");
  swap.addEventListener("click", () => callbacks.swapBrowse());
  back.addEventListener("click", () => callbacks.browseHome(false));
  start.addEventListener("click", () => callbacks.compare());
  const actions = document.createElement("div");
  actions.classList.add("nami-setup__primary-options");
  const submit = document.createElement("div");
  submit.classList.add("nami-setup__primary-options", "nami-browse__submit");
  submit.append(record.label, start);
  actions.append(back, swap, submit);
  compare.append(actions);
  fields[2].line.append(scan);
  const volumes = createVolumeCards(callbacks.readVolumes, path => {
    callbacks.editBrowse("storage", path);
    callbacks.scanStorage(path);
  });
  storage.append(volumes.tools, volumes.viewport);
  const message = document.createElement("p");
  message.setAttribute("role", "status");
  message.classList.add("nami-field__hint");
  compare.append(message);
  return {
    compare, storage, suspend: volumes.suspend,
    render(model, editable, text, restored, block) {
      const canStart = editable && !block;
      const check = model.attempt?.recovery?.canCheck && model.attempt.running && !model.attempt.recovery.checking;
      const storageTask = model.setup.task_kind === "storage";
      back.hidden = Boolean(restored) || (!storageTask && model.setup.task_kind !== "comparison");
      renderText(back, storageTask ? "Back to storage" : "Back to comparison");
      swap.disabled = !editable;
      record.input.disabled = !editable;
      record.input.checked = model.browse.record;
      const checkingStorage = check && (model.attempt.scan?.kind ?? model.attempt.kind) === "storage";
      start.disabled = check ? checkingStorage : !canStart || !model.browse.a || !model.browse.b;
      scan.disabled = check ? !checkingStorage : !canStart || !model.browse.storage;
      renderText(start, check && !checkingStorage ? "Check outcome" : "Compare");
      renderText(scan, checkingStorage ? "Check outcome" : "Scan");
      for (const { field, input, clear, picker } of fields) {
        const value = model.browse[field.dataset.purpose];
        if (input.value !== value) input.value = value;
        clear.hidden = !value;
        input.disabled = clear.disabled = picker.disabled = !editable;
      }
      message.hidden = !text;
      renderText(message, text);
      volumes.show(model, canStart);
    },
  };
}

export function createSetupPanel(callbacks) {
  const handlers = { pickerBusy: callbacks?.pickerBusy };
  CALLBACKS.forEach((name) => {
    if (typeof callbacks?.[name] !== "function") throw new TypeError(`${name} must be callable`);
    handlers[name] = callbacks[name];
  });
  const root = document.createElement("div");
  const setupCard = document.createElement("section");
  const recentCard = document.createElement("section");
  const heading = document.createElement("h2");
  const guidance = document.createElement("p");
  const actionStatus = document.createElement("div");
  const actionMessage = document.createElement("p");
  const mode = createViewSelector("Task type", handlers.onMode);
  mode.element.hidden = true;
  const source = createLocationRow("source", handlers);
  const target = createLocationRow("target", handlers);
  const options = document.createElement("div");
  const primaryOptions = document.createElement("div");
  const moreSummary = createButton("More options", "nami-button nami-button--clear nami-setup__more-summary");
  const moreCaretDown = createIcon(document, "chevron-down", "sm");
  const moreCaretUp = createIcon(document, "chevron-up", "sm");
  const advancedOptions = document.createElement("div");
  const optionsList = document.createElement("div");
  const filters = document.createElement("div");
  const filterLabel = document.createElement("label");
  const filterControls = document.createElement("div");
  const filterInput = document.createElement("input");
  const addFilter = createButton("Add filter");
  const filterList = document.createElement("ul");
  const actions = document.createElement("div");
  const startPlan = createButton("Create plan", "nami-button nami-button--primary nami-setup__primary-action");
  const startInventory = createButton("Create inventory", "nami-button nami-button--primary nami-setup__primary-action");
  const addPair = createButton("Add pair", "nami-button nami-setup__pair-action nami-setup__add-pair");
  const startBatch = createButton("Create batch", "nami-button nami-button--primary nami-setup__pair-action");
  const planAgain = createButton("Plan again", "nami-button nami-setup__primary-action");
  const edit = createButton("Edit setup", "nami-button nami-setup__primary-action");
  // Leaves an Edit setup draft (M2-B9a); optional, as presets are.
  const back = createButton("Back to task", "nami-button nami-setup__primary-action");
  back.dataset.action = "setup-draft-back";
  const cancelCheck = createButton("Cancel");
  cancelCheck.ariaLabel = cancelCheck.title = "Cancel folder check";
  cancelCheck.dataset.action = "setup-draft-cancel-check";
  const planAgainChoices = document.createElement("div");
  const batch = document.createElement("div");
  const batchViewport = document.createElement("div");
  const batchTable = document.createElement("div");
  const batchBody = document.createElement("div");
  const batchActions = document.createElement("div");
  const clearBatch = createButton("Clear results", "nami-button nami-button--clear nami-setup__clear-batch");
  const recentHeader = document.createElement("div");
  const recentHeading = document.createElement("h2");
  const refreshRecents = createButton("", "nami-button nami-button--clear nami-button--icon nami-setup__refresh-recents");
  const recentTable = document.createElement("div");
  const recentViewport = document.createElement("div");
  const recentHead = document.createElement("div");
  const recentBody = document.createElement("div");
  const recentParts = new WeakMap();
  let locationContext = null;
  let renderedModel = null;
  const originsShown = new WeakSet();
  let moreExpanded = false;
  let draftShown = false;

  root.classList.add("nami-work-panel__setup", "nami-setup");
  setupCard.classList.add("nami-card", "nami-setup__card");
  recentCard.classList.add("nami-card", "nami-setup__card", "nami-setup__recent-pairs");
  renderText(heading, "Setup");
  heading.tabIndex = -1;
  guidance.hidden = true;
  actionStatus.classList.add("nami-field__hint", "nami-setup__action-status");
  actionStatus.setAttribute("role", "status");
  actionStatus.append(actionMessage, source.status, target.status, guidance);
  options.classList.add("nami-setup__options");
  primaryOptions.classList.add("nami-setup__primary-options");
  const optionInputs = new Map();
  const verify = createToggle("Verify execution", "verify_after_execute", handlers.onOption);
  const additive = createToggle("Additive sync", "deletion_policy", (_key, checked) => {
    handlers.onOption("deletion_policy", checked ? "additive" : "trash");
  });
  verify.label.classList.add("nami-setup__verify-row");
  additive.label.classList.add("nami-setup__additive-row");
  optionInputs.set("verify_after_execute", verify.input);
  primaryOptions.append(verify.label, additive.label, moreSummary);
  moreSummary.ariaExpanded = "false";
  moreSummary.setAttribute("aria-controls", "setup-advanced-options");
  moreCaretDown.classList.add("nami-setup__more-caret", "nami-setup__more-caret--down");
  moreCaretUp.classList.add("nami-setup__more-caret", "nami-setup__more-caret--up");
  moreSummary.append(moreCaretDown, moreCaretUp);
  optionsList.classList.add("nami-setup__options-list");
  for (const [key, text] of [["trash_on_update", "Move replaced target files to trash"], ["preserve_created", "Preserve creation time"], ["preserve_acl", "Preserve access control lists"], ["propagate_source_casing", "Use source casing"]]) {
    const toggle = createToggle(text, key, handlers.onOption);
    optionInputs.set(key, toggle.input);
    optionsList.append(toggle.label);
  }
  const ads = createToggle("Preserve alternate data streams", "preserve_ads", handlers.onOption);
  ads.input.disabled = true;
  ads.label.title = "Alternate data stream preservation is unavailable.";
  optionsList.append(ads.label);
  filterLabel.htmlFor = "setup-filter";
  renderText(filterLabel, "Exclude filters");
  filterInput.id = "setup-filter";
  filterInput.classList.add("nami-input");
  filterInput.type = "text";
  filterInput.autocomplete = "off";
  filterInput.spellcheck = false;
  const submitFilter = () => {
    if (filterInput.value.length === 0) return;
    handlers.onAddFilter(filterInput.value);
    filterInput.value = "";
  };
  addFilter.addEventListener("click", submitFilter);
  filterInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      submitFilter();
    }
  });
  filters.classList.add("nami-setup__filters");
  filterControls.classList.add("nami-setup__filter-controls");
  filterList.classList.add("nami-setup__filter-list");
  filterControls.append(filterInput, addFilter);
  filters.append(filterLabel, filterControls, filterList);
  advancedOptions.classList.add("nami-setup__advanced-options");
  advancedOptions.id = "setup-advanced-options";
  advancedOptions.hidden = true;
  advancedOptions.append(optionsList, filters);
  options.append(primaryOptions, advancedOptions);
  moreSummary.addEventListener("click", () => {
    moreExpanded = !moreExpanded;
    moreSummary.ariaExpanded = String(moreExpanded);
    advancedOptions.hidden = !moreExpanded;
  });
  // An applied preset replaced every option, so all of them are shown.
  function expandOptions() {
    moreExpanded = true;
    moreSummary.ariaExpanded = "true";
    advancedOptions.hidden = false;
  }
  actions.classList.add("nami-setup__actions");
  actions.append(actionStatus, startPlan, startInventory, addPair, planAgain, edit, cancelCheck, back);
  planAgainChoices.classList.add("nami-setup__plan-again-mounts");
  batch.classList.add("nami-setup__batch");
  batchViewport.classList.add("nami-table-scroll", "nami-setup__pair-viewport", "nami-setup__batch-viewport");
  // The page owns the table and its header; the shared data table owns the
  // body's rows, cells and fillers, rebuilding every row on each render.
  batchTable.classList.add("nami-table", "nami-table-layout", "nami-setup__pair-table", "nami-setup__batch-table");
  batchTable.setAttribute("role", "table");
  batchTable.ariaLabel = "Pair creation results";
  const batchHead = document.createElement("div");
  batchHead.classList.add("nami-table__header", "nami-setup__pair-head");
  batchHead.setAttribute("role", "rowgroup");
  const batchHeaderRow = document.createElement("div");
  batchHeaderRow.classList.add("nami-setup__pair-header-row");
  batchHeaderRow.setAttribute("role", "row");
  ["Folders", "Settings", "Status", "Actions"].forEach((text, index) => {
    const heading = document.createElement("div");
    const label = document.createElement("span");
    heading.classList.add("nami-setup__pair-heading", [
      "nami-setup__batch-folders",
      "nami-setup__batch-settings",
      "nami-setup__batch-status-cell",
      "nami-setup__batch-action-cell",
    ][index]);
    heading.setAttribute("role", "columnheader");
    if (index === 3) {
      heading.ariaLabel = text;
    } else {
      renderText(label, text);
      heading.append(label);
    }
    batchHeaderRow.append(heading);
  });
  batchHead.append(batchHeaderRow);
  batchBody.classList.add("nami-table__body");
  batchTable.append(batchHead, batchBody);
  batchViewport.append(batchTable);
  const batchRows = createTree(batchBody, { mode: "flat", slots: 5, decorateRow: decorateBatchRow }, 56);
  batchActions.classList.add("nami-setup__batch-actions");
  batchActions.append(clearBatch, startBatch);
  batch.append(batchViewport, batchActions);
  recentHeader.classList.add("nami-setup__recent-header");
  renderText(recentHeading, "Recent pairs");
  refreshRecents.title = "Refresh recent pairs";
  refreshRecents.ariaLabel = "Refresh recent pairs";
  refreshRecents.append(createIcon(document, "arrow-clockwise", "sm"));
  recentHeader.append(recentHeading, refreshRecents);
  // The page owns the table and its header; the shared data table owns the
  // body's rows, cells, fillers and row click, keeping each pair's row by key.
  recentTable.classList.add("nami-table", "nami-table-layout", "nami-setup__pair-table", "nami-setup__recent-pair-table");
  recentTable.setAttribute("role", "table");
  recentViewport.classList.add("nami-table-scroll", "nami-setup__pair-viewport", "nami-setup__recent-pair-viewport");
  recentHead.classList.add("nami-table__header", "nami-setup__pair-head");
  recentHead.setAttribute("role", "rowgroup");
  const headerRow = document.createElement("div");
  headerRow.classList.add("nami-setup__pair-header-row");
  headerRow.setAttribute("role", "row");
  ["Folders", "Availability"].forEach((text) => {
    const heading = document.createElement("div");
    heading.classList.add("nami-setup__pair-heading");
    heading.setAttribute("role", "columnheader");
    renderText(heading, text);
    headerRow.append(heading);
  });
  recentHead.append(headerRow);
  recentBody.classList.add("nami-table__body");
  recentTable.append(recentHead, recentBody);
  recentViewport.append(recentTable);
  const recentPairs = createTree(recentBody, {
    mode: "row-action", slots: 5,
    rowKey: ({ pair }) => pair.mapping_id,
    decorateRow: decorateRecentPair,
  }, 56);
  setupCard.append(heading, source.field, target.field, options, actions, batch, planAgainChoices);
  recentCard.append(recentHeader, recentViewport);
  // Presets (M2-B13b) only for a host that applies them; optional, so the
  // required callbacks above stay unchanged for every other consumer.
  const { onApplyPreset } = callbacks;
  const presets = typeof onApplyPreset === "function"
    ? createPresetsCard({ store: callbacks.presets, onApplyPreset, onApplied: expandOptions,
        onChoiceChanged: callbacks.onChoiceChanged })
    : null;
  if (presets) actions.insertBefore(presets.saveAs, addPair);
  const cards = [setupCard, ...(presets === null ? [] : [presets.element]), recentCard];
  root.append(...cards);
  let browse = null;
  startPlan.addEventListener("click", () => { if (startPlan.ariaDisabled !== "true") handlers.onStartPlan(startPlan); });
  startInventory.addEventListener("click", () => {
    if (startInventory.ariaDisabled !== "true") handlers.onStartInventory(startInventory);
  });
  cancelCheck.addEventListener("click", () => {
    callbacks.onCancelCheck?.();
    (startPlan.hidden ? startInventory : startPlan).focus();
  });
  addPair.addEventListener("click", () => handlers.onAddPair());
  startBatch.addEventListener("click", () => handlers.onStartBatch());
  clearBatch.addEventListener("click", () => handlers.onClearBatchResults());
  planAgain.addEventListener("click", () => handlers.onPlanAgain(planAgain));
  edit.addEventListener("click", () => callbacks.onEditRestored(edit));
  back.addEventListener("click", () => callbacks.onCloseDraft?.());
  refreshRecents.addEventListener("click", () => handlers.onRefreshRecents());

  function renderLocation(row, value, recents, editable, text) {
    if (row.input.value !== value.text) row.input.value = value.text;
    row.input.dataset.state = value.location?.state ?? "unresolved";
    const candidates = value.location?.state === "ambiguous" && (typeof value.continuationId === "string" || value.candidate !== null) ? value.location.candidates : [];
    const status = locationStatus(value.location, candidates.length > 0);
    const message = status && value.candidate?.kind === "remembered_location"
      && !["ambiguous", "missing"].includes(value.location.state) && value.location.detail
      ? `${status} Reconnect the drive or choose another folder.` : status;
    renderText(row.status, message.length === 0 ? "" : `${text}: ${message}`);
    row.status.hidden = message.length === 0;
    row.renderRecents(recents, editable);
    renderText(row.label, text);
    row.mounts.replaceChildren();
    candidates.forEach((candidate, index) => {
      const button = createButton("", "nami-button nami-setup__mount");
      button.dataset.mountIndex = String(index);
      button.dataset.selected = String(value.mountIndex === index);
      button.ariaPressed = String(value.mountIndex === index);
      renderFilesystemText(button, candidate);
      button.disabled = !editable;
      button.addEventListener("click", () => handlers.onMount(row.field.dataset.purpose, index));
      row.mounts.append(button);
    });
    row.input.disabled = !editable;
    row.clear.hidden = row.input.value.length === 0;
    row.clear.disabled = !editable;
    row.picker.disabled = !editable;
    if (!editable) row.setOpen(false);
  }
  // Builds a new pair row's cells, or updates a kept row's in place, so its
  // select button and focus survive renders.
  function decorateRecentPair(row, { pair, states, editable }, kept) {
    row.dataset.shellSource = pair.source.shell_id;
    row.dataset.shellTarget = pair.target.shell_id;
    if (!kept) {
      const paths = document.createElement("div");
      const select = createButton("", "nami-button nami-setup__pair-select");
      const sourcePath = document.createElement("span");
      const targetPath = document.createElement("span");
      const sourceLabel = document.createElement("span");
      const targetLabel = document.createElement("span");
      const sourceValue = document.createElement("span");
      const targetValue = document.createElement("span");
      const statuses = {};
      row.classList.add("nami-setup__recent-pair");
      row.dataset.mappingId = pair.mapping_id;
      paths.classList.add("nami-setup__pair-folders");
      select.dataset.mappingId = pair.mapping_id;
      select.dataset.rowAction = "";
      sourcePath.classList.add("nami-setup__pair-path");
      targetPath.classList.add("nami-setup__pair-path");
      sourceLabel.classList.add("nami-setup__pair-path-label");
      targetLabel.classList.add("nami-setup__pair-path-label");
      sourceValue.classList.add("nami-setup__pair-path-value");
      targetValue.classList.add("nami-setup__pair-path-value");
      renderText(sourceLabel, "Source: ");
      renderText(targetLabel, "Target: ");
      sourcePath.append(sourceLabel, sourceValue);
      targetPath.append(targetLabel, targetValue);
      select.append(sourcePath, targetPath);
      paths.append(select);
      const statusCell = document.createElement("div");
      statusCell.classList.add("nami-setup__availability-cell");
      for (const endpoint of ["source", "target"]) {
        const statusLayout = document.createElement("span");
        const dot = document.createElement("span");
        const statusText = document.createElement("span");
        statusLayout.classList.add("nami-setup__availability");
        statusLayout.dataset.endpoint = endpoint;
        dot.classList.add("nami-setup__availability-dot");
        dot.ariaHidden = "true";
        statusLayout.append(dot, statusText);
        statusCell.append(statusLayout);
        statuses[endpoint] = { layout: statusLayout, text: statusText };
      }
      row.append(paths, statusCell);
      select.addEventListener("click", () => {
        const { pair, origin } = recentParts.get(row);
        if (!select.disabled) handlers.onRecentPair(pair, origin);
      });
      recentParts.set(row, { select, sourcePath, targetPath, sourceValue, targetValue, statuses, pair });
    }
    const retained = recentParts.get(row);
    retained.origin = renderedModel;
    retained.pair = pair;
    row.dataset.sourceAvailability = states.source;
    row.dataset.targetAvailability = states.target;
    row.ariaDisabled = String(!editable);
    retained.select.disabled = !editable;
    retained.select.ariaDisabled = String(!editable);
    renderFilesystemText(retained.sourceValue, pair.source.display);
    retained.sourcePath.title = pair.source.display;
    renderFilesystemText(retained.targetValue, pair.target.display);
    retained.targetPath.title = pair.target.display;
    retained.select.ariaLabel = `Select recent pair ${pair.source.display} to ${pair.target.display}`;
    for (const endpoint of ["source", "target"]) {
      retained.statuses[endpoint].layout.dataset.availability = states[endpoint];
      renderText(retained.statuses[endpoint].text, availabilityLabel(states[endpoint]));
    }
  }
  function renderRecentPairs(values, availability, editable) {
    recentPairs.setRows(values.map((pair) => ({
      pair, editable, states: availability?.[pair.mapping_id] ?? { source: "unknown", target: "unknown" },
    })));
  }
  function renderFilters(values, editable) {
    filterList.replaceChildren();
    values.forEach((value, index) => {
      const item = document.createElement("li");
      const text = document.createElement("span");
      const remove = createButton("Remove");
      renderFilesystemText(text, value);
      remove.disabled = !editable;
      remove.addEventListener("click", () => handlers.onRemoveFilter(index));
      item.append(text, remove);
      filterList.append(item);
    });
    filterInput.disabled = !editable;
    addFilter.disabled = !editable;
  }

  // Unkeyed, so every render builds each row afresh, as the native body did.
  function decorateBatchRow(item, value) {
    item.dataset.shellSource = value.source.location?.choice_id;
    item.dataset.shellTarget = value.target.location?.choice_id;
    const folders = document.createElement("div");
    const settings = document.createElement("div");
    const statusCell = document.createElement("div");
    const actionCell = document.createElement("div");
    const sourcePath = document.createElement("span");
    const targetPath = document.createElement("span");
    const message = document.createElement("span");
    const remove = createButton("");
    remove.ariaLabel = "Remove queued pair";
    remove.title = "Remove queued pair";
    remove.append(createIcon(document, "dismiss", "sm"));
    item.classList.add("nami-setup__batch-row");
    item.dataset.state = value.state;
    folders.classList.add("nami-setup__batch-folders");
    settings.classList.add("nami-setup__batch-settings");
    statusCell.classList.add("nami-setup__batch-status-cell");
    actionCell.classList.add("nami-setup__batch-action-cell");
    sourcePath.classList.add("nami-setup__batch-path");
    targetPath.classList.add("nami-setup__batch-path");
    message.classList.add("nami-setup__batch-status");
    remove.classList.add("nami-button--clear", "nami-setup__batch-remove");
    for (const [path, labelText, text] of [
      [sourcePath, "Source", value.source.text], [targetPath, "Target", value.target.text],
    ]) {
      const label = document.createElement("span");
      const pathValue = document.createElement("span");
      label.classList.add("nami-setup__batch-path-label");
      pathValue.classList.add("nami-setup__batch-path-value");
      renderText(label, `${labelText}: `);
      renderFilesystemText(pathValue, text);
      path.append(label, pathValue);
    }
    sourcePath.title = value.source.text;
    targetPath.title = value.target.text;
    const displayedOptions = value.options;
    const verifySetting = document.createElement("span");
    const deletionSetting = document.createElement("span");
    renderText(verifySetting, `Verify: ${displayedOptions?.verify_after_execute ? "On" : "Off"}`);
    renderText(deletionSetting, `Deletion: ${displayedOptions?.deletion_policy === "additive" ? "Additive" : "Trash"}`);
    settings.append(verifySetting, deletionSetting);
    renderText(message, batchStatus(value));
    const statusMessage = wording(value.recovery?.message ?? value.message);
    message.title = statusMessage;
    statusCell.ariaDescription = statusMessage;
    const removable = value.state === "queued" || (value.state === "submitting"
      && value.stage === "preparing");
    remove.disabled = !removable;
    remove.hidden = !removable;
    if (!removable) item.tabIndex = 0;
    remove.ariaLabel = value.state === "queued" ? "Remove queued pair" : "Remove pending folder pair";
    remove.addEventListener("click", () => handlers.onRemoveBatchRow(value));
    folders.append(sourcePath, targetPath);
    statusCell.append(message);
    actionCell.append(remove);
    item.append(folders, settings, statusCell, actionCell);
  }

  function renderBatch(rows) {
    batchRows.setRows(rows);
    batch.hidden = rows.length === 0;
    const hasRetryable = rows.some((row) => row.state === "queued"
      || (row.state === "submitting" && row.recovery?.canCheck && !row.recovery.checking));
    clearBatch.disabled = !rows.some((row) => ["created", "refused", "stopped"].includes(row.state));
    startBatch.disabled ||= !hasRetryable;
  }

  function renderPlanAgain(snapshot, mounts, editable) {
    planAgainChoices.replaceChildren();
    if (snapshot === null) return;
    for (const [purpose, state, candidates] of [
      ["source", snapshot.source_state, snapshot.source_candidates],
      ["target", snapshot.target_state, snapshot.target_candidates],
    ]) {
      if (state !== "ambiguous") continue;
      const group = document.createElement("div");
      const label = document.createElement("p");
      renderText(label, `Choose the current ${purpose} mount`);
      group.append(label);
      for (const candidate of candidates) {
        const button = createButton("", "nami-button nami-setup__mount");
        button.dataset.selected = String(mounts[purpose] === candidate);
        renderFilesystemText(button, candidate);
        button.disabled = !editable;
        button.addEventListener("click", () => handlers.onPlanAgainMount(purpose, candidate));
        group.append(button);
      }
      planAgainChoices.append(group);
    }
  }

  // view: the Setup facts app.js derives beside the form (the task's session
  // state, page batch, recent-pair probes, start and close outcomes).
  function render(model, view) {
    const setup = model.setup;
    if (setup === null) {
      browse?.suspend();
      mode.element.hidden = true;
      root.hidden = true;
      return;
    }
    root.hidden = false;
    // An Edit setup draft: the task keeps what it started with until the draft
    // starts in its place. The task's type stays, and pairs are for new tasks.
    const draft = model.draft === true;
    renderText(heading, draft ? "Edit setup" : "Setup");
    if (draft) {
      renderText(guidance, DRAFT_NOTE);
      guidance.hidden = false;
    } else if (view.restored) {
      renderText(guidance, [view.restored.guidance, wording(view.restored.kept)].filter(Boolean).join(" "));
      guidance.hidden = false;
    } else if (setup.setup_state === "frozen" && setup.task_kind === "sync-plan") {
      const message = model.artifactReady
        ? "Plan is ready. Plan again resolves the reviewed identities freshly."
        : view.sessionState === "active"
          ? "Planning is in progress. Reviewed folders and options are frozen."
          : "This plan's reviewed folders and options are frozen.";
      renderText(guidance, message);
      guidance.hidden = false;
    } else if (setup.task_kind === "inventory") {
      renderText(
        guidance,
        view.sessionState === "active"
          ? "Inventory is being created from the selected root."
          : "This inventory's reviewed root is frozen.",
      );
      guidance.hidden = false;
    } else if (model.origin != null && model.origin.revision === model.revision) {
      // Opened from History: where the folders came from, until the form changes.
      renderText(guidance, wording(model.origin.message));
      guidance.hidden = false;
    } else {
      renderText(guidance, "");
      guidance.hidden = true;
    }
    // The first showing of a Setup opened from History takes the focus that
    // History, gone with its button, dropped; focus held elsewhere stays.
    if (model.origin != null && !originsShown.has(model.origin)) {
      originsShown.add(model.origin);
      const active = document.activeElement;
      if (active == null || active === document.body) heading.focus();
    }
    // Opening took the review and its focus away.
    if (draft && !draftShown) heading.focus();
    draftShown = draft;
    const editable = model.editable;
    const starts = editable && !draft;
    const locked = model.attempt !== null;
    const controlsEditable = editable && !locked && !view.batchRunning
      && !view.closePending;
    const browseTask = setup.task_kind === "comparison" || setup.task_kind === "storage";
    const selectedMode = browseTask ? "browse" : setup.task_kind ?? model.mode;
    const recents = setup.recents ?? { sources: [], targets: [], pairs: [] };
    const nextLocationContext = `${selectedMode}\u0000${controlsEditable}\u0000${model.source.text}\u0000${model.target.text}`;
    if (renderedModel !== null && (renderedModel !== model || locationContext !== nextLocationContext)) {
      const sourcePopupHadFocus = source.setOpen(false, false, true);
      const targetPopupHadFocus = target.setOpen(false, false, true);
      const popupHadFocus = sourcePopupHadFocus || targetPopupHadFocus;
      if (popupHadFocus && !controlsEditable) heading.focus();
    }
    renderedModel = model;
    locationContext = nextLocationContext;
    mode.element.hidden = !starts;
    mode.render([["sync-plan", "Sync"], ["inventory", "Integrity"], ["browse", "Browse"]].map(([id, label]) => ({
      id, label, current: id === selectedMode, available: controlsEditable && !view.modeLocked,
      reason: !controlsEditable ? "Task type is locked while Setup is busy."
        : view.modeLocked ? "Task type is locked while its batch is paused." : null,
    })));
    // Sync and Integrity folder checks can finish while Browse is showing.
    const feedback = selectedMode === "browse" ? view.browseBlock ?? model.browse.actionMessage : model.actionMessage;
    const actionText = wording(model.attempt?.recovery?.message
      ?? view.startRecovery?.message ?? feedback ?? view.startNotice ?? view.batchMessage) ?? "";
    if (selectedMode === "browse" && (starts || browseTask)) {
      browse ??= createBrowse(callbacks);
      if (browse.compare.parentElement !== root) {
        presets?.suspend();
        root.replaceChildren(browse.compare, browse.storage);
      }
      const enabled = (editable || browseTask) && !view.replaced && !locked && !view.batchRunning
        && !view.closePending && (!view.restored || view.restored.offered);
      const notice = [actionText || view.restored?.guidance, wording(view.restored?.kept)].filter(Boolean).join(" ");
      browse.render(model, enabled, notice, view.restored, view.browseBlock);
      return;
    }
    if (setupCard.parentElement !== root) {
      browse.suspend();
      root.replaceChildren(...cards);
    }
    renderText(actionMessage, actionText);
    actionMessage.hidden = actionText.length === 0;
    renderLocation(source, model.source, recents.sources, controlsEditable, selectedMode === "inventory" ? "Root" : "Source");
    renderLocation(target, model.target, recents.targets, controlsEditable, "Target");
    target.field.hidden = selectedMode === "inventory";
    if (selectedMode === "inventory") target.status.hidden = true;
    actionStatus.hidden = [actionMessage, source.status, target.status, guidance].every((item) => item.hidden);
    recentCard.hidden = selectedMode === "inventory" || Boolean(view.restored);
    renderRecentPairs(recents.pairs ?? [], view.recentPairAvailability, controlsEditable && selectedMode === "sync-plan");
    refreshRecents.disabled = !controlsEditable;
    presets?.render({
      visible: editable, editable: controlsEditable, model,
      kind: selectedMode === "inventory" ? "inventory" : "sync",
      source: model.source.location,
      target: selectedMode === "inventory" ? null : model.target.location,
      options: model.options,
    });
    const hasOptions = model.options !== null;
    options.hidden = !hasOptions || selectedMode === "inventory";
    moreSummary.ariaExpanded = String(moreExpanded);
    advancedOptions.hidden = !moreExpanded;
    if (hasOptions) {
      additive.input.checked = model.options.deletion_policy === "additive";
      optionInputs.forEach((input, key) => {
        input.checked = key in model.options ? model.options[key] : model.options.preservation[key];
      });
      renderFilters(model.options.filters, controlsEditable && selectedMode === "sync-plan");
    } else {
      renderFilters([], false);
    }
    additive.input.disabled = !controlsEditable || !hasOptions;
    optionInputs.forEach((input) => { input.disabled = !controlsEditable; });
    ads.input.disabled = true;
    const checkable = model.attempt?.recovery?.canCheck && model.attempt.running && !model.attempt.recovery.checking;
    const retryKind = !checkable ? null : draft ? selectedMode : model.attempt.kind;
    // The draft's start keeps the focus until its answer.
    const held = draft && locked && model.attempt.running && !checkable ? "true" : null;
    const sourceNeedsMount = model.source.location?.state === "ambiguous";
    const targetNeedsMount = model.target.location?.state === "ambiguous";
    const sourceChoosing = model.source.pending && !model.source.admissionPromise;
    const targetChoosing = model.target.pending && !model.target.admissionPromise;
    renderText(startPlan, retryKind === "sync-plan" ? "Check outcome" : "Create plan");
    renderText(startInventory, retryKind === "inventory" ? "Check outcome" : "Create inventory");
    renderText(planAgain, retryKind === "plan-again" ? "Check outcome" : "Plan again");
    edit.hidden = !view.restored?.offered;
    edit.disabled = !view.restored?.canEdit;
    startPlan.hidden = selectedMode !== "sync-plan" || !editable;
    startPlan.disabled = held !== null ? false : retryKind === "sync-plan"
      ? view.batchRunning || view.closePending
      : !controlsEditable || view.startWaits || sourceChoosing || targetChoosing || view.batchPending || !model.source.text || !model.target.text || sourceNeedsMount || targetNeedsMount;
    startInventory.hidden = selectedMode !== "inventory" || !editable;
    startInventory.disabled = held !== null ? false : retryKind === "inventory"
      ? view.batchRunning || view.closePending
      : !controlsEditable || view.startWaits || sourceChoosing || view.batchPending || !model.source.text || sourceNeedsMount;
    addPair.hidden = selectedMode !== "sync-plan" || !starts;
    startPlan.ariaDisabled = startInventory.ariaDisabled = held;
    // Only a start not yet sent can be canceled.
    cancelCheck.hidden = held === null || model.attempt.dispatched;
    back.hidden = !draft;
    addPair.disabled = !controlsEditable || view.batchRunning || sourceChoosing || targetChoosing
      || view.batchUnknown
      || !model.source.text || !model.target.text || sourceNeedsMount || targetNeedsMount || view.addingPair
      || view.batchFull;
    renderText(startBatch, view.canCheckBatch ? "Check outcome" : "Create batch");
    startBatch.disabled = !starts || selectedMode !== "sync-plan" || view.closePending || locked
      || (!view.canCheckBatch && (view.batchRunning || view.batchHalted || view.batchUnknown
        || view.batch.every((row) => row.state !== "queued")));
    planAgain.hidden = Boolean(view.restored) || !model.canPlanAgain;
    const unresolved = setup.plan_again !== null && [
      [setup.plan_again.source_state, model.planAgainMounts.source],
      [setup.plan_again.target_state, model.planAgainMounts.target],
    ].some(([state, mount]) => state === "ambiguous" && mount === null);
    planAgain.disabled = retryKind === "plan-again"
      ? view.batchRunning || view.closePending
      : view.closePending || !model.canPlanAgain || locked || view.batchRunning || view.batchPending || unresolved;
    if (view.restored?.opening) {
      planAgain.hidden = false;
      planAgain.disabled = view.closePending;
      renderText(planAgain, "Open anyway");
    } else if (view.restored?.offered) {
      planAgain.hidden = false;
      planAgain.disabled = !checkable && !view.restored.canStart;
      renderText(planAgain, checkable ? "Check outcome" : view.restored.interrupted ? "Retry"
        : selectedMode === "inventory" ? "Full scan" : "Plan again");
    }
    renderPlanAgain(setup.plan_again, model.planAgainMounts, !locked && !view.batchRunning);
    if (view.originPending) {
      startInventory.hidden = true;
      planAgain.hidden = true;
    }
    renderBatch(view.batch);
  }
  return Object.freeze({
    element: root, modeSelector: mode.element, render,
    suspend() {
      browse?.suspend();
      mode.element.hidden = true;
      draftShown = false;
      presets?.suspend();
    },
  });
}
