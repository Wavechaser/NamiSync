import { renderText } from "./render.js";

// Each theme's label, as index.html's options show it; the trigger shows the
// selected one without reading it back from the option.
const THEME_LABELS = Object.freeze({ system: "System", light: "Light", dark: "Dark" });
const THEMES = Object.freeze(Object.keys(THEME_LABELS));
const VIEWPORT_INSET = 8;

function isTheme(value) {
  return typeof value === "string" && THEMES.includes(value);
}

export function installThemeCombobox(root) {
  if (!(root instanceof HTMLElement)) {
    throw new TypeError("Theme combobox root must be an HTML element");
  }
  const popupId = root.querySelector(".nami-combobox__trigger")?.getAttribute("aria-controls");
  return installCombobox(root, popupId === null ? null : document.getElementById(popupId), THEME_LABELS, "Theme combobox");
}

// The single-choice combobox (Settings' Theme, History's Activity and dates):
// a trigger in root whose value span shows the chosen label, and a listbox
// popup of options whose data-value is a key of labels, the first the default.
// Arrow keys move the active option, Enter or Space chooses it, Escape and Tab
// close; a choice dispatches "change" on root. name words its structural errors.
export function installCombobox(root, popup, labels, name = "Combobox") {
  const values = Object.keys(labels);
  const isValue = (value) => typeof value === "string" && values.includes(value);
  const trigger = root.querySelector(".nami-combobox__trigger");
  const valueElement = trigger?.querySelector("span");
  const options = popup === null
    ? []
    : [...popup.querySelectorAll('.nami-combobox__option[data-value]')];
  if (
    !(trigger instanceof HTMLButtonElement)
    || !(popup instanceof HTMLElement)
    || !(valueElement instanceof HTMLElement)
    || options.length !== values.length
    || !options.every((option) => (
      option instanceof HTMLElement && isValue(option.dataset.value)
    ))
    || new Set(options.map((option) => option.dataset.value)).size !== values.length
  ) {
    throw new TypeError(`${name} structure is unavailable`);
  }

  let value = isValue(root.dataset.value) ? root.dataset.value : values[0];
  let disabled = trigger.disabled;
  let activeValue = value;

  const optionFor = (key) => options.find(
    (option) => option.dataset.value === key,
  );
  const setActiveDescendant = (option) => {
    trigger.setAttribute("aria-activedescendant", option.id);
  };
  // A list taller than the window scrolls: keep the active option in view.
  const reveal = (option) => {
    const top = option.offsetTop;
    const bottom = top + option.offsetHeight;
    if (top < popup.scrollTop) {
      popup.scrollTop = top;
    } else if (bottom > popup.scrollTop + popup.clientHeight) {
      popup.scrollTop = bottom - popup.clientHeight;
    }
  };

  const renderValue = (key) => {
    const selected = optionFor(key);
    if (selected === undefined) {
      throw new TypeError(`${name} value is invalid`);
    }
    value = key;
    root.dataset.value = key;
    renderText(valueElement, labels[key]);
    for (const option of options) {
      const current = option === selected;
      option.ariaSelected = String(current);
    }
    setActiveDescendant(selected);
  };

  const renderActive = (key, visible = true) => {
    activeValue = key;
    for (const option of options) {
      option.toggleAttribute(
        "data-active",
        visible && option.dataset.value === key,
      );
    }
    const active = optionFor(key);
    if (active !== undefined) {
      setActiveDescendant(active);
      if (visible) {
        reveal(active);
      }
    }
  };

  const positionPopup = () => {
    if (popup.hidden) {
      return;
    }
    const triggerBounds = trigger.getBoundingClientRect();
    popup.style.inlineSize = `${triggerBounds.width}px`;
    const selected = optionFor(value);
    if (selected === undefined) {
      return;
    }
    const popupBounds = popup.getBoundingClientRect();
    const selectedCenter = selected.offsetTop + selected.offsetHeight / 2;
    const desiredTop = triggerBounds.top + triggerBounds.height / 2 - selectedCenter;
    const maximumTop = Math.max(
      VIEWPORT_INSET,
      window.innerHeight - popupBounds.height - VIEWPORT_INSET,
    );
    const maximumLeft = Math.max(
      VIEWPORT_INSET,
      window.innerWidth - popupBounds.width - VIEWPORT_INSET,
    );
    popup.style.insetBlockStart = `${Math.min(maximumTop, Math.max(VIEWPORT_INSET, desiredTop))}px`;
    popup.style.insetInlineStart = `${Math.min(maximumLeft, Math.max(VIEWPORT_INSET, triggerBounds.left))}px`;
  };

  const closePopup = () => {
    popup.hidden = true;
    popup.style.removeProperty("visibility");
    trigger.ariaExpanded = "false";
    renderActive(value, false);
  };

  const openPopup = () => {
    if (disabled) {
      return;
    }
    renderActive(value, false);
    popup.style.visibility = "hidden";
    popup.hidden = false;
    trigger.ariaExpanded = "true";
    positionPopup();
    reveal(optionFor(value));
    popup.style.removeProperty("visibility");
  };

  const choose = (key) => {
    if (disabled || !isValue(key)) {
      return;
    }
    renderValue(key);
    closePopup();
    root.dispatchEvent(new Event("change", { bubbles: true }));
  };

  trigger.addEventListener("click", () => {
    if (popup.hidden) {
      openPopup();
    } else {
      closePopup();
    }
  });
  trigger.addEventListener("keydown", (event) => {
    if (disabled) {
      return;
    }
    if (event.key === "Tab") {
      closePopup();
      return;
    }
    if (event.key === "Escape") {
      if (!popup.hidden) {
        event.preventDefault();
        closePopup();
      }
      return;
    }
    if (!new Set(["ArrowDown", "ArrowUp", "Enter", " "]).has(event.key)) {
      return;
    }
    event.preventDefault();
    if (popup.hidden) {
      openPopup();
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      choose(activeValue);
      return;
    }
    const index = values.indexOf(activeValue);
    const direction = event.key === "ArrowDown" ? 1 : -1;
    renderActive(values[(index + direction + values.length) % values.length]);
  });
  for (const option of options) {
    option.addEventListener("pointermove", () => {
      renderActive(option.dataset.value);
    });
    option.addEventListener("click", () => {
      choose(option.dataset.value);
      trigger.focus();
    });
  }
  document.addEventListener("pointerdown", (event) => {
    if (
      !popup.hidden
      && !root.contains(event.target)
      && !popup.contains(event.target)
    ) {
      closePopup();
    }
  });
  window.addEventListener("resize", positionPopup);
  window.addEventListener("scroll", positionPopup, true);

  renderValue(value);
  closePopup();
  return Object.freeze({
    addEventListener(eventName, callback) {
      root.addEventListener(eventName, callback);
    },
    removeEventListener(eventName, callback) {
      root.removeEventListener(eventName, callback);
    },
    get disabled() {
      return disabled;
    },
    set disabled(next) {
      disabled = Boolean(next);
      trigger.disabled = disabled;
      root.ariaDisabled = String(disabled);
      if (disabled) {
        closePopup();
      }
    },
    get value() {
      return value;
    },
    set value(next) {
      if (!isValue(next)) {
        throw new TypeError(`${name} value is invalid`);
      }
      if (next !== value) {
        renderValue(next);
      }
    },
  });
}

export function installThemeSelector(select, { createThemeCommands, onOutcomeStatus }) {
  if (
    select === null
    || typeof select !== "object"
    || typeof select.value !== "string"
    || typeof select.disabled !== "boolean"
    || typeof select.addEventListener !== "function"
    || typeof select.removeEventListener !== "function"
  ) {
    throw new TypeError("Theme selector must expose a control interface");
  }

  select.disabled = true;
  const commands = createThemeCommands({
    onOutcomeStatus,
    render(theme, disabled) {
      select.value = theme;
      select.disabled = disabled;
    },
  });
  const onChange = () => commands.choose(isTheme(select.value) ? select.value : null);
  select.addEventListener("change", onChange);

  return Object.freeze({
    open: commands.open,
    refresh: commands.refresh,
    invalidate: commands.invalidate,
    close() {
      select.removeEventListener("change", onChange);
      commands.close();
    },
  });
}
