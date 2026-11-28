import { renderFilesystemText, renderText } from "./render.js";

// The Details pane shared by the Plan and Inventory reviews: the Task details
// and Item details regions, the item fact list and its placeholder state, and
// the text for missing values. Pages supply the facts, the status text and
// any page content after a region's own parts. Showing or hiding the pane
// stays with the page, which owns the Details toggle.
const MISSING_DETAIL_TEXT = "Unavailable";
const MISSING_CELL_TEXT = "—";
const ITEM_DETAILS_PLACEHOLDER = "Highlight an item to see its details.";

// A null or undefined value is missing; any string, even an empty one, is shown.
export const detailText = (value) => value ?? MISSING_DETAIL_TEXT;
export const cellText = (value) => value ?? MISSING_CELL_TEXT;

function element(tag, className = "") {
  const value = document.createElement(tag);
  value.className = className;
  return value;
}

// A labelled, keyboard-scrollable section: a region landmark named by its role
// in the pane, not by the page or the item it shows.
function region(className, label) {
  const value = element("section", `nami-card ${className}`);
  value.tabIndex = 0;
  value.ariaLabel = label;
  return value;
}

function clearDataset(node) {
  for (const key of Object.keys(node.dataset)) delete node.dataset[key];
}

// Options add page classes to the pane, the item region and its status line.
export function createReviewDetails({ paneClass = "", itemClass = "", statusClass = "" } = {}) {
  const pane = element("div", ["nami-plan-review__diagnostics", paneClass].filter(Boolean).join(" "));
  pane.hidden = true;
  const task = region("nami-plan-review__global-diagnostics", "Task details");
  const taskTitle = element("h2");
  renderText(taskTitle, "Task details");
  task.append(taskTitle);
  const item = region(["nami-plan-review__detail", itemClass].filter(Boolean).join(" "), "Item details");
  const header = element("div", "nami-plan-review__detail-header");
  const title = element("h2");
  header.append(title);
  const status = element("p", ["nami-shell__guidance nami-plan-review__detail-status", statusClass].filter(Boolean).join(" "));
  status.setAttribute("role", "status");
  const body = element("dl", "nami-plan-review__detail-body");
  item.append(header, status, body);
  pane.append(task, item);

  // Facts reuse their nodes in order, so an unchanged fact is not rewritten.
  const rendered = new WeakMap();
  function write(node, value, filesystem = false) {
    const previous = rendered.get(node);
    if (previous?.value === value && previous.filesystem === filesystem) return;
    rendered.set(node, { value, filesystem });
    (filesystem ? renderFilesystemText : renderText)(node, value);
  }
  let index = 0;
  function trim() {
    while (body.children.length > index) body.children[body.children.length - 1].remove();
  }
  function node(tag, className = "") {
    let value = body.children[index];
    if (value?.tagName !== tag.toUpperCase()) {
      trim();
      value = element(tag);
      body.append(value);
    }
    index += 1;
    value.className = className;
    value.ariaHidden = className === "nami-detail-divider" ? "true" : null;
    clearDataset(value);
    return value;
  }
  function definition(label, { fullWidth = false, block = false, className = "" } = {}) {
    if (block && index > 0) write(node("dd", "nami-detail-divider"), "");
    const full = fullWidth ? "nami-detail-full" : "";
    write(node("dt", full), label);
    return node("dd", [full, className].filter(Boolean).join(" "));
  }

  // Paints the item's facts in order and removes any left from a previous item.
  function paint(callback) {
    index = 0;
    try { callback(); }
    finally { trim(); }
  }
  // One fact; a missing value reads "Unavailable". A path or digest spans the
  // full width, and block starts a new divided group.
  function fact(label, value, { filesystem = false, fullWidth = filesystem, block = false } = {}) {
    write(definition(label, { fullWidth, block }), detailText(value), filesystem);
  }
  // A fact whose value the page renders itself, with an optional page class.
  function factSlot(label, options = {}) {
    const value = definition(label, options);
    rendered.delete(value);
    return value;
  }
  function setTitle(text) { write(title, text, true); }
  // Status text; an empty status is hidden.
  function setStatus(text) {
    clearDataset(status);
    status.removeAttribute("title");
    write(status, text);
    status.hidden = text === "";
  }
  // The visible status line for content the page renders itself.
  function statusSlot() {
    clearDataset(status);
    rendered.delete(status);
    status.hidden = false;
    return status;
  }
  // No highlighted item: the heading and the placeholder; paint adds no facts.
  function placeholder() {
    write(title, "Item details");
    setStatus(ITEM_DETAILS_PLACEHOLDER);
  }

  return Object.freeze({ element: pane, task, item, paint, fact, factSlot, setTitle, setStatus, statusSlot, placeholder });
}
