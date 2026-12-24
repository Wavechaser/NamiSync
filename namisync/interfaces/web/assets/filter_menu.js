import { createIcon } from "./icons.js";
import { renderText } from "./render.js";

// How a trigger's menu opens, places itself, moves the focus and closes. items: its
// item elements, in order. canOpen: asked at each opening.
function createPopupMenu(root, trigger, menu, items, canOpen = () => true) {
  const view = document.defaultView;

  function close() {
    menu.hidden = true;
    trigger.ariaExpanded = "false";
    document.removeEventListener("pointerdown", outside);
    document.removeEventListener("visibilitychange", foreground);
    document.removeEventListener("scroll", scrolled, true);
    view.removeEventListener("blur", close);
    view.removeEventListener("resize", place);
  }
  function outside(event) { if (!root.contains(event.target)) close(); }
  function foreground() { if (document.hidden) close(); }
  // Only a scroll that moves the trigger: a list that follows its run scrolls by itself.
  function scrolled(event) { if (event.target.contains(root)) close(); }
  function place() {
    const rect = trigger.getBoundingClientRect();
    const boundary = root.closest(".nami-work-panel")?.getBoundingClientRect();
    const top = Math.max(0, boundary?.top ?? 0);
    const bottom = Math.min(view.innerHeight, boundary?.bottom ?? view.innerHeight);
    const below = bottom - rect.bottom - 8;
    const above = rect.top - top - 8;
    const upwards = below < 240 && above > below;
    menu.style.setProperty("inset-block-start", upwards ? "auto" : "calc(100% + var(--space-1))");
    menu.style.setProperty("inset-block-end", upwards ? "calc(100% + var(--space-1))" : "auto");
    menu.style.setProperty("max-block-size", `${Math.max(32, Math.min(384, upwards ? above : below))}px`);
  }
  function open(last = false) {
    if (!canOpen()) return;
    menu.hidden = false;
    trigger.ariaExpanded = "true";
    place();
    document.addEventListener("pointerdown", outside);
    document.addEventListener("visibilitychange", foreground);
    document.addEventListener("scroll", scrolled, true);
    view.addEventListener("blur", close);
    view.addEventListener("resize", place);
    items[last ? items.length - 1 : 0].focus();
  }
  trigger.addEventListener("click", () => { if (menu.hidden) open(); else close(); });
  trigger.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      open(event.key === "ArrowUp");
    }
  });
  root.addEventListener("focusout", (event) => { if (!root.contains(event.relatedTarget)) close(); });
  menu.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
      trigger.focus();
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const index = items.indexOf(document.activeElement);
      const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1
        : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items[next].focus();
    }
  });
  return Object.freeze({ close });
}

// A button that opens a menu of actions. entries: each {id, label, glyph, run}, in
// order. One that cannot be used stays in reach of the keyboard and says why.
export function createActionMenu(label, entries) {
  const root = document.createElement("div");
  root.className = "nami-action-menu";
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "nami-button nami-action-menu__trigger";
  trigger.dataset.action = "action-menu";
  trigger.ariaHasPopup = "menu";
  trigger.ariaExpanded = "false";
  const caption = document.createElement("span");
  renderText(caption, label);
  trigger.append(caption, createIcon(document, "chevron-down", "sm"));
  const menu = document.createElement("div");
  menu.className = "nami-menu nami-action-menu__popup";
  menu.setAttribute("role", "menu");
  menu.ariaLabel = label;
  menu.hidden = true;
  root.append(trigger, menu);
  const items = new Map();
  for (const entry of entries) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "nami-menu__item nami-action-menu__item";
    item.setAttribute("role", "menuitem");
    item.tabIndex = -1;
    item.dataset.action = entry.id;
    const text = document.createElement("span");
    renderText(text, entry.label);
    const reason = document.createElement("span");
    reason.className = "nami-action-menu__reason";
    item.append(createIcon(document, entry.glyph, "sm"), text, reason);
    item.addEventListener("click", () => {
      if (item.ariaDisabled === "true") return;
      popup.close();
      // The entry is gone from view: what it does, a dialog or a notice, comes back to the trigger.
      trigger.focus();
      entry.run();
    });
    items.set(entry.id, item);
    menu.append(item);
  }
  const popup = createPopupMenu(root, trigger, menu, [...items.values()]);

  // reasons: by entry id, why it cannot be used now, or null.
  function render(reasons) {
    for (const { id, label: name } of entries) {
      const item = items.get(id);
      const reason = item.children[2];
      item.ariaDisabled = String(reasons[id] !== null);
      item.ariaLabel = reasons[id] === null ? name : `${name}. ${reasons[id]}`;
      renderText(reason, reasons[id] ?? "");
      reason.hidden = reasons[id] === null;
    }
  }
  return Object.freeze({ element: root, trigger, render });
}

