import { createIcon } from "./icons.js";
import { renderText } from "./render.js";

// The parts the History and Data pages share: plain elements, the flat table's
// frame and the paging buttons. Their styles are History's (app.css), which the
// Data page reuses.
export function element(tag, className = "", text = null) {
  const value = document.createElement(tag);
  if (className) value.className = className;
  if (text !== null) renderText(value, text);
  return value;
}

export function iconButton(icon, label, file) {
  const value = button("", "nami-button nami-icon-button");
  value.append(createIcon(document, icon, "sm"));
  value.ariaLabel = label;
  value.title = file ? `${label}\n${file}` : label;
  return value;
}

export function button(text, className = "nami-button", icon = null) {
  const value = element("button", className, icon === null ? text : null);
  value.type = "button";
  if (icon !== null) value.append(createIcon(document, icon, "sm"), element("span", "", text));
  return value;
}

// A flat table as Recent pairs' and Presets': the page owns the table and its
// header; the shared data table owns the body's rows.
export function pageTable(label, headings, modifier) {
  const viewport = element("div", "nami-table-scroll nami-history__viewport");
  const table = element("div", `nami-table nami-table-layout nami-history__table ${modifier}`);
  table.setAttribute("role", "table");
  table.ariaLabel = label;
  const head = element("div", "nami-table__header nami-history__head");
  head.setAttribute("role", "rowgroup");
  const headerRow = element("div", "nami-history__header-row");
  headerRow.setAttribute("role", "row");
  for (const text of headings) {
    const heading = element("div", "nami-history__heading", text);
    heading.setAttribute("role", "columnheader");
    headerRow.append(heading);
  }
  head.append(headerRow);
  const body = element("div", "nami-table__body");
  table.append(head, body);
  viewport.append(table);
  return { viewport, body, table, headerRow };
}

export function cell(className = "") {
  return element("div", `nami-history__cell ${className}`.trim());
}

// Paging buttons. While a read runs, the one that started it stays focusable
// but aria-disabled and ignores clicks, and every other one waits disabled;
// otherwise each follows its availability. release() forgets the one that
// started it, for a read something else starts.
export function createPaging() {
  let invoked = null;
  return Object.freeze({
    button(text, icon, action) {
      const value = iconButton(icon, text);
      value.addEventListener("click", () => {
        if (value.ariaDisabled === "true") return;
        invoked = value;
        action();
      });
      return value;
    },
    paint(buttons, reading, available) {
      if (!reading && buttons.includes(invoked)) invoked = null;
      for (const [index, value] of buttons.entries()) {
        const own = reading && value === invoked;
        value.disabled = reading ? !own : !available[index];
        value.ariaDisabled = own ? "true" : null;
      }
    },
    release() { invoked = null; },
  });
}
