import { createIcon } from "./icons.js";
import { renderText } from "./render.js";

// A context opening adds one entry before the trigger's usual items.
function createPopupMenu(root, trigger, menu, regularItems, canOpen = () => true) {
  const view = document.defaultView;
  let context = null;

  function close() {
    menu.hidden = true;
    if (context) {
      const { item } = context;
      context = null;
      item.remove();
      delete menu.dataset.context;
      menu.style.setProperty("inset-inline-start", "");
    }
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
    if (context) {
      const top = root.getBoundingClientRect().top;
      menu.style.setProperty("inset-block-end", "auto");
      menu.style.setProperty("max-block-size", `${view.innerHeight - top - 8}px`);
      const bounds = menu.getBoundingClientRect();
      const x = Math.max(8, Math.min(context.x, view.innerWidth - bounds.width - 8));
      const y = Math.max(top, Math.min(context.y, view.innerHeight - bounds.height - 8));
      menu.style.setProperty("inset-inline-start", `${x}px`);
      menu.style.setProperty("inset-block-start", `${y}px`);
      menu.style.setProperty("max-block-size", `${view.innerHeight - y - 8}px`);
      return;
    }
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
  function open(last = false, at = null) {
    if (!canOpen()) return;
    if (context) close();
    if (at) {
      context = at;
      menu.dataset.context = "true";
      menu.insertBefore(at.item, regularItems[0]);
    }
    menu.hidden = false;
    trigger.ariaExpanded = "true";
    place();
    document.addEventListener("pointerdown", outside);
    document.addEventListener("visibilitychange", foreground);
    document.addEventListener("scroll", scrolled, true);
    view.addEventListener("blur", close);
    view.addEventListener("resize", place);
    (at?.item ?? regularItems[last ? regularItems.length - 1 : 0]).focus();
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
    if (event.key === "Escape" || (context && event.key === "Tab")) {
      if (event.key === "Escape") event.preventDefault();
      close();
      trigger.focus();
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const items = context ? [context.item, ...regularItems] : regularItems;
      const index = items.indexOf(document.activeElement);
      const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1
        : (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
      items[next].focus();
    }
  });
  return Object.freeze({ close, open });
}

// The context entry mirrors a neighboring button. The other actions use
// the very same menu items and live reasons for either opening.
export function createActionMenu(label, entries, contextEntry) {
  const root = document.createElement("div");
  root.className = "nami-action-menu";
  const trigger = document.createElement("button");
  trigger.type = "button";
  trigger.className = "nami-button nami-button--clear nami-action-menu__trigger";
  trigger.dataset.action = "action-menu";
  trigger.ariaHasPopup = "menu";
  trigger.ariaExpanded = "false";
  trigger.ariaLabel = trigger.title = label;
  trigger.append(createIcon(document, "chevron-down", "sm"));
  const menu = document.createElement("div");
  menu.className = "nami-menu nami-action-menu__popup";
  menu.setAttribute("role", "menu");
  menu.ariaLabel = label;
  menu.hidden = true;
  root.append(trigger, menu);
  function actionItem(entry) {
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
    return item;
  }
  const items = new Map(entries.map((entry) => [entry.id, actionItem(entry)]));
  menu.append(...items.values());
  const popup = createPopupMenu(root, trigger, menu, [...items.values()]);
  const { button, id, glyph } = contextEntry;
  const extra = actionItem({ id, glyph, label: button.ariaLabel, run: () => button.click() });
  extra.children[2].hidden = true;
  function openAt(x, y) { popup.open(false, { x, y, item: extra }); }

  // reasons: by entry id, why it cannot be used now, or null.
  function render(reasons) {
    extra.ariaDisabled = String(button.disabled);
    extra.ariaLabel = button.ariaLabel;
    renderText(extra.children[1], button.ariaLabel);
    for (const { id, label: name } of entries) {
      const item = items.get(id);
      const reason = item.children[2];
      item.ariaDisabled = String(reasons[id] !== null);
      item.ariaLabel = reasons[id] === null ? name : `${name}. ${reasons[id]}`;
      renderText(reason, reasons[id] ?? "");
      reason.hidden = reasons[id] === null;
    }
  }
  return Object.freeze({ element: root, trigger, render, openAt });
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
