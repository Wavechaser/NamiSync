import { renderFileProgress } from "./file_row.js";
import { createAvailabilityGlyph } from "./integrity.js";
import { renderText, updateText } from "./render.js";

const STRING_FIELDS = Object.freeze([
  "selectionLabel",
  "nameText",
  "sizeText",
  "intentText",
  "intentKey",
  "checksumText",
  "modifiedText",
  "notesText",
]);
const INTENT_KEYS = Object.freeze(new Set([
  "copy",
  "mkdir",
  "move",
  "recase",
  "rename",
  "update",
  "move_update",
  "trash",
  "delete",
  "noop",
  "error",
  "unsupported",
  "blocked",
]));
const ROW_LIFECYCLE_KEYS = Object.freeze(new Set([
  "executing",
  "completed",
  "skipped",
  "partial",
  "degraded",
  "incomplete",
  "canceled",
  "refused",
  "capacity",
  "failed",
]));
const INTENT_FIELDS = Object.freeze([
  "intentKey", "intentText", "lifecycleKey", "progressPercent",
  "verification", "verificationProgressPercent",
]);
const renderedRows = new WeakMap();

function validProgressPercent(rowView) {
  const executing = rowView.lifecycleKey === "executing";
  return executing
    ? rowView.progressPercent === undefined ||
      (typeof rowView.progressPercent === "number" &&
       Number.isFinite(rowView.progressPercent) &&
       rowView.progressPercent >= 0 &&
       rowView.progressPercent <= 100)
    : rowView.progressPercent === undefined;
}

function validVerificationProgress(rowView) {
  if (rowView.verification === undefined) {
    return rowView.verificationProgressPercent === undefined;
  }
  return rowView.verification === true && (
    rowView.verificationProgressPercent === undefined ||
    (typeof rowView.verificationProgressPercent === "number" &&
     Number.isFinite(rowView.verificationProgressPercent) &&
     rowView.verificationProgressPercent >= 0 &&
     rowView.verificationProgressPercent <= 100)
  );
}

function validRowView(rowView) {
  return rowView !== null &&
    typeof rowView === "object" &&
    !Array.isArray(rowView) &&
    typeof rowView.checked === "boolean" &&
    typeof rowView.mixed === "boolean" &&
    !(rowView.checked && rowView.mixed) &&
    typeof rowView.selectionDisabled === "boolean" &&
    Number.isSafeInteger(rowView.depth) &&
    rowView.depth >= 0 &&
    typeof rowView.folder === "boolean" &&
    typeof rowView.expanded === "boolean" &&
    typeof rowView.modifiedKnown === "boolean" &&
    STRING_FIELDS.every((name) => typeof rowView[name] === "string") &&
    validProgressPercent(rowView) &&
    validVerificationProgress(rowView) &&
    (
      rowView.lifecycleKey === undefined
        ? rowView.intentKey === "" || INTENT_KEYS.has(rowView.intentKey)
        : typeof rowView.lifecycleKey === "string" &&
          ROW_LIFECYCLE_KEYS.has(rowView.lifecycleKey) &&
          rowView.intentKey === ""
    );
}

function createCell(ownerDocument, className, column) {
  const cell = ownerDocument.createElement("div");
  cell.className = `nami-file-row__cell ${className}`;
  cell.dataset.fileColumn = column;
  return cell;
}