// noun: what the trigger's name counts, one of them if compact: the trigger is then
// its icon and the count alone, and its name says the rest.
export function createFilterMenu(categories, onChange, label = "Filters", noun = "items", compact = false) {
  const root = document.createElement("div");
  root.className = "nami-filter-menu";
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "nami-button nami-filter-menu__trigger";
  trigger.dataset.action = "filter-menu";
  trigger.ariaHasPopup = "menu";
  trigger.ariaExpanded = "false";
  const caption = document.createElement("span");
  renderText(caption, label);
  const activeCount = document.createElement("span");
  activeCount.className = "nami-filter-count";
  const filterIcon = createIcon(document, "filter", "sm");
  const filledFilterIcon = createIcon(document, "filter-filled", "sm");
  const chevron = createIcon(document, "chevron-down", "sm");
  const filledChevron = createIcon(document, "chevron-down-filled", "sm");
  trigger.append(filterIcon, filledFilterIcon, ...compact ? [activeCount] : [caption, activeCount, chevron, filledChevron]);
  const menu = document.createElement("div");
  menu.className = "nami-menu nami-filter-menu__popup";
  menu.setAttribute("role", "menu");
  menu.ariaLabel = "Filter categories";
  menu.hidden = true;
  root.append(trigger, menu);
  const items = new Map();
  const labels = new Map();
  let selected = new Set();
  let disabled = true;

  for (const [key, label] of [["all", "All"], ...categories]) {
    const item = document.createElement("button");
    item.type = "button";
    item.className = "nami-menu__item nami-filter-menu__item";
    item.setAttribute("role", "menuitemcheckbox");
    item.tabIndex = -1;
    item.dataset.filter = key;
    const check = createIcon(document, "checkmark", "sm");
    check.classList.add("nami-filter-menu__check");
    const text = document.createElement("span");
    renderText(text, label);
    const count = document.createElement("span");
    count.className = "nami-filter-count";
    item.append(check, text, count);
    item.addEventListener("click", () => {
      if (disabled) return;
      const next = new Set(selected);
      if (key === "all") next.clear();
      else if (next.has(key)) next.delete(key);
      else next.add(key);
      onChange(next);
    });
    items.set(key, item);
    labels.set(key, label);
    menu.append(item);
  }

  const { close } = createPopupMenu(root, trigger, menu, [...items.values()], () => !disabled);

  function render(filters, counts, pending, matched = null, total = counts.all) {
    selected = new Set(filters);
    disabled = pending;
    trigger.ariaDisabled = String(disabled);
    trigger.dataset.active = String(selected.size > 0);
    // An active trigger is accented, so its icons are Filled, as on Resume
    // even while a pending request disables it.
    const accented = selected.size > 0;
    filterIcon.hidden = chevron.hidden = accented;
    filledFilterIcon.hidden = filledChevron.hidden = !accented;
    if (compact) {
      const counted = `${total} ${noun}${total === 1 ? "" : "s"}`;
      trigger.ariaLabel = trigger.title = `${label}, ${matched === null ? counted : `${matched} of ${counted} shown`}`;
    } else trigger.ariaLabel = matched === null ? label : `${label} ${matched} of ${total} ${noun}`;
    renderText(caption, matched === null ? label : `${label} ·`);
    renderText(activeCount, matched !== null ? `${matched}/${total}` : compact ? String(total) : "");
    for (const [key, item] of items) {
      item.ariaChecked = String(key === "all" ? selected.size === 0 : selected.has(key));
      item.ariaDisabled = String(disabled);
      const count = counts[key];
      renderText(item.children[2], count === undefined ? "" : String(count));
      item.children[2].hidden = count === undefined;
      item.ariaLabel = `${labels.get(key)}${count === undefined ? "" : ` ${count}`}`;
    }
  }
  render([], {}, true);
  return Object.freeze({ element: root, render, close, dispose: close });
}
