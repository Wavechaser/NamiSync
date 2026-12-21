import { createIcon } from "./icons.js";
import { renderText } from "./render.js";

// Civil dates use UTC fields only for arithmetic. Today comes from the user's local clock.
function date(year, month, day = 1) {
  const value = new Date(0);
  value.setUTCFullYear(year, month, day);
  return value;
}

function today() {
  const now = new Date();
  return date(now.getFullYear(), now.getMonth(), now.getDate());
}

const iso = (value) => value.toISOString().slice(0, 10);
const format = (options) => new Intl.DateTimeFormat("en-US", { timeZone: "UTC", ...options }).format;
const full = format({ dateStyle: "full" });
const short = format({ dateStyle: "medium" });
const heading = format({ year: "numeric", month: "long" });
const monthName = format({ month: "short" });
const DAY = 86400000;
const ordered = (a, b) => a <= b ? [a, b] : [b, a];
const summary = ([a, b]) => +a === +b ? short(a) : short(a) + " – " + short(b);

function button(label, action, glyph) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = "nami-button nami-button--clear";
  if (glyph) {
    element.ariaLabel = label;
    element.append(createIcon(document, glyph, "sm"));
  } else renderText(element, label);
  element.addEventListener("click", action);
  return element;
}

export function createCalendar({
  openEnded = false, range = openEnded, min = "0001-01-01", max = "9999-12-31", onApply = () => {},
} = {}) {
  const first = new Date(min);
  const last = new Date(max);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(min) || !/^\d{4}-\d{2}-\d{2}$/.test(max)
      || !(first <= last) || first.getUTCFullYear() < 1 || iso(first) !== min || iso(last) !== max) {
    throw new RangeError("Expected ordered calendar dates from 0001-01-01 through 9999-12-31");
  }
  const clamp = (value) => value < first ? first : value > last ? last : value;
  const root = document.createElement("div");
  root.className = "nami-calendar";
  const prompt = openEnded ? "All dates" : range ? "Select a date range" : "Select a date";
  const trigger = button("", open);
  trigger.className = "nami-button nami-calendar__field";
  trigger.ariaHasPopup = "dialog";
  trigger.ariaExpanded = "false";
  const caption = document.createElement("span");
  renderText(caption, prompt);
  trigger.append(caption, createIcon(document, "calendar", "sm"));
  const popup = document.createElement("dialog");
  popup.className = "nami-calendar__popup";
  popup.ariaLabel = openEnded ? "Filter by date" : prompt;
  const modes = new Map();
  if (openEnded) {
    const group = document.createElement("div");
    group.className = "nami-segmented nami-calendar__modes";
    group.setAttribute("role", "radiogroup");
    group.ariaLabel = "Date filter";
    const labels = ["Range", "From", "Through"];
    labels.forEach((label, index) => {
      const item = button(label, () => changeMode(label));
      item.className = "nami-segmented__item";
      item.setAttribute("role", "radio");
      item.addEventListener("keydown", (event) => {
        const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1 }[event.key];
        if (!step) return;
        event.preventDefault();
        const next = labels[(index + step + labels.length) % labels.length];
        changeMode(next);
        modes.get(next).focus();
      });
      modes.set(label, item);
      group.append(item);
    });
    popup.append(group);
  }
  const header = document.createElement("div");
  header.className = "nami-calendar__header";
  const title = button("", () => show(page(cursor) === period ? cursor : midpoint(), level + 1));
  const previous = button("Previous", () => move(-1), "chevron-up");
  const next = button("Next", () => move(1), "chevron-down");
  header.append(title, previous, next);
  const grid = document.createElement("div");
  grid.className = "nami-calendar__grid";
  grid.setAttribute("role", "group");
  const weekdays = document.createElement("div");
  weekdays.className = "nami-calendar__weekdays";
  for (const weekday of ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"]) {
    const day = document.createElement("span");
    renderText(day, weekday);
    weekdays.append(day);
  }
  const viewport = document.createElement("div");
  viewport.className = "nami-calendar__viewport";
  const rows = document.createElement("div");
  rows.className = "nami-calendar__rows";
  viewport.append(rows);
  grid.append(weekdays, viewport);
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  const footer = document.createElement("div");
  const apply = button("Apply", () => {
    committed = draft;
    committedMode = committed.length ? mode : "Range";
    renderText(caption, description());
    close();
    const [start, end] = committed.map(iso);
    if (range) onApply(mode === "Through" ? null : start ?? null, mode === "From" ? null : end ?? null);
    else onApply(start);
  });
  apply.className = "nami-button nami-button--primary";
  const cancel = button("Cancel", close);
  cancel.className = "nami-button";
  footer.append(apply, cancel);
  const clear = button("Clear", () => {
    draft = [];
    mode = "Range";
    show(clamp(current), 0);
  });
  if (openEnded) footer.append(clear);
  popup.append(header, grid, status, footer);
  root.append(trigger, popup);

  let committed = [];
  let committedMode = "Range";
  let mode;
  let draft;
  let cursor;
  let level;
  let current;
  const days = new Map();
  function open() {
    current = today();
    mode = committedMode;
    draft = committed;
    popup.showModal();
    trigger.ariaExpanded = "true";
    show(draft[0] ?? clamp(current), 0);
    position();
    window.addEventListener("resize", position);
  }

  function position() {
    const rect = trigger.getBoundingClientRect();
    const top = rect.bottom + 4;
    const above = rect.top - popup.offsetHeight - 4;
    popup.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - popup.offsetWidth - 8)) + "px";
    const bottomLimit = window.innerHeight - popup.offsetHeight - 8;
    const preferred = top > bottomLimit && above >= 8 ? above : top;
    popup.style.top = Math.max(8, Math.min(preferred, bottomLimit)) + "px";
  }

  function close() {
    window.removeEventListener("resize", position);
    popup.close();
    trigger.ariaExpanded = "false";
    trigger.focus({ preventScroll: true });
  }
  popup.addEventListener("cancel", (event) => {
    event.preventDefault();
    close();
  });
  popup.addEventListener("click", (event) => {
    if (event.target !== popup) return;
    const rect = popup.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right
        || event.clientY < rect.top || event.clientY > rect.bottom) close();
  });

  function changeMode(next) {
    if (mode === next) return;
    mode = next;
    if (draft.length) {
      const anchor = mode === "Through" ? draft.at(-1) : draft[0];
      draft = mode === "Range" ? [anchor] : [anchor, anchor];
      show(anchor, 0, false);
    } else announce();
  }

  function select(value) {
    if (level) return show(clamp(value), level - 1);
    draft = !range || mode !== "Range" ? [value, value] : draft.length === 1 ? ordered(draft[0], value) : [value];
    cursor = value;
    updateFocus(true);
    paint();
    announce();
  }

  function paint(hover) {
    const preview = hover && draft.length === 1;
    const [start, end] = preview ? ordered(draft[0], hover) : draft;
    for (const [cell, value] of days) {
      cell.classList.toggle("is-between", value > start && value < end);
      cell.classList.toggle("is-start", start < end && +value === +start);
      cell.classList.toggle("is-end", start < end && +value === +end);
      cell.classList.toggle("is-preview", Boolean(preview && value >= start && value <= end));
      cell.ariaPressed = String(draft.some((point) => +point === +value));
    }
  }
  viewport.addEventListener("pointerleave", () => paint());

  // Index consecutive weeks, four-month rows or four-year rows. The epoch
  // was a Thursday, so adding four puts Sundays in column zero.
  function index(value) {
    const year = value.getUTCFullYear();
    return level === 2 ? year : level === 1 ? year * 12 + value.getUTCMonth() : +value / DAY + 4;
  }

  function pointAt(i) {
    return level === 2 ? date(i, 0) : level === 1 ? date(0, i) : new Date((i - 4) * DAY);
  }

  function page(value) {
    const year = value.getUTCFullYear();
    return level === 2 ? Math.floor(year / 10) : level === 1 ? year : year * 12 + value.getUTCMonth();
  }

  function pageRow(value) {
    if (level === 2) return Math.floor(page(value) * 10 / 4);
    if (level === 1) return page(value) * 3;
    return Math.floor(index(date(value.getUTCFullYear(), value.getUTCMonth())) / 7);
  }

  let columns, visible, height, origin, bottom, rendered, period;
  const cells = new Map();

  function midpoint() {
    return clamp(pointAt((rendered + Math.floor(visible / 2)) * columns));
  }

  function updateHeader() {
    const value = midpoint();
    period = page(value);
    const decade = period * 10;
    const label = level === 2 ? Math.max(1, decade) + " – " + (decade + 9)
      : level === 1 ? String(period) : heading(value);
    renderText(title, label);
    grid.ariaLabel = label;
    previous.disabled = period <= page(first);
    next.disabled = period >= page(last);
    for (const [i, cell] of cells) cell.classList.toggle("is-outside", page(pointAt(i)) !== period);
  }

  function move(direction, focus = false) {
    const target = period + direction;
    if (target < page(first) || target > page(last)) return;
    const start = level === 2 ? date(target * 10, 0) : level === 1 ? date(target, 0) : date(0, target);
    const month = start.getUTCMonth() + (level ? cursor.getUTCMonth() : 0);
    const year = start.getUTCFullYear() + (level === 2 ? cursor.getUTCFullYear() % 10 : 0);
    const before = origin * height + viewport.scrollTop;
    const interrupted = rows.getAnimations().length > 0;
    show(clamp(date(year, month, Math.min(cursor.getUTCDate(), date(year, month + 1, 0).getUTCDate()))), level, focus);
    // Commit every jump immediately. Slide the buffered rows only for
    // individual header clicks, never queue motion behind repeated clicks.
    if (focus || interrupted || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const distance = origin * height + viewport.scrollTop - before;
    if (Math.abs(distance) > visible * height) return;
    const style = getComputedStyle(rows);
    rows.animate([{ transform: `translateY(${distance}px)` }, { transform: "none" }], {
      duration: parseFloat(style.getPropertyValue("--motion-duration-normal")),
      easing: style.getPropertyValue("--motion-easing-decelerate").trim(),
    });
  }

  function updateFocus(focus) {
    const active = cells.get(index(cursor));
    for (const cell of cells.values()) cell.tabIndex = cell === active ? 0 : -1;
    if (focus) active.focus({ preventScroll: true });
  }

  function addCell(i, before) {
    const value = pointAt(i);
    const cell = button("", () => select(value));
    const face = document.createElement("span");
    renderText(face, level === 2 ? String(i) : level === 1 ? monthName(value) : String(value.getUTCDate()));
    cell.append(face);
    cell.className = "nami-calendar__cell";
    cell.ariaLabel = level === 2 ? String(i) : level === 1 ? heading(value) : full(value);
    cell.disabled = i < index(first) || i > index(last);
    if (level === 2 && (i < 1 || i > 9999)) cell.style.visibility = "hidden";
    if (!level) {
      if (value.getUTCDate() === 1) face.dataset.month = monthName(value);
      if (+value === +current) cell.ariaCurrent = "date";
      days.set(cell, value);
      cell.addEventListener("pointerenter", () => paint(cell.disabled ? undefined : value));
    }
    cells.set(i, cell);
    rows.insertBefore(cell, before);
  }

  // Native scrolling owns pixel movement and inertia. Keep a viewport on
  // either side mounted, retaining overlapping buttons and their focus.
  function render(top, focus) {
    const from = Math.max(origin, top - visible);
    const to = Math.min(bottom + visible, top + 2 * visible + 1);
    for (const [i, cell] of cells) {
      if (i >= from * columns && i < to * columns) continue;
      cell.remove();
      days.delete(cell);
      cells.delete(i);
    }
    let before = null;
    for (let i = to * columns - 1; i >= from * columns; i--) {
      if (!cells.has(i)) addCell(i, before);
      before = cells.get(i);
    }
    rows.style.paddingTop = (from - origin) * height + "px";
    rows.style.paddingBottom = (bottom + visible - to) * height + "px";
    rendered = top;
    updateHeader();
    updateFocus(focus);
    paint(days.get(rows.querySelector("button:enabled:hover")));
  }

  // Bound the native scroll extent even at high zoom with 9,999 years.
  function center(top, offset = 0, focus = false) {
    origin = Math.max(pageRow(first), top - 512);
    bottom = Math.min(pageRow(last), top + 512);
    render(top, focus);
    viewport.scrollTop = (top - origin) * height + offset;
  }

  viewport.addEventListener("scroll", () => {
    if (!popup.open) return;
    // Use the nearest row so fractional device pixels cannot change the
    // displayed period after positioning an exact page.
    const top = Math.min(bottom, origin + Math.round(viewport.scrollTop / height));
    if (top === rendered) return;
    const focus = viewport.contains(document.activeElement);
    const low = top * columns;
    const high = (top + visible) * columns - 1;
    if (index(cursor) < low || index(cursor) > high) {
      cursor = clamp(pointAt(Math.min(high, Math.max(low, index(cursor)))));
    }
    if ((top - origin < visible && origin > pageRow(first))
        || (bottom - top < visible && bottom < pageRow(last))) {
      center(top, viewport.scrollTop - (top - origin) * height, focus);
    } else render(top, focus);
  });

  function show(value, zoom, focus = true) {
    for (const animation of rows.getAnimations()) animation.cancel();
    cursor = value;
    level = zoom;
    columns = level ? 4 : 7;
    visible = level ? 3 : 6;
    const unit = ["month", "year", "decade"][level];
    title.disabled = level === 2;
    previous.ariaLabel = "Previous " + unit;
    next.ariaLabel = "Next " + unit;
    grid.dataset.view = unit;
    rows.replaceChildren();
    cells.clear();
    days.clear();
    height = viewport.getBoundingClientRect().height / visible;
    rows.style.gridAutoRows = height + "px";
    center(pageRow(value), 0, focus || document.activeElement.disabled);
    announce();
  }

  function description() {
    if (!draft.length) return prompt;
    return mode === "Range" ? summary(draft) : mode + " " + short(draft[0]);
  }

  function announce() {
    for (const [label, item] of modes) {
      item.ariaChecked = String(label === mode);
      item.tabIndex = label === mode ? 0 : -1;
    }
    const clearing = !draft.length && committed.length > 0;
    clear.disabled = !draft.length;
    apply.disabled = draft.length !== 2 && !clearing;
    renderText(status, clearing ? prompt
      : !draft.length ? (mode === "Through" ? "Choose an end date" : range ? "Choose a start date" : prompt)
      : draft.length === 1 ? short(draft[0]) + " · Choose an end date" : description());
  }

  grid.addEventListener("keydown", (event) => {
    const delta = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns }[event.key];
    if (delta) {
      event.preventDefault();
      const i = index(cursor) + delta;
      if (i < index(first) || i > index(last)) return;
      cursor = clamp(pointAt(i));
      const cell = cells.get(i);
      const box = cell?.getBoundingClientRect();
      const bounds = viewport.getBoundingClientRect();
      if (!box || box.top < bounds.top - 1 || box.bottom > bounds.bottom + 1) show(cursor, level);
      else updateFocus(true);
    } else if (event.key === "PageUp" || event.key === "PageDown") {
      event.preventDefault();
      move(event.key === "PageUp" ? -1 : 1, true);
    }
  });
  return root;
}
