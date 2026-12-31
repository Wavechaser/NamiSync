import { renderFilesystemText, renderText } from "./render.js";

export function installNotifications(root, createNotificationCommands) {
  const toggle = root.querySelector("#notifications-enabled");
  const kinds = root.querySelector("#notifications-kinds");
  const status = root.querySelector("#notifications-status");
  const actions = root.querySelector("#notifications-actions");
  const refresh = root.querySelector("#notifications-refresh");
  const repair = root.querySelector("#notifications-repair");
  const choices = [];

  function saveKinds() {
    void commands.save({ kinds: choices.filter(input => input.checked).map(input => input.value) });
  }

  for (const [value, caption] of [
    ["sync-execution", "Sync execution"], ["baseline", "Baseline"],
    ["verify", "Verify"], ["rebaseline", "Rebaseline"],
    ["sync-plan", "Plan"], ["inventory", "Inventory scan"],
    ["comparison", "Compare"], ["storage", "Storage scan"],
    ["sync-verify-started", "When Sync starts verification"],
  ]) {
    const input = document.createElement("input");
    input.type = "checkbox";
    input.className = "nami-checkbox";
    input.value = value;
    input.addEventListener("change", saveKinds);
    choices.push(input);
    const label = document.createElement("label");
    if (value === "sync-verify-started") label.className = "nami-settings__phase";
    label.append(input, caption);
    kinds.append(label);
  }

  // Keep keyboard focus while a change is pending.
  for (const input of [toggle, ...choices]) {
    input.addEventListener("click", event => {
      if (input.ariaDisabled === "true") event.preventDefault();
    });
  }

  const commands = createNotificationCommands((current, pending, message) => {
    const unknown = !current || current.issue === "registration";
    const unreadable = current?.issue === "selection";
    toggle.disabled = unknown || (unreadable && !current.enabled);
    toggle.checked = current?.enabled === true;
    toggle.ariaDisabled = String(pending || toggle.disabled);
    kinds.hidden = unknown || (!current.enabled && !unreadable);
    for (const input of choices) {
      input.checked = current?.kinds.includes(input.value) ?? false;
      input.ariaDisabled = String(pending);
    }
    renderText(status, message);
    status.hidden = !message;
    actions.hidden = pending || !(unknown || current.issue);
    repair.hidden = !unreadable;
  });
  toggle.addEventListener("change", () => { void commands.save({ enabled: toggle.checked }); });
  refresh.addEventListener("click", () => { void commands.open(); });
  repair.addEventListener("click", saveKinds);
  return Object.freeze({ open: commands.open });
}

export function installSetupDefaults(root, createSettingsCommands) {
  const controls = root.querySelector("#setup-defaults-controls");
  const status = root.querySelector("#setup-defaults-status");
  const save = root.querySelector("#setup-defaults-save");
  const refresh = root.querySelector("#setup-defaults-refresh");
  if (![controls, status, save, refresh].every((value) => value instanceof HTMLElement)) {
    throw new TypeError("Setup defaults controls are unavailable");
  }
  const inputs = new Map();

  function toggle(key, caption, unavailable = false) {
    const label = document.createElement("label");
    label.className = "nami-toggle nami-settings__option";
    const input = document.createElement("input");
    input.type = "checkbox";
    input.className = "nami-toggle__control";
    input.setAttribute("role", "switch");
    input.dataset.defaultOption = key;
    const text = document.createElement("span");
    renderText(text, caption);
    label.append(input, text);
    controls.append(label);
    if (unavailable) {
      input.disabled = true;
      label.title = "Alternate data stream preservation is unavailable.";
      return;
    }
    inputs.set(key, input);
    input.addEventListener("change", () => {
      commands.edit(key, key === "deletion_policy" ? (input.checked ? "additive" : "trash") : input.checked);
    });
  }

  toggle("verify_after_execute", "Verify execution");
  toggle("deletion_policy", "Additive sync");
  toggle("trash_on_update", "Move replaced target files to trash");
  toggle("preserve_created", "Preserve creation time");
  toggle("preserve_acl", "Preserve access control lists");
  toggle("propagate_source_casing", "Use source casing");
  toggle("preserve_ads", "Preserve alternate data streams", true);

  const filters = document.createElement("div");
  filters.className = "nami-settings__filters";
  const filterLabel = document.createElement("label");
  filterLabel.htmlFor = "defaults-filter";
  renderText(filterLabel, "Exclude filters");
  const filterControls = document.createElement("div");
  filterControls.className = "nami-settings__filter-controls";
  const filterInput = document.createElement("input");
  filterInput.id = "defaults-filter";
  filterInput.className = "nami-input";
  filterInput.type = "text";
  filterInput.autocomplete = "off";
  filterInput.spellcheck = false;
  const add = document.createElement("button");
  add.type = "button";
  add.className = "nami-button";
  renderText(add, "Add filter");
  const list = document.createElement("ul");
  list.className = "nami-settings__filter-list";
  filterControls.append(filterInput, add);
  filters.append(filterLabel, filterControls, list);
  controls.append(filters);

  function addFilter() {
    if (commands.addFilter(filterInput.value)) filterInput.value = "";
  }
  add.addEventListener("click", addFilter);
  filterInput.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    addFilter();
  });

  function render({ draft, enabled, canSave, recovery, pending, statusText }) {
    for (const [key, input] of inputs) {
      input.disabled = !enabled;
      input.checked = key === "deletion_policy" ? draft[key] === "additive" : draft[key] === true;
    }
    filterInput.disabled = !enabled;
    add.disabled = !enabled;
    list.replaceChildren();
    for (const [index, value] of draft.filters.entries()) {
      const item = document.createElement("li");
      const text = document.createElement("span");
      renderFilesystemText(text, value);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "nami-button";
      renderText(remove, "Remove");
      remove.disabled = !enabled;
      remove.addEventListener("click", () => commands.removeFilter(index));
      item.append(text, remove);
      list.append(item);
    }
    save.disabled = !canSave;
    refresh.hidden = !recovery;
    refresh.disabled = pending;
    renderText(status, statusText);
    status.hidden = statusText.length === 0;
  }

  const commands = createSettingsCommands(render);
  save.addEventListener("click", () => { void commands.save(); });
  refresh.addEventListener("click", () => { void commands.open(); });
  return Object.freeze({ open: commands.open });
}
