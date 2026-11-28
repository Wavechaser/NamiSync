import { renderText } from "./render.js";

// The task function selector atop both review pages. The view model lists every
// function of the task in order as {id, label, available, current, reason}.
// An unavailable option stays a natively disabled radio: it keeps the disabled
// look, leaves the Tab and arrow order, and ignores clicks. Its reason is the
// title, meant as the hover tooltip and accessible description; keyboard focus
// cannot reach it.
export function createViewSelector(onSelect) {
  const element = document.createElement("div");
  element.className = "nami-segmented nami-plan-review__view-switcher";
  element.setAttribute("role", "radiogroup");
  element.ariaLabel = "Task function";
  const buttons = new Map();
  let options = [];
  let renderedIds = null;

  function activate(id) {
    if (options.find((option) => option.id === id)?.available === true) onSelect(id);
  }

  function optionButton(id) {
    let button = buttons.get(id);
    if (button === undefined) {
      button = document.createElement("button");
      button.type = "button";
      button.className = "nami-segmented__item";
      button.setAttribute("role", "radio");
      button.dataset.action = `pane-${id}`;
      button.addEventListener("click", () => activate(id));
      buttons.set(id, button);
    }
    return button;
  }

  // Arrows move to the next available option, wrapping, and activate it as a
  // click would. Focus moves first so it stays on the selector if the
  // activation swaps the page.
  element.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1
      : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
    const from = options.findIndex((option) => buttons.get(option.id) === event.target);
    if (step === 0 || from < 0) return;
    event.preventDefault();
    for (let index = (from + step + options.length) % options.length; index !== from;
      index = (index + step + options.length) % options.length) {
      if (options[index].available) {
        buttons.get(options[index].id).focus();
        activate(options[index].id);
        return;
      }
    }
  });

  function render(model) {
    options = model;
    const ids = model.map((option) => option.id).join(" ");
    if (ids !== renderedIds) {
      element.replaceChildren(...model.map((option) => optionButton(option.id)));
      renderedIds = ids;
    }
    const stop = model.find((option) => option.current && option.available)
      ?? model.find((option) => option.available);
    for (const option of model) {
      const button = buttons.get(option.id);
      if (button.textContent !== option.label) renderText(button, option.label);
      button.ariaChecked = String(option.current);
      button.disabled = !option.available;
      button.title = option.available ? "" : option.reason ?? "";
      button.tabIndex = option === stop ? 0 : -1;
    }
  }

  function focus() {
    const stop = options.find((option) => buttons.get(option.id).tabIndex === 0);
    if (stop !== undefined) buttons.get(stop.id).focus();
  }

  return Object.freeze({ element, render, focus });
}