function renderIntent(intent, rowView, previous) {
  const ownerDocument = intent.ownerDocument;
  const keepVerification = previous?.verificationProgressPercent !== undefined
    && rowView.verificationProgressPercent !== undefined
    && previous.progressPercent === undefined && rowView.progressPercent === undefined;
  const keepExecution = previous?.progressPercent !== undefined && rowView.progressPercent !== undefined
    && !previous.verification && !rowView.verification;
  if (!keepVerification && !keepExecution) intent.replaceChildren();
  delete intent.dataset.lifecycle;
  delete intent.dataset.intent;
  if (rowView.lifecycleKey !== undefined) {
    intent.dataset.lifecycle = rowView.lifecycleKey;
  } else if (rowView.intentKey !== "") {
    intent.dataset.intent = rowView.intentKey;
  }
  if (rowView.lifecycleKey === "executing" && rowView.progressPercent !== undefined) {
    renderFileProgress(
      intent,
      rowView.intentText,
      rowView.progressPercent,
      rowView.lifecycleKey,
    );
  } else if (keepVerification) {
    updateText(intent.children[0], rowView.intentText);
  } else {
    const intentLabel = ownerDocument.createElement("span");
    intentLabel.className = "nami-file-state-label";
    renderText(intentLabel, rowView.intentText);
    intent.append(intentLabel);
  }
  if (rowView.verification === true) {
    const verification = keepVerification ? intent.children[1] : ownerDocument.createElement("div");
    verification.className = "nami-plan-row__verification";
    if (rowView.verificationProgressPercent === undefined) {
      verification.dataset.lifecycle = "verifying";
      renderText(verification, "Verifying");
    } else {
      renderFileProgress(
        verification,
        "Verification",
        rowView.verificationProgressPercent,
        "verifying",
      );
    }
    if (!keepVerification) intent.append(verification);
  }
}

// Fills the data table's tree row frame (its disclosure and label) with Plan's
// cells. The cells carry no table roles: the row is a treeitem. A recalled
// item shows the shared availability glyph after its name.
export function decoratePlanRow(element, rowView) {
  if (!(element instanceof HTMLElement) || element.children.length !== 2 || !validRowView(rowView)) {
    throw new TypeError("decoratePlanRow view is invalid");
  }
  const ownerDocument = element.ownerDocument;
  const [disclosure, label] = element.children;
  element.classList.add("nami-file-row", "nami-plan-row");
  element.dataset.folder = String(rowView.folder);
  element.style.setProperty("--nami-file-depth", String(rowView.depth));
  const selection = createCell(ownerDocument, "nami-file-row__selection", "selection");
  const checkbox = ownerDocument.createElement("input");
  checkbox.className = "nami-checkbox";
  checkbox.type = "checkbox";
  checkbox.checked = rowView.checked;
  checkbox.indeterminate = rowView.mixed;
  checkbox.disabled = rowView.selectionDisabled;
  checkbox.ariaLabel = rowView.selectionLabel;
  if (rowView.mixed) checkbox.ariaChecked = "mixed";
  selection.append(checkbox);
  const name = createCell(ownerDocument, "nami-file-row__name", "name");
  disclosure.classList.add("nami-file-row__disclosure");
  const chevron = ownerDocument.createElement("span");
  chevron.className = "nami-file-row__chevron";
  chevron.ariaHidden = "true";
  disclosure.append(chevron);
  label.classList.add("nami-file-row__name-text");
  name.append(disclosure, label);
  if (rowView.recall === true) name.append(createAvailabilityGlyph(ownerDocument));
  const intent = createCell(ownerDocument, "nami-plan-row__intent", "primary");
  renderIntent(intent, rowView);
  const checksum = createCell(ownerDocument, "nami-plan-row__checksum", "secondary");
  updateText(checksum, rowView.checksumText);
  const size = createCell(ownerDocument, "nami-file-row__size", "size");
  renderText(size, rowView.sizeText);
  const modified = createCell(ownerDocument, "nami-plan-row__modified", "secondary");
  renderText(modified, rowView.modifiedText);
  // Only a real time gets a tooltip; the missing-cell marker does not.
  if (rowView.modifiedKnown) modified.title = rowView.modifiedText;
  const notes = createCell(ownerDocument, "nami-file-row__notes", "notes");
  updateText(notes, rowView.notesText);
  element.replaceChildren(selection, name, intent, checksum, size, modified, notes);
  renderedRows.set(element, {intent, checksum, notes, view: {...rowView}});
}

export function updatePlanRowExecution(element, rowView) {
  if (!(element instanceof HTMLElement) || !validRowView(rowView)) {
    throw new TypeError("updatePlanRowExecution view is invalid");
  }
  const rendered = renderedRows.get(element);
  if (INTENT_FIELDS.some(key => rendered.view[key] !== rowView[key])) {
    renderIntent(rendered.intent, rowView, rendered.view);
  }
  updateText(rendered.checksum, rowView.checksumText);
  updateText(rendered.notes, rowView.notesText);
  rendered.view = {...rowView};
}
