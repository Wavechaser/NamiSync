import { updateText } from "./render.js";

// The title strip's SelectorBar-style selector: text options in a radiogroup,
// the current one marked. render(options) takes every option in order as
// {id, label, available, current, reason}; choosing an available option calls
// onSelect(id). One Tab stop sits on the current option. Arrows move focus over
// every option, wrapping, and activate an available one as a click does. An
// unavailable option is aria-disabled and never activates; while it has the
// pointer, or focus with the pointer not on another unavailable option, its
// reason shows in a tooltip that describes it, and Escape hides the tooltip.
let instances = 0;

export function createViewSelector(label, onSelect) {
  const element = document.createElement("div");
  element.className = "nami-selector-bar";
  const group = document.createElement("div");
  group.className = "nami-selector-bar__options";
  group.setAttribute("role", "radiogroup");
  group.ariaLabel = label;
  element.append(group);
  const prefix = `nami-selector-${instances += 1}`;
  const items = new Map();
  let options = [];
  let renderedIds = null;
  let focused = null;
  let hovered = null;
  let dismissed = false;

  const optionOf = (id) => options.find((option) => option.id === id);

  // One reason shows at a time, unless Escape dismissed it: the unavailable
  // option with the pointer, else the unavailable option with focus. While it
  // shows, Escape anywhere in the page hides it.
  let escapeListening = false;
  function dismiss(event) {
    if (event.key !== "Escape" || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    dismissed = true;
    syncTips();
  }
  function syncTips() {
    const shown = dismissed ? null
      : [hovered, focused].find((id) => id !== null && optionOf(id)?.available === false) ?? null;
    for (const [id, { button, tip }] of items) {
      const visible = id === shown;
      if (visible) tip.style.insetInlineStart = `${button.offsetLeft}px`;
      tip.hidden = !visible;
    }
    if ((shown !== null) !== escapeListening) {
      escapeListening = shown !== null;
      if (escapeListening) document.addEventListener("keydown", dismiss);
      else document.removeEventListener("keydown", dismiss);
    }
  }

  function point(kind, id) {
    if (kind === "focus") focused = id;
    else hovered = id;
    if (id !== null) dismissed = false;
    syncTips();
  }

  function activate(id) {
    if (optionOf(id)?.available === true) onSelect(id);
  }

  function item(id) {
    let value = items.get(id);
    if (value === undefined) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "nami-selector-bar__item";
      button.setAttribute("role", "radio");
      button.dataset.action = `pane-${id}`;
      const tip = document.createElement("span");
      tip.className = "nami-selector-bar__tip";
      tip.id = `${prefix}-${id}-reason`;
      tip.setAttribute("role", "tooltip");
      tip.hidden = true;
      button.setAttribute("aria-describedby", tip.id);
      button.addEventListener("click", () => activate(id));
      button.addEventListener("focus", () => point("focus", id));
      button.addEventListener("blur", () => point("focus", null));
      button.addEventListener("mouseenter", () => point("hover", id));
      button.addEventListener("mouseleave", () => point("hover", null));
      value = { button, tip };
      items.set(id, value);
    }
    return value;
  }

  // Focus moves first, so it stays on the selector whatever the activation shows.
  group.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1
      : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
    const from = options.findIndex((option) => items.get(option.id).button === event.target);
    if (step === 0 || from < 0) return;
    event.preventDefault();
    const next = options[(from + step + options.length) % options.length];
    items.get(next.id).button.focus();
    activate(next.id);
  });

  function render(model) {
    options = model;
    const ids = model.map((option) => option.id).join(" ");
    if (ids !== renderedIds) {
      group.replaceChildren(...model.map((option) => item(option.id).button));
      element.replaceChildren(group, ...model.map((option) => item(option.id).tip));
      renderedIds = ids;
    }
    const stop = model.find((option) => option.current) ?? model.find((option) => option.available) ?? model[0];
    for (const option of model) {
      const { button, tip } = items.get(option.id);
      updateText(button, option.label);
      updateText(tip, option.available ? "" : option.reason ?? "");
      button.ariaChecked = String(option.current);
      button.ariaDisabled = option.available ? null : "true";
      button.tabIndex = option === stop ? 0 : -1;
    }
    syncTips();
  }

  return Object.freeze({ element, render });
}
