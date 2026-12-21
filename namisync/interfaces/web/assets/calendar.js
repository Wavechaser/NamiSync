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
const valid = (value) => value.getUTCFullYear() >= 1 && value.getUTCFullYear() <= 9999;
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

export function createCalendar({ range = false, onApply = () => {} } = {}) {
  const root = document.createElement("div");
  root.className = "nami-calendar";
  const prompt = range ? "Select a date range" : "Select a date";
  const trigger = button("", open);
  trigger.className = "nami-button nami-calendar__field";
  trigger.ariaHasPopup = "dialog";
  trigger.ariaExpanded = "false";
  const caption = document.createElement("span");
  renderText(caption, prompt);
  trigger.append(caption, createIcon(document, "calendar", "sm"));
  const popup = document.createElement("dialog");
  popup.className = "nami-calendar__popup";
  popup.ariaLabel = prompt;
  const header = document.createElement("div");
  const title = button("", () => show(cursor, level + 1));
  const previous = button("Previous", () => move(-1), "chevron-up");
  const next = button("Next", () => move(1), "chevron-down");
  header.append(title, previous, next);
  const grid = document.createElement("div");
  grid.className = "nami-calendar__grid";
  grid.setAttribute("role", "group");
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  const footer = document.createElement("div");
  const apply = button("Apply", () => {
    committed = draft;
    renderText(caption, summary(committed));
    close();
    onApply(...committed.slice(0, range ? 2 : 1).map(iso));
  });
  apply.className = "nami-button nami-button--primary";
  const cancel = button("Cancel", close);
  cancel.className = "nami-button";
  footer.append(apply, cancel);
  popup.append(header, grid, status, footer);
  root.append(trigger, popup);

  let committed = [];
  let draft;
  let cursor;
  let level;
  let current;
  let days;
  function open() {
    current = today();
    draft = committed;
    popup.showModal();
    trigger.ariaExpanded = "true";
    show(draft[0] ?? current, 0);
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

  function select(value) {
    if (level) return show(value, level - 1);
    draft = !range ? [value, value] : draft.length === 1 ? ordered(draft[0], value) : [value];
    show(value, 0);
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
  grid.addEventListener("pointerleave", () => paint());

  // Day, month and decade pages share one roving focus position.
  function shifted(months) {
    const year = cursor.getUTCFullYear();
    const month = cursor.getUTCMonth() + months;
    return date(year, month, Math.min(cursor.getUTCDate(), date(year, month + 1, 0).getUTCDate()));
  }

  function move(direction, focus = false) {
    const value = shifted(direction * [1, 12, 120][level]);
    if (valid(value)) show(value, level, focus);
  }

  // Page immediately on a wheel notch. Group small precision-scroll deltas
  // so a single gesture doesn't race through many pages.
  let lastWheel = -Infinity;
  let distance = 0;
  grid.addEventListener("wheel", (event) => {
    if (event.ctrlKey || !event.deltaY || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
    event.preventDefault();
    const fresh = event.timeStamp - lastWheel > 180;
    lastWheel = event.timeStamp;
    if (fresh || distance * event.deltaY < 0) distance = 0;
    distance += event.deltaY;
    if (!fresh && event.deltaMode === WheelEvent.DOM_DELTA_PIXEL && Math.abs(distance) < 40) return;
    distance = 0;
    move(Math.sign(event.deltaY), grid.contains(document.activeElement));
  }, { passive: false });

  function show(value, zoom, focus = true) {
    cursor = value;
    level = zoom;
    const year = value.getUTCFullYear();
    const month = value.getUTCMonth();
    const decade = year - year % 10;
    const unit = ["month", "year", "decade"][level];
    const step = [1, 12, 120][level];
    const label = [heading(value), String(year), Math.max(1, decade) + " – " + (decade + 9)][level];
    renderText(title, label);
    title.disabled = level === 2;
    grid.ariaLabel = label;
    previous.ariaLabel = "Previous " + unit;
    next.ariaLabel = "Next " + unit;
    previous.disabled = !valid(shifted(-step));
    next.disabled = !valid(shifted(step));
    grid.replaceChildren();
    grid.dataset.view = unit;
    days = new Map();
    function option(point, text, name, active, outside) {
      const cell = button("", () => select(point));
      const face = document.createElement("span");
      renderText(face, text);
      cell.append(face);
      cell.className = "nami-calendar__cell";
      cell.ariaLabel = name;
      cell.tabIndex = active ? 0 : -1;
      cell.disabled = !valid(point);
      if (outside) cell.classList.add("is-outside");
      grid.append(cell);
      return cell;
    }
    if (!level) {
      for (const weekday of ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"]) {
        const day = document.createElement("span");
        renderText(day, weekday);
        grid.append(day);
      }
      const offset = date(year, month).getUTCDay();
      for (let i = 1 - offset; i <= 42 - offset; i++) {
        const point = date(year, month, i);
        const cell = option(point, String(point.getUTCDate()), full(point), +point === +value,
          point.getUTCMonth() !== month);
        if (+point === +current) cell.ariaCurrent = "date";
        days.set(cell, point);
        cell.addEventListener("pointerenter", () => paint(point));
      }
      paint();
    } else {
      for (let i = 0; i < 12; i++) {
        const point = level === 1 ? shifted(i - month) : shifted(12 * (decade - 1 + i - year));
        const text = level === 1 ? monthName(point) : String(point.getUTCFullYear());
        option(point, text, level === 1 ? heading(point) : text, +point === +value,
          level === 2 && (i === 0 || i === 11));
      }
    }
    apply.disabled = draft.length !== 2;
    renderText(status, !draft.length ? (range ? "Choose a start date" : prompt)
      : draft.length === 1 ? short(draft[0]) + " · Choose an end date" : summary(draft));
    if (focus || document.activeElement.disabled) grid.querySelector('[tabindex="0"]').focus({ preventScroll: true });
  }

  grid.addEventListener("keydown", (event) => {
    const columns = level ? 4 : 7;
    const delta = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns }[event.key];
    if (delta) {
      event.preventDefault();
      const point = level ? shifted(delta * (level === 1 ? 1 : 12))
        : date(cursor.getUTCFullYear(), cursor.getUTCMonth(), cursor.getUTCDate() + delta);
      if (valid(point)) show(point, level);
    } else if (event.key === "PageUp" || event.key === "PageDown") {
      event.preventDefault();
      move(event.key === "PageUp" ? -1 : 1, true);
    }
  });
  return root;
}
