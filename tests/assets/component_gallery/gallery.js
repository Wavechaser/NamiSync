"use strict";

const FAILURE_TYPES = Object.freeze(new Set([
  "AbortError",
  "Error",
  "RangeError",
  "ReferenceError",
  "SecurityError",
  "SyntaxError",
  "TypeError",
]));
const FAILURE_SITE_TYPES = Object.freeze(new Set([
  "Error",
  "ReferenceError",
  "SyntaxError",
  "TypeError",
]));
let galleryStage = "module_import";
let galleryMeasurementStep = "not_started";
let galleryFailureReason = "stage_failure";
let gallerySettled = false;
let galleryWatchdog = null;
const PSEUDO_STATE_SETTLE_MS = 350;
const CONTROL_REPORT_CHUNK_ROWS = 10;

// The glyph names of a control's icons the browser actually displays.
function shownGlyphs(control) {
  return [...control.querySelectorAll(".nami-icon")]
    .filter((icon) => getComputedStyle(icon).display !== "none")
    .map((icon) => [...icon.classList].find((name) => name.startsWith("nami-icon--")
      && !["nami-icon--sm", "nami-icon--md", "nami-icon--lg"].includes(name)));
}

function validAccepted(value) {
  return value !== null &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    Object.keys(value).length === 1 &&
    value.accepted === true;
}

function validMinimumWindowStatus(value) {
  if (value === null || typeof value !== "object" || Array.isArray(value)
      || typeof value.complete !== "boolean") return false;
  if (!value.complete) return Object.keys(value).length === 1;
  return Object.keys(value).length === 8
    && [
      "owner_scale", "minimum_width", "minimum_height",
      "outer_width", "outer_height", "client_width", "client_height",
    ].every((name) => Number.isFinite(value[name]) && value[name] > 0);
}

function validNativeFailureSnapshot(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === 8
    && ["none", "pseudo_states", "wheel_content", "wheel_backdrop", "minimum_window",
      "wheel_about-tab", "wheel_about-scroll", "wheel_about-backdrop", "wheel_about-escape", "wheel_about-enter"]
      .includes(value.pending)
    && [
      "owner_scale", "minimum_width", "minimum_height", "outer_width",
      "outer_height", "client_width", "client_height",
    ].every((name) => Number.isFinite(value[name]) && value[name] > 0);
}

function minimumWindowSettled(value, innerWidth, innerHeight) {
  return validMinimumWindowStatus(value) && value.complete
    && Math.abs(value.outer_width - value.minimum_width) <= 1
    && Math.abs(value.outer_height - value.minimum_height) <= 1
    && Math.abs(value.client_width / value.owner_scale - innerWidth) <= 2
    && Math.abs(value.client_height / value.owner_scale - innerHeight) <= 2;
}

function failureSite(error) {
  try {
    const exception = FAILURE_SITE_TYPES.has(error?.name) ? error.name : null;
    const stack = typeof error?.stack === "string" ? error.stack.slice(0, 8192) : "";
    const lines = [];
    for (const match of stack.matchAll(/:(\d{1,6}):\d{1,6}(?=\)?(?:\n|$))/g)) {
      const line = Number(match[1]) - 1;
      if (Number.isSafeInteger(line) && line >= 0 && line <= 1000000) lines.push(line);
      if (lines.length === 8) break;
    }
    return Object.freeze({ exception, lines: Object.freeze(lines) });
  } catch {
    return Object.freeze({ exception: null, lines: Object.freeze([]) });
  }
}

async function waitForTheme(theme) {
  for (let frame = 0; frame < 120; frame += 1) {
    if (document.documentElement.dataset.theme === theme) {
      return;
    }
    await new Promise((resolve) => requestAnimationFrame(resolve));
  }
  throw new Error("the seeded cosmetic theme did not reach the page");
}

async function waitForThemeSelector(root, theme, disabled) {
  for (let frame = 0; frame < 300; frame += 1) {
    const trigger = root.querySelector(".nami-combobox__trigger");
    if (
      trigger instanceof HTMLButtonElement
      && root.dataset.value === theme
      && trigger.disabled === disabled
    ) {
      return;
    }
    await new Promise((resolve) => requestAnimationFrame(resolve));
  }
  throw new Error("the product theme selector did not reconcile");
}

function buildFailureEvidence(stage, type, step, reason, native = null, site = null) {
  const failure = { stage, type, step, reason };
  if (native !== null) failure.native = Object.freeze({ ...native });
  if (site !== null) failure.site = site;
  return Object.freeze(failure);
}

async function reportFailure(error) {
  if (gallerySettled) return;
  gallerySettled = true;
  if (galleryWatchdog !== null) clearTimeout(galleryWatchdog);
  const candidate = error !== null && typeof error === "object" ? error.name : "";
  const type = FAILURE_TYPES.has(candidate) ? candidate : "Error";
  const site = failureSite(error);
  let native = null;
  const nativeFailure = [
    "native_pseudo_pending",
    "native_wheel_pending",
    "native_minimum_pending",
    "native_minimum_dimensions",
  ].includes(galleryFailureReason);
  let dispatchInteractive;
  try {
    ({ dispatchInteractive } = await import("/bridge.js"));
  } catch {
    dispatchInteractive = null;
  }
  if (nativeFailure && typeof dispatchInteractive === "function") {
    try {
      native = await dispatchInteractive(
        "test_report",
        Object.freeze({ phase: "diagnostic_status" }),
        validNativeFailureSnapshot,
      );
    } catch {
      galleryFailureReason = "stage_failure";
    }
  }
  const failure = buildFailureEvidence(
    galleryStage, type, galleryMeasurementStep, galleryFailureReason,
    native, site,
  );
  if (typeof dispatchInteractive === "function") {
    try {
      await dispatchInteractive(
        "test_report",
        Object.freeze({ phase: "failure", failure }),
        validAccepted,
      );
    } catch {
      // Preserve the closed location even if optional diagnostic detail drifted.
      try {
        await dispatchInteractive(
          "test_report",
          Object.freeze({
            phase: "failure",
            failure: buildFailureEvidence(
              galleryStage, type, galleryMeasurementStep, "stage_failure",
              null, site,
            ),
          }),
          validAccepted,
        );
      } catch {
        // The native scenario deadline remains authoritative when transport is gone.
      }
    }
  }
  const target = document.querySelector("#host-status");
  if (target instanceof HTMLElement) {
    target.textContent = `Gallery failed: ${type}`;
  }
}

window.addEventListener("error", (event) => { void reportFailure(event.error); });
window.addEventListener("unhandledrejection", (event) => {
  void reportFailure(event.reason);
});

(async () => {

  const TEST_ONLY_GALLERY_MARKER =
    "NAMISYNC_TEST_ONLY_COMPONENT_GALLERY_5CE45567A17F4D74";
  const TEST_ONLY_PLAN_ROW_MARKER =
    "NAMISYNC_TEST_ONLY_PLAN_ROWS_45C8C53D55D34893";
  const TEST_ONLY_INTEGRITY_ROW_MARKER =
    "NAMISYNC_TEST_ONLY_INTEGRITY_ROWS_7A26DB6506CC49D8";
  const LIFECYCLE_CASES = Object.freeze([
    { key: "new", text: "New", hue: "neutral", form: "text", icon: "info", shape: "circle-info", cue: "Not started" },
    { key: "planned", text: "Planned", hue: "neutral", form: "text", icon: "info", shape: "circle-info", cue: "Plan is ready" },
    { key: "queued", text: "Queued", hue: "neutral", form: "text", icon: "info", shape: "clock", cue: "Waiting to start" },
    { key: "executing", text: "Executing", hue: "accent", form: "text", icon: "info", shape: "arrow-right", cue: "Sync is running" },
    { key: "verifying", text: "Verifying", hue: "accent", form: "text", icon: "info", shape: "circle-info", cue: "Verification is running" },
    { key: "completed", text: "Completed", hue: "green", form: "text", icon: "checkmark-circle", shape: "circle-check", cue: "Finished successfully" },
    { key: "partial", text: "Partial", hue: "yellow", form: "text", icon: "warning", shape: "triangle", cue: "Some work needs review" },
    { key: "degraded", text: "Degraded", hue: "yellow", form: "text", icon: "warning", shape: "triangle", cue: "Completed with degraded items" },
    { key: "incomplete", text: "Incomplete", hue: "yellow", form: "text", icon: "warning", shape: "triangle", cue: "Not all work finished" },
    { key: "pausing", text: "Pausing", hue: "accent", form: "text", icon: "info", shape: "pause", cue: "Pause is in progress" },
    { key: "canceling", text: "Canceling", hue: "accent", form: "text", icon: "info", shape: "circle-x", cue: "Cancellation is in progress" },
    { key: "paused", text: "Paused", hue: "yellow", form: "text", icon: "warning", shape: "pause", cue: "Resume is available" },
    { key: "interrupted", text: "Interrupted", hue: "yellow", form: "text", icon: "warning", shape: "triangle", cue: "Recoverable interruption" },
    { key: "canceled", text: "Canceled", hue: "neutral", form: "fill", icon: "dismiss-circle", shape: "circle-x", cue: "Stopped without an attention condition" },
    { key: "canceled_after_publish", text: "Canceled after publish", hue: "yellow", form: "fill", icon: "warning", shape: "triangle", cue: "Published filesystem results need review" },
    { key: "canceled_after_mutation", text: "Canceled after mutation", hue: "yellow", form: "fill", icon: "warning", shape: "triangle", cue: "Filesystem mutations need review" },
    { key: "refused", text: "Refused", hue: "yellow", form: "fill", icon: "warning", shape: "barrier", cue: "A precondition needs attention" },
    { key: "capacity", text: "Needs target space", hue: "yellow", form: "fill", icon: "warning", shape: "triangle", cue: "Execution stopped for target capacity" },
    { key: "failed", text: "Failed", hue: "red", form: "fill", icon: "dismiss-circle", shape: "circle-x", cue: "The run failed" },
    { key: "errored", text: "Errored", hue: "red", form: "fill", icon: "dismiss-circle", shape: "circle-x", cue: "The run encountered an error" },
  ]);
  const INTENT_CASES = Object.freeze([
    { key: "copy", text: "Copy", hue: "blue", form: "text", icon: "info", shape: "arrow-right", cue: "New file" },
    { key: "mkdir", text: "Create folder", hue: "blue", form: "text", icon: "checkmark-circle", shape: "folder-plus", cue: "New folder" },
    { key: "move", text: "Move", hue: "purple", form: "text", icon: "info", shape: "paired-arrows", cue: "Relocate" },
    { key: "recase", text: "Recase", hue: "purple", form: "text", icon: "info", shape: "letter-case", cue: "Change name casing" },
    { key: "update", text: "Update", hue: "yellow", form: "text", icon: "info", shape: "refresh", cue: "Replace content" },
    { key: "move_update", text: "Move + update", hue: "yellow", form: "text", icon: "info", shape: "paired-refresh", cue: "Relocate and replace" },
    { key: "trash", text: "Move to trash", hue: "red", form: "text", icon: "warning", shape: "trash", cue: "Recoverable removal" },
    { key: "delete", text: "Delete", hue: "red", form: "fill", icon: "dismiss-circle", shape: "trash-x", cue: "Permanent removal" },
    { key: "noop", text: "No change", hue: "neutral", form: "text", icon: "info", shape: "dash", cue: "No operation" },
    { key: "error", text: "Error", hue: "yellow", form: "fill", icon: "warning", shape: "triangle", cue: "Planning error" },
    { key: "unsupported", text: "Unsupported", hue: "yellow", form: "fill", icon: "warning", shape: "barrier", cue: "Unsupported entry type" },
    { key: "blocked", text: "Blocked", hue: "yellow", form: "fill", icon: "warning", shape: "barrier", cue: "Plan entry is blocked" },
  ]);
  const PLAN_ROW_CASES = Object.freeze([
    { key: "plain", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select readme.txt", depth: 0, folder: false, expanded: false, nameText: "readme.txt", sizeText: "1.2 KB", intentText: "—", intentKey: "", checksumText: "5a2f8c10", notesText: "Plain projected file row." }) },
    { key: "mkdir", rowView: Object.freeze({ checked: false, mixed: true, selectionDisabled: false, selectionLabel: "Select photos folder", depth: 0, folder: true, expanded: true, nameText: "photos", sizeText: "14.8 MB", intentText: "Create folder", intentKey: "mkdir", checksumText: "—", notesText: "Partially selected folder." }) },
    { key: "copy", parentKey: "mkdir", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select photos DSC_1000.jpeg", depth: 1, folder: false, expanded: false, nameText: "DSC_1000.jpeg", sizeText: "8.1 MB", intentText: "Copy", intentKey: "copy", checksumText: "12ab34cd", notesText: "New child file." }) },
    { key: "update", parentKey: "mkdir", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: false, selectionLabel: "Select photos DSC_1001.jpeg", depth: 1, folder: false, expanded: false, nameText: "DSC_1001.jpeg", sizeText: "6.7 MB", intentText: "Update", intentKey: "update", checksumText: "90ef12ab", notesText: "Changed child file." }) },
    { key: "copying", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select active-copy.bin", depth: 0, folder: false, expanded: false, nameText: "active-copy.bin", sizeText: "24 MB", intentText: "Copying", intentKey: "", lifecycleKey: "executing", progressPercent: 42, checksumText: "—", notesText: "Projected execution is in progress." }) },
    { key: "completed", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select completed-copy.bin", depth: 0, folder: false, expanded: false, nameText: "completed-copy.bin", sizeText: "12 MB", intentText: "Completed", intentKey: "", lifecycleKey: "completed", checksumText: "5a2f8c10", notesText: "Projected execution completed." }) },
    { key: "completed_noop", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for completed-noop.bin", depth: 0, folder: false, expanded: false, nameText: "completed-noop.bin", sizeText: "16 MB", intentText: "Completed", intentKey: "", lifecycleKey: "completed", checksumText: "—", notesText: "Operation: Skipped (Noop) · Stored evidence: Not applicable" }) },
    { key: "skipped", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for deselected-noop.bin", depth: 0, folder: false, expanded: false, nameText: "deselected-noop.bin", sizeText: "16 MB", intentText: "Skipped", intentKey: "", lifecycleKey: "skipped", checksumText: "—", notesText: "Operation: Skipped (User deselected) · Stored evidence: Not applicable" }) },
    { key: "capacity", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for capacity.bin", depth: 0, folder: false, expanded: false, nameText: "capacity.bin", sizeText: "0 B", intentText: "Failed", intentKey: "", lifecycleKey: "capacity", checksumText: "—", notesText: "Operation: Failed (Disk capacity) · Automatic verification: Verified · Stored evidence: Unrecorded" }) },
    { key: "move", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select report.pdf", depth: 0, folder: false, expanded: false, nameText: "report.pdf", sizeText: "842 KB", intentText: "Move", intentKey: "move", checksumText: "3456cdef", notesText: "Relocate without replacing bytes." }) },
    { key: "move_update", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select notes.md", depth: 0, folder: false, expanded: false, nameText: "notes.md", sizeText: "4.6 KB", intentText: "Move + update", intentKey: "move_update", checksumText: "7890abcd", notesText: "Relocate and replace content." }) },
    { key: "recase", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select Logo.PNG", depth: 0, folder: false, expanded: false, nameText: "Logo.PNG", sizeText: "32 KB", intentText: "Recase", intentKey: "recase", checksumText: "bcde1234", notesText: "Change only the path casing." }) },
    { key: "trash", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: false, selectionLabel: "Select export.zip", depth: 0, folder: false, expanded: false, nameText: "export.zip", sizeText: "2.4 MB", intentText: "Move to trash", intentKey: "trash", checksumText: "def05678", notesText: "Recoverable removal specimen." }) },
    { key: "delete", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: false, selectionLabel: "Select obsolete.tmp", depth: 0, folder: false, expanded: false, nameText: "obsolete.tmp", sizeText: "128 B", intentText: "Delete", intentKey: "delete", checksumText: "1357ace0", notesText: "Permanent removal specimen." }) },
    { key: "noop", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: false, selectionLabel: "Select unchanged.bin", depth: 0, folder: false, expanded: false, nameText: "unchanged.bin", sizeText: "16 MB", intentText: "No change", intentKey: "noop", checksumText: "2468bdf1", notesText: "No operation is intended." }) },
    { key: "error", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for locked.dat", depth: 0, folder: false, expanded: false, nameText: "locked.dat", sizeText: "—", intentText: "Error", intentKey: "error", checksumText: "—", notesText: "The projected row reports a read error." }) },
    { key: "unsupported", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for device-link", depth: 0, folder: false, expanded: false, nameText: "device-link", sizeText: "—", intentText: "Unsupported", intentKey: "unsupported", checksumText: "—", notesText: "Unsupported entry type." }) },
    { key: "blocked", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for pending.dat", depth: 0, folder: false, expanded: false, nameText: "pending.dat", sizeText: "—", intentText: "Blocked", intentKey: "blocked", checksumText: "—", notesText: "A planning precondition blocked this entry." }) },
  ]);
  const INTEGRITY_ROW_CASES = Object.freeze([
    { key: "folder", rowView: Object.freeze({ checked: false, mixed: true, selectionDisabled: false, selectionLabel: "Select documents folder", depth: 0, folder: true, expanded: true, nameText: "documents", sizeText: "2.5 MB", presenceText: "Unverified", presenceStatus: "unverified", checksumText: "—", notesText: "Partially selected folder rollup." }) },
    { key: "verified", parentKey: "folder", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select documents report.pdf", depth: 1, folder: false, expanded: false, nameText: "report.pdf", sizeText: "2.1 MB", presenceText: "Verified", presenceStatus: "verified", checksumText: "5a2f8c10", notesText: "Evidence matches the recorded file." }) },
    { key: "baselined", parentKey: "folder", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: false, selectionLabel: "Select documents draft.docx", depth: 1, folder: false, expanded: false, nameText: "draft.docx", sizeText: "412 KB", presenceText: "Baselined", presenceStatus: "baselined", checksumText: "90ef12ab", notesText: "Evidence was recorded for the first time." }) },
    { key: "verifying", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select verifying.iso", depth: 0, folder: false, expanded: false, nameText: "verifying.iso", sizeText: "1.4 GB", presenceText: "Verifying", presenceStatus: "", lifecycleKey: "verifying", progressPercent: 67, checksumText: "—", notesText: "Projected integrity verification is in progress." }) },
    { key: "completed", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select completed.iso", depth: 0, folder: false, expanded: false, nameText: "completed.iso", sizeText: "824 MB", presenceText: "Completed", presenceStatus: "", lifecycleKey: "completed", checksumText: "2468bdf1", notesText: "Projected integrity verification completed." }) },
    { key: "unverified", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: false, selectionLabel: "Select todo.txt", depth: 0, folder: false, expanded: false, nameText: "todo.txt", sizeText: "2.8 KB", presenceText: "Unverified", presenceStatus: "unverified", checksumText: "—", notesText: "No verification evidence exists yet." }) },
    { key: "modified", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select catalog.db", depth: 0, folder: false, expanded: false, nameText: "catalog.db", sizeText: "4.2 MB", presenceText: "Modified", presenceStatus: "modified", checksumText: "2468bdf1", notesText: "Recorded metadata is stale." }) },
    { key: "reappeared", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select restored.log", depth: 0, folder: false, expanded: false, nameText: "restored.log", sizeText: "18 KB", presenceText: "Reappeared", presenceStatus: "reappeared", checksumText: "1357ace0", notesText: "Already projected as reappeared; underlying evidence is not inferred here." }) },
    { key: "unsupported", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for device-link", depth: 0, folder: false, expanded: false, nameText: "device-link", sizeText: "—", presenceText: "Unsupported", presenceStatus: "unsupported", checksumText: "—", notesText: "Entry type cannot be verified." }) },
    { key: "canceled", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: false, selectionLabel: "Select canceled.iso", depth: 0, folder: false, expanded: false, nameText: "canceled.iso", sizeText: "1.4 GB", presenceText: "Canceled", presenceStatus: "canceled", checksumText: "—", notesText: "Verification stopped before evidence was produced." }) },
    { key: "missing", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select missing.csv", depth: 0, folder: false, expanded: false, nameText: "missing.csv", sizeText: "—", presenceText: "Missing", presenceStatus: "missing", checksumText: "—", notesText: "The recorded file was not found." }) },
    { key: "mismatched", rowView: Object.freeze({ checked: true, mixed: false, selectionDisabled: false, selectionLabel: "Select archive.zip", depth: 0, folder: false, expanded: false, nameText: "archive.zip", sizeText: "18.4 MB", presenceText: "Mismatched", presenceStatus: "mismatched", checksumText: "90ef12ab", notesText: "The verified hash differs." }) },
    { key: "error", rowView: Object.freeze({ checked: false, mixed: false, selectionDisabled: true, selectionLabel: "Selection unavailable for locked.dat", depth: 0, folder: false, expanded: false, nameText: "locked.dat", sizeText: "—", presenceText: "Error", presenceStatus: "error", checksumText: "—", notesText: "Read failed." }) },
  ]);
  const LIFECYCLE_PROGRESS_CASES = Object.freeze([
    { key: "running", lifecycle: "executing", hue: "accent", frozen: false },
    { key: "resumed", lifecycle: "executing", hue: "accent", frozen: false },
    { key: "paused", lifecycle: "paused", hue: "yellow", frozen: true },
    { key: "canceled", lifecycle: "canceled", hue: "neutral", frozen: true },
  ]);
  const CONTROL_CASES = Object.freeze([
    { key: "button", className: "nami-button", tag: "button" },
    { key: "button_primary", className: "nami-button nami-button--primary", tag: "button" },
    { key: "button_clear", className: "nami-button nami-button--clear", tag: "button" },
    { key: "dropdown", className: "nami-combobox__trigger", tag: "button" },
    { key: "tri_state_checkbox", className: "nami-checkbox", tag: "input" },
    { key: "progress_determinate", className: "nami-progress", tag: "progress" },
    { key: "progress_indeterminate", className: "nami-progress", tag: "progress" },
    { key: "text_input", className: "nami-input", tag: "input" },
    { key: "toggle", className: "nami-toggle__control", tag: "input", checked: true },
    { key: "toggle_off", className: "nami-toggle__control", tag: "input", checked: false },
    { key: "chip", className: "nami-chip", tag: "button" },
    { key: "filter_copy", className: "nami-chip", tag: "button",
      operation: "copy", pressed: false },
    { key: "filter_copy_active", className: "nami-chip", tag: "button",
      operation: "copy", pressed: true },
    { key: "filter_delete", className: "nami-chip", tag: "button",
      operation: "delete", pressed: false },
    { key: "filter_delete_active", className: "nami-chip", tag: "button",
      operation: "delete", pressed: true },
    { key: "list_row", className: "nami-list-row", tag: "div" },
    { key: "tree_row", className: "nami-tree-row", tag: "div" },
    { key: "card", className: "nami-card", tag: "section" },
    { key: "task_card", className: "nami-task-card", tag: "button" },
    { key: "task_card_selected", className: "nami-task-card", tag: "button" },
    { key: "task_card_current", className: "nami-task-card", tag: "button" },
    { key: "dialog", className: "nami-dialog", tag: "dialog" },
    { key: "context_menu", className: "nami-menu__item", tag: "button" },
    { key: "segmented_control", className: "nami-segmented__item", tag: "button" },
  ]);
  const CONTROL_STATES = Object.freeze([
    { key: "rest" },
    { key: "hover" },
    { key: "pressed" },
    { key: "disabled" },
    { key: "focused" },
  ]);

  const [{
    dispatchInteractive,
    readCosmeticSection,
    replaceCosmeticSection,
  }, { renderText }, iconModule, { decoratePlanRow }, { createIntegrityCell }, { createTableHeader, createTree }, { createTaskRail }, { createExecutionConfirmation }, { createCloseFinishedConfirmation }, { createPlanReviewPanel: createRawPlanReviewPanel }, { createInventoryReviewPanel }, { createWorkPanel }, { createAboutNotices }, legalContent, { cause, wording }] = await Promise.all([
    import("/bridge.js"),
    import("/render.js"),
    import("/icons.js"),
    import("/plan.js"),
    import("/integrity.js"),
    import("/data_table.js"),
    import("/rail.js"),
    import("/execution_confirmation.js"),
    import("/close_finished.js"),
    import("/plan_review.js"),
    import("/inventory_review.js"),
    import("/panels.js"),
    import("/about.js"),
    import("/legal_content.js"),
    import("/causes.js"),
  ]);
  const { createIcon, ICON_NAMES } = iconModule;
  // app.js derives a view beside each task for every render; every gallery task
  // is a ready review that can plan again and shows no Setup.
  const galleryView = Object.freeze({ canPlanAgain: true, setup: null });
  const createPlanReviewPanel = (...args) => {
    const panel = createRawPlanReviewPanel(...args);
    return { ...panel, render: (task, view = galleryView) => panel.render(task, view) };
  };
  if (
    typeof createIcon !== "function"
    || !Array.isArray(ICON_NAMES)
    || typeof decoratePlanRow !== "function"
    || typeof createIntegrityCell !== "function"
    || typeof createTableHeader !== "function"
    || typeof createTree !== "function"
    || typeof createPlanReviewPanel !== "function"
  ) {
    throw new TypeError("installed icon registry has an invalid public shape");
  }
  const STRING_FIELDS = Object.freeze([
    "presenceText",
    "presenceStatus",
    "checksumText",
  ]);
  const INTEGRITY_KEYS = Object.freeze(new Set([
    "verified",
    "baselined",
    "unverified",
    "modified",
    "reappeared",
    "unsupported",
    "canceled",
    "missing",
    "mismatched",
    "error",
  ]));
  const ROW_LIFECYCLE_KEYS = Object.freeze(new Set([
    "verifying",
    "completed",
  ]));

  function validProgressPercent(rowView) {
    const verifying = rowView.lifecycleKey === "verifying";
    return verifying
      ? typeof rowView.progressPercent === "number" &&
        Number.isFinite(rowView.progressPercent) &&
        rowView.progressPercent >= 0 &&
        rowView.progressPercent <= 100
      : rowView.progressPercent === undefined;
  }

  function validRowView(rowView) {
    return rowView !== null &&
      typeof rowView === "object" &&
      !Array.isArray(rowView) &&
      STRING_FIELDS.every((name) => typeof rowView[name] === "string") &&
      validProgressPercent(rowView) &&
      (
        rowView.lifecycleKey === undefined
          ? INTEGRITY_KEYS.has(rowView.presenceStatus)
          : typeof rowView.lifecycleKey === "string" &&
            ROW_LIFECYCLE_KEYS.has(rowView.lifecycleKey) &&
            rowView.presenceStatus === ""
      );
  }

  // Inventory's row decorator lives inside its panel, so this specimen fills
  // the data table's tree row frame with Inventory's cells around the shared
  // integrity cell, as Plan's decoratePlanRow does for Plan's cells.
  function decorateIntegrityRow(element, rowView) {
    if (!(element instanceof HTMLElement) || element.children.length !== 2 || !validRowView(rowView)) {
      throw new TypeError("decorateIntegrityRow view is invalid");
    }
    const ownerDocument = element.ownerDocument;
    const cell = (className, text) => {
      const value = ownerDocument.createElement("div");
      value.className = `nami-file-row__cell ${className}`;
      if (text !== undefined) renderText(value, text);
      return value;
    };
    const [disclosure, label] = element.children;
    element.classList.add("nami-file-row", "nami-inventory-row", "nami-integrity-row");
    element.dataset.folder = String(rowView.folder);
    element.style.setProperty("--nami-file-depth", String(rowView.depth));
    const selection = cell("nami-file-row__selection");
    const checkbox = ownerDocument.createElement("input");
    checkbox.className = "nami-checkbox";
    checkbox.type = "checkbox";
    checkbox.checked = rowView.checked;
    checkbox.indeterminate = rowView.mixed;
    checkbox.disabled = rowView.selectionDisabled;
    checkbox.ariaLabel = rowView.selectionLabel;
    if (rowView.mixed) checkbox.ariaChecked = "mixed";
    selection.append(checkbox);
    const name = cell("nami-file-row__name nami-inventory-row__name");
    disclosure.classList.add("nami-file-row__disclosure");
    const chevron = ownerDocument.createElement("span");
    chevron.className = "nami-file-row__chevron";
    chevron.ariaHidden = "true";
    disclosure.append(chevron);
    label.classList.add("nami-file-row__name-text");
    name.append(disclosure, label);
    // Inventory takes the integrity cell's content, not its table role.
    const presence = createIntegrityCell(
      ownerDocument,
      "nami-inventory-row__state nami-integrity-row__presence",
      "primary",
      rowView.presenceStatus,
      rowView.lifecycleKey,
      rowView.presenceText,
      rowView.progressPercent,
    );
    presence.removeAttribute("role");
    element.replaceChildren(
      selection,
      name,
      presence,
      cell("nami-inventory-row__checksum nami-integrity-row__checksum", rowView.checksumText),
      cell("nami-file-row__size nami-inventory-row__size", rowView.sizeText),
      cell("nami-plan-row__modified nami-inventory-row__modified", rowView.modifiedText),
      cell("nami-file-row__notes", rowView.notesText),
    );
  }

  galleryWatchdog = setTimeout(async () => {
    if (gallerySettled) return;
    gallerySettled = true;
    try {
      await dispatchInteractive(
        "test_report",
        Object.freeze({
          phase: "failure",
          failure: buildFailureEvidence(
            galleryStage, "Error", galleryMeasurementStep, "watchdog_timeout",
          ),
        }),
        validAccepted,
      );
    } catch {
      // The outer 75-second scenario deadline remains authoritative.
    }
  }, 60000);
  galleryStage = "page_setup";

  const forced = matchMedia("(forced-colors: active)").matches;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const dark = matchMedia("(prefers-color-scheme: dark)").matches;
  const mode = forced ? "forced" : reduced ? "reduced" : dark ? "dark" : "light";
  const expectedTheme = dark ? "dark" : "light";
  const alternateTheme = expectedTheme === "dark" ? "light" : "dark";
  const initialCosmetic = await readCosmeticSection();
  if (initialCosmetic.value.theme !== expectedTheme) {
    throw new Error("the gallery cosmetic seed is unavailable");
  }
  await waitForTheme(expectedTheme);
  document.querySelector(".nami-task-rail__settings").click();
  const themeSelector = document.querySelector("#theme-mode");
  const themeTrigger = themeSelector?.querySelector(".nami-combobox__trigger");
  const alternateOption = document.querySelector(
    `.nami-combobox__option[data-value="${alternateTheme}"]`,
  );
  const expectedOption = document.querySelector(
    `.nami-combobox__option[data-value="${expectedTheme}"]`,
  );
  if (
    !(themeSelector instanceof HTMLElement)
    || !(themeTrigger instanceof HTMLButtonElement)
    || !(alternateOption instanceof HTMLElement)
    || !(expectedOption instanceof HTMLElement)
  ) {
    throw new Error("the product theme selector is unavailable");
  }
  await waitForThemeSelector(themeSelector, expectedTheme, false);
  themeTrigger.click();
  alternateOption.click();
  const changeImmediateValue = themeSelector.dataset.value;
  const changeImmediateDisabled = themeTrigger.disabled;
  if (
    changeImmediateValue !== expectedTheme
    || changeImmediateDisabled !== true
  ) {
    throw new Error("the selector rendered an unaccepted theme choice");
  }
  await waitForThemeSelector(themeSelector, alternateTheme, false);
  await waitForTheme(alternateTheme);
  const afterChange = await readCosmeticSection();
  if (
    afterChange.revision !== initialCosmetic.revision + 1
    || afterChange.value.theme !== alternateTheme
  ) {
    throw new Error("the selector change did not become authoritative");
  }

  themeTrigger.click();
  expectedOption.click();
  const restoreImmediateValue = themeSelector.dataset.value;
  const restoreImmediateDisabled = themeTrigger.disabled;
  if (
    restoreImmediateValue !== alternateTheme
    || restoreImmediateDisabled !== true
  ) {
    throw new Error("the selector rendered an unaccepted restore choice");
  }
  await waitForThemeSelector(themeSelector, expectedTheme, false);
  await waitForTheme(expectedTheme);
  const restoredCosmetic = await readCosmeticSection();
  if (
    restoredCosmetic.revision !== afterChange.revision + 1
    || restoredCosmetic.value.theme !== expectedTheme
  ) {
    throw new Error("the selector did not restore authoritative state");
  }
  const cosmeticReplacement = await replaceCosmeticSection(
    restoredCosmetic.revision,
    expectedTheme,
  );
  if (
    cosmeticReplacement.disposition !== "noop"
    || cosmeticReplacement.revision !== restoredCosmetic.revision
  ) {
    throw new Error("the gallery cosmetic replacement did not reconcile");
  }
  const finalCosmetic = await readCosmeticSection();
  await waitForTheme(expectedTheme);
  const cosmeticEvidence = Object.freeze({
    initial: initialCosmetic,
    after_change: afterChange,
    replacement: cosmeticReplacement,
    final: finalCosmetic,
    page_theme: document.documentElement.dataset.theme,
    selector: Object.freeze({
      initial_value: initialCosmetic.value.theme,
      initial_disabled: false,
      change_immediate_value: changeImmediateValue,
      change_immediate_disabled: changeImmediateDisabled,
      change_settled_value: afterChange.value.theme,
      change_settled_disabled: false,
      restore_immediate_value: restoreImmediateValue,
      restore_immediate_disabled: restoreImmediateDisabled,
      final_value: themeSelector.dataset.value,
      final_disabled: themeTrigger.disabled,
    }),
  });
  document.documentElement.dataset.testGalleryMarker = TEST_ONLY_GALLERY_MARKER;

  const app = document.querySelector("#app");
  const themeField = themeSelector.parentElement;
  if (!(app instanceof HTMLElement) || !(themeField instanceof HTMLElement)) {
    throw new TypeError("installed page app root is unavailable");
  }
  app.replaceChildren();
  // The specimen gallery is a document, not a viewport-bounded task page.
  app.style.blockSize = "auto";
  app.style.gridTemplateRows = "none";
  app.style.overflow = "visible";
  app.style.paddingInlineEnd = "var(--space-6)";
  document.documentElement.style.scrollbarGutter = "stable";
  // Only the title and status occupy the native caption strip. Keep the
  // wrapping controls in the same grid area, above both the rail and work.
  const galleryTop = document.createElement("div");
  galleryTop.style.gridArea = "header";
  const galleryHeader = document.createElement("header");
  galleryHeader.className = "nami-shell__header";
  const heading = document.createElement("h1");
  renderText(heading, "NamiSync component gallery");
  const status = document.createElement("p");
  status.id = "host-status";
  status.setAttribute("role", "status");
  renderText(status, `Gallery ${mode} measuring`);
  galleryHeader.append(heading, status);
  const galleryActions = document.createElement("div");
  Object.assign(galleryActions.style, {
    display: "flex",
    flexWrap: "wrap",
    alignItems: "center",
    gap: "var(--space-3)",
    paddingBlockStart: "var(--space-5)",
  });
  galleryActions.append(themeField);
  galleryTop.append(galleryHeader, galleryActions);
  app.append(galleryTop);

  // The gallery replaces the task page; its preview has no execution callback.
  document.querySelector("#execution-confirmation")?.remove();
  const confirmationPreview = createExecutionConfirmation([
    app, document.querySelector("#theme-options"),
  ]);
  document.body.append(confirmationPreview.element);
  const previewButton = document.createElement("button");
  previewButton.type = "button";
  previewButton.className = "nami-button nami-button--secondary";
  previewButton.dataset.galleryConfirmationPreview = "";
  renderText(previewButton, "Preview destructive confirmation");
  const previewResult = document.createElement("span");
  previewResult.setAttribute("role", "status");
  renderText(previewResult, "Preview only. No files will change.");
  previewButton.addEventListener("click", () => {
    confirmationPreview.show({
      destructiveOperationCount: 13,
      returnFocus: previewButton,
      onCancel: () => renderText(previewResult, "Preview canceled. No files were changed."),
      onConfirm: () => renderText(previewResult, "Preview confirmed. No files were changed."),
    });
  });
  galleryActions.append(previewButton, previewResult);
  // Each press shows the next state of the Stop all dialog.
  const stopAllPreview = createExecutionConfirmation([app, document.querySelector("#theme-options")], {
    id: "stop-all-preview", heading: "Confirm stopping all tasks", confirm: "Stop all", least: 0, live: true,
    consequence: "Stopped tasks are canceled and keep the changes they already made. "
      + "If you do not stop them, what is paused stays paused until you resume it, and the rest goes on.",
    count: (_value, message) => message,
  });
  document.body.append(stopAllPreview.element);
  const stopAllStates = [
    [cause("pausing_all"), [], false, "Keep paused"],
    [cause("stop_all_count", { count: 12 }), [cause("stop_all_queued", { resume: true }), cause("stop_all_starting")], true, "Keep paused"],
    [cause("stop_all_count", { count: 0 }), [], false, "Close"],
    [cause("stop_all_delayed", { wait: true, check: true }), [], false, "Close"],
    [cause("stop_all_unconfirmed", { usable: true }), [], false, "Close"],
    [cause("stop_all_refused", { usable: true }), [], false, "Close"],
  ];
  const stopAllButton = document.createElement("button");
  stopAllButton.type = "button";
  stopAllButton.className = "nami-button nami-button--secondary";
  renderText(stopAllButton, "Preview Stop all states");
  stopAllButton.addEventListener("click", () => {
    const [message, notes, ready, dismiss] = stopAllStates[0];
    stopAllStates.push(stopAllStates.shift());
    stopAllPreview.show({ destructiveOperationCount: 0, countDetail: wording(message),
      notes: notes.map((note) => wording(note)), ready, dismiss, returnFocus: stopAllButton,
      onCancel: () => {}, onConfirm: () => {} });
  });
  galleryActions.append(stopAllButton);
  // Each press shows the next state of the Close finished tasks dialog; a box only ticks.
  const closePreview = createCloseFinishedConfirmation([app, document.querySelector("#theme-options")]);
  document.body.append(closePreview.element);
  const closeState = (finished, blank, count, notes, more = {}) => ({ counts: { finished, "not-started": blank }, finished: true,
    "not-started": false, keep: true, proposed: { length: count }, message: cause("close_count", { count }), notes, ...more });
  const closeStates = [
    closeState(12, 3, 11, [cause("close_note_open")]),
    closeState(12, 3, 14, [cause("close_note_open"), cause("close_note_canceled", { count: 2 }), cause("close_note_queued", { count: 1 }),
      cause("close_note_busy", { count: 1 }), cause("close_note_setup"), cause("close_note_hidden")], { "not-started": true }),
    closeState(0, 3, 0, [], { keep: null, message: cause("close_none_chosen") }),
    closeState(0, 0, 0, [cause("close_note_busy", { count: 1 })], { keep: null, message: cause("close_nothing") }),
  ];
  const closeButton = document.createElement("button");
  closeButton.type = "button";
  closeButton.className = "nami-button nami-button--secondary";
  renderText(closeButton, "Preview Close finished tasks states");
  closeButton.addEventListener("click", () => {
    let view = closeStates[0];
    closeStates.push(closeStates.shift());
    closePreview.show({ view, returnFocus: closeButton, onCancel: () => {}, onConfirm: () => {},
      onChoose: (box, ticked) => { view = { ...view, [box]: ticked }; closePreview.update(view); } });
  });
  galleryActions.append(closeButton);
  document.querySelector("#about-notice-dialog")?.remove();
  const aboutPreview = createAboutNotices([app, document.querySelector("#theme-options")]);
  document.body.append(aboutPreview.element);
  const aboutButtons = ["License", "Open source acknowledgements"].map((caption, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "nami-button nami-hyperlink-button";
    renderText(button, caption);
    button.addEventListener("click", () => index === 0
      ? aboutPreview.showLicense(button) : aboutPreview.showAcknowledgements(button));
    galleryActions.append(button);
    return button;
  });

  const feedbackActions = document.createElement("div");
  Object.assign(feedbackActions.style, {
    display: "flex", flexWrap: "wrap", alignItems: "center",
    gap: "var(--space-3)", paddingBlockStart: "var(--space-3)",
  });
  const feedbackStatus = document.createElement("span");
  feedbackStatus.setAttribute("role", "status");
  renderText(feedbackStatus, "Windows previews. No tasks will run.");
  const feedbackButtons = [
    ["toast", "Show test toast", "Sending test toast…", "Test toast sent to Windows."],
    ["flash", "Minimize and flash taskbar", "Flashing taskbar…", "Flash preview finished."],
    ["progress", "Show taskbar progress", "Showing progress for 3 seconds…", "Progress cleared."],
  ].map(([action, label, pending, done]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "nami-button nami-button--secondary";
    button.disabled = true;
    renderText(button, label);
    button.addEventListener("click", async () => {
      for (const control of feedbackButtons) control.disabled = true;
      renderText(feedbackStatus, pending);
      try {
        await dispatchInteractive("test_gallery_feedback", Object.freeze({ action }), validAccepted);
        renderText(feedbackStatus, done);
      } catch {
        renderText(feedbackStatus, action === "toast"
          ? "Toast unavailable. Check Windows notification settings."
          : "Taskbar preview unavailable.");
      } finally {
        for (const control of feedbackButtons) control.disabled = false;
        if (document.activeElement === document.body) button.focus({ preventScroll: true });
      }
    });
    return button;
  });
  feedbackActions.append(...feedbackButtons, feedbackStatus);
  galleryTop.append(feedbackActions);

  const galleryRail = createTaskRail({
    onCreate() {},
    onSelect() {},
    onClose() {},
    onRetryUpdates() {},
    onHistory() {},
    onSettings() {},
    onPauseAll() {},
    onResumeAll() {},
    onStopAll() {},
    onCloseFinished() {},
  });
  const railTasks = [
    taskFixture({
      taskId: "task-gallery-executing", label: "Current sync", review: null,
      taskKind: "sync-plan", requestId: "3".repeat(32),
      planRequestId: "1".repeat(32), sessionKind: "sync-execution",
      sessionId: "1".repeat(32), executionSessionId: "1".repeat(32),
      form: { source: { text: "C:\\source" }, target: { text: "D:\\target" } },
      sessionState: "active", executionExists: true,
      snapshot: { session_id: "1".repeat(32), session_state: "active", lifecycle_state: "running",
        session_progress: "continuation", phase: "execute", presentation: {
        value: 40, determinate: true, indeterminate: false,
        items_done: 4, items_total: 10,
        throughput_bytes_per_second: null, eta_seconds: null,
      } },
      error: null, closePending: false, executionAttempt: null,
    }),
    taskFixture({
      taskId: "task-gallery-ready", label: "Ready sync",
      review: {summary: {source_path:"C:\\source", target_path:"D:\\target",
        selected_operation_count:3, filter_counts:{all:3}, required_bytes:"1024"}},
      taskKind: "sync-plan", requestId: "4".repeat(32),
      planRequestId: "2".repeat(32), sessionKind: "sync-plan",
      sessionId: "2".repeat(32), executionSessionId: "2".repeat(32),
      form: { source: { text: "C:\\source" }, target: { text: "D:\\target" } },
      sessionState: "completed", executionExists: false,
      snapshot: null,
      error: null, closePending: false, executionAttempt: null,
    }),
    taskFixture({
      taskId: "task-gallery-issues", label: "Completed sync with issues", review: null,
      taskKind: "sync-plan", requestId: "3".repeat(32),
      planRequestId: "3".repeat(32), sessionKind: "sync-execution",
      sessionId: "3".repeat(32), executionSessionId: "3".repeat(32),
      form: { source: { text: "C:\\source" }, target: { text: "D:\\target" } },
      sessionState: "completed", executionExists: true,
      snapshot: {session_id:"3".repeat(32), session_state:"completed", lifecycle_state:"completed",
        session_progress:null, phase:"execute",
        terminal_result:{headline:"degraded", disposition:"ran", integrity:"not-run",
          recording:"degraded", audit:"ok", error:null},
        presentation:{value:100, determinate:true, indeterminate:false,
          items_done:10, items_total:10, throughput_bytes_per_second:null, eta_seconds:null}},
      error: null, closePending: false, executionAttempt: null,
    }),
  ];
  galleryRail.render(railTasks, "task-gallery-executing", false);
  galleryRail.element.querySelector('.nami-task-card[aria-current="page"]')
    ?.setAttribute("aria-selected", "true");
  app.append(galleryRail.element);

  function icon(name, size = "md") {
    const value = createIcon(document, name, size);
    if (!(value instanceof HTMLElement)) {
      throw new TypeError("icon registry did not create an element");
    }
    value.setAttribute("aria-hidden", "true");
    return value;
  }

  function resolvedStateAliases(element) {
    const probe = document.createElement("span");
    probe.style.color = "var(--nami-state-foreground)";
    probe.style.backgroundColor = "var(--nami-state-background)";
    probe.style.borderColor = "var(--nami-state-indicator)";
    probe.style.forcedColorAdjust = "none";
    probe.style.position = "fixed";
    probe.style.visibility = "hidden";
    element.append(probe);
    const style = getComputedStyle(probe);
    const value = {
      foreground: style.color,
      background: style.backgroundColor,
      indicator: style.borderColor,
    };
    probe.remove();
    return value;
  }

  function computedRow(element, definition, shape, text) {
    const style = getComputedStyle(element);
    const aliases = resolvedStateAliases(element);
    const fontSize = parseFloat(style.fontSize);
    const fontWeight = parseInt(style.fontWeight, 10) || 400;
    const shapeStyle = getComputedStyle(shape, "::before");
    const shapeBounds = shape.getBoundingClientRect();
    return {
      key: definition.key,
      text: definition.text,
      hue: definition.hue,
      form: definition.form,
      rendered_form: transparentColor(style.backgroundColor) ? "text" : "fill",
      icon: definition.icon,
      shape: definition.shape,
      cue: definition.cue,
      visible_text: text.textContent,
      shape_content: shapeStyle.content,
      shape_color: shapeStyle.color,
      shape_display: shapeStyle.display,
      shape_visibility: shapeStyle.visibility,
      shape_opacity: shapeStyle.opacity,
      shape_width: shapeBounds.width,
      shape_height: shapeBounds.height,
      height: element.getBoundingClientRect().height,
      foreground: style.color,
      background: style.backgroundColor,
      indicator: shapeStyle.color,
      border_width: style.borderWidth,
      border_style: style.borderStyle,
      alias_foreground: aliases.foreground,
      alias_background: aliases.background,
      alias_indicator: aliases.indicator,
      aliases_consumed: style.color === aliases.foreground &&
        style.backgroundColor === aliases.background &&
        shapeStyle.color === aliases.indicator,
      large_text: fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700),
      icon_color: getComputedStyle(element.querySelector(".nami-icon")).backgroundColor,
      mask_image: getComputedStyle(element.querySelector(".nami-icon")).maskImage,
    };
  }

  const semanticProbes = document.createElement("div");
  semanticProbes.style.position = "fixed";
  semanticProbes.style.insetInlineStart = "-10000px";
  semanticProbes.ariaHidden = "true";
  app.append(semanticProbes);
  function semanticRows(definitions, prefix, className) {
    const section = document.createElement("section");
    const specimens = [];
    for (const definition of definitions) {
      const row = document.createElement("div");
      row.className = className;
      row.dataset[prefix] = definition.key;
      row.dataset.form = definition.form;
      row.dataset.shape = definition.shape;
      const glyph = icon(definition.icon);
      const shape = document.createElement("span");
      shape.className = "nami-state-cue";
      shape.setAttribute("aria-hidden", "true");
      const text = document.createElement("span");
      renderText(text, `${definition.text}: ${definition.cue}`);
      row.append(glyph, shape, text);
      section.append(row);
      specimens.push({ row, definition, shape, text });
    }
    semanticProbes.append(section);
    return specimens.map(({ row, definition, shape, text }) =>
      computedRow(row, definition, shape, text),
    );
  }

  function transparentColor(value) {
    const normalized = value.toLowerCase().replaceAll(" ", "");
    return normalized === "transparent"
      || /^rgba\([^)]*,0(?:\.0+)?\)$/u.test(normalized)
      || /\/0(?:\.0+)?%?\)$/u.test(normalized);
  }

  function specimenGrid(section, minimum) {
    section.style.gridColumn = "1 / -1";
    section.style.display = "grid";
    section.style.gridTemplateColumns = `repeat(auto-fit, minmax(min(100%, ${minimum}rem), 1fr))`;
    section.style.gap = "var(--space-4)";
  }

  function lifecycleProgressRows(definitions) {
    const section = document.createElement("section");
    section.dataset.gallerySection = "lifecycle_progress";
    specimenGrid(section, 12);
    const specimens = [];
    for (const definition of definitions) {
      const specimen = document.createElement("div");
      specimen.dataset.galleryLifecycleProgress = definition.key;
      const label = document.createElement("span");
      renderText(label, definition.key);
      const progress = document.createElement("div");
      progress.className = "nami-progress";
      progress.dataset.lifecycle = definition.lifecycle;
      progress.setAttribute("role", "progressbar");
      progress.setAttribute("aria-label", `${definition.key} progress`);
      progress.setAttribute("aria-valuemin", "0");
      progress.setAttribute("aria-valuemax", "100");
      progress.setAttribute("aria-valuenow", "55");
      const bar = document.createElement("div");
      bar.className = "nami-progress__bar";
      bar.style.setProperty("--nami-progress-value", "55%");
      progress.append(bar);
      const motionProbe = document.createElement("div");
      motionProbe.className = "nami-progress nami-progress--indeterminate";
      motionProbe.dataset.lifecycle = definition.lifecycle;
      motionProbe.style.position = "fixed";
      motionProbe.style.visibility = "hidden";
      const motionBar = document.createElement("div");
      motionBar.className = "nami-progress__bar";
      motionProbe.append(motionBar);
      specimen.append(label, progress, motionProbe);
      section.append(specimen);
      specimens.push({ definition, progress, bar, motionBar });
    }
    app.append(section);
    return specimens;
  }

  function controlElement(definition, state) {
    let root = document.createElement(definition.tag);
    let element = root;
    element.className = definition.className;
    if (definition.operation !== undefined) {
      element.dataset.operation = definition.operation;
    }
    if (definition.key === "button_clear") {
      element.append(icon("dismiss", "sm"));
      const text = document.createElement("span");
      renderText(text, "Clear");
      element.append(text);
    } else if (definition.key === "dropdown") {
      root = document.createElement("div");
      root.className = "nami-combobox";
      element = document.createElement("button");
      element.className = definition.className;
      element.type = "button";
      element.setAttribute("role", "combobox");
      element.setAttribute("aria-haspopup", "listbox");
      element.setAttribute("aria-expanded", "false");
      const value = document.createElement("span");
      renderText(value, "Folder");
      element.append(value);
      root.append(element);
    } else if (definition.key === "tri_state_checkbox") {
      element.type = "checkbox";
      element.indeterminate = true;
      element.setAttribute("aria-checked", "mixed");
    } else if (definition.key === "progress_determinate") {
      root = document.createElement("div");
      root.className = "nami-progress";
      root.dataset.lifecycle = "executing";
      root.setAttribute("role", "progressbar");
      root.setAttribute("aria-valuemin", "0");
      root.setAttribute("aria-valuemax", "100");
      root.setAttribute("aria-valuenow", "55");
      const bar = document.createElement("div");
      bar.className = "nami-progress__bar";
      bar.style.setProperty("--nami-progress-value", "55%");
      root.append(bar);
      element = root;
    } else if (definition.key === "progress_indeterminate") {
      root = document.createElement("div");
      root.className = "nami-progress nami-progress--indeterminate";
      root.dataset.lifecycle = "executing";
      root.setAttribute("role", "progressbar");
      const bar = document.createElement("div");
      bar.className = "nami-progress__bar";
      root.append(bar);
      element = root;
    } else if (definition.key === "text_input") {
      element.type = "text";
      element.value = "NamiSync";
    } else if (definition.key === "toggle" || definition.key === "toggle_off") {
      root = document.createElement("label");
      root.className = "nami-toggle";
      element = document.createElement("input");
      element.className = "nami-toggle__control";
      element.type = "checkbox";
      element.setAttribute("role", "switch");
      element.checked = definition.checked;
      const toggleText = document.createElement("span");
      renderText(toggleText, "Mirror options");
      root.append(element, toggleText);
    } else if (definition.key === "list_row") {
      element.setAttribute("role", "option");
      element.setAttribute("aria-selected", "false");
      renderText(element, "List row");
    } else if (definition.key === "tree_row") {
      // A tree row outside an instance names its own height.
      element.style.setProperty("--row-h", "28px");
      element.setAttribute("role", "treeitem");
      element.setAttribute("aria-selected", "false");
      renderText(element, "Tree row");
    } else if (definition.key.startsWith("task_card")) {
      if (definition.key === "task_card_selected") {
        element.setAttribute("aria-selected", "true");
      } else if (definition.key === "task_card_current") {
        element.setAttribute("aria-current", "true");
      }
      renderText(element, "Task card");
    } else if (definition.key === "dialog") {
      element.style.position = "static";
      element.style.margin = "0";
      element.open = true;
      renderText(element, "Confirm operation");
    } else if (definition.key === "context_menu") {
      root = document.createElement("div");
      root.className = "nami-menu";
      root.setAttribute("role", "menu");
      element = document.createElement("button");
      element.className = "nami-menu__item";
      element.setAttribute("role", "menuitem");
      renderText(element, "Context action");
      root.append(element);
    } else if (definition.key === "segmented_control") {
      root = document.createElement("div");
      root.className = "nami-segmented";
      root.setAttribute("role", "radiogroup");
      root.setAttribute("aria-label", "Activity mode");
      const sync = document.createElement("button");
      sync.className = "nami-segmented__item";
      sync.setAttribute("role", "radio");
      sync.setAttribute("aria-checked", "true");
      renderText(sync, "Sync");
      const integrity = document.createElement("button");
      integrity.className = "nami-segmented__item";
      integrity.setAttribute("role", "radio");
      integrity.setAttribute("aria-checked", "false");
      renderText(integrity, "Integrity");
      root.append(sync, integrity);
      element = sync;
    } else if (definition.key !== "progress_indeterminate") {
      renderText(element, definition.key.replaceAll("_", " "));
    }
    if (definition.key === "button") {
      element.prepend(icon("info"));
    }
    element.dataset.galleryControl = definition.key;
    element.dataset.galleryState = state;
    element.setAttribute("aria-label", `${definition.key} ${state}`);
    if (
      element.tagName === "BUTTON"
      && !new Set(["dropdown", "segmented_control"]).has(definition.key)
    ) {
      element.setAttribute("aria-pressed", String(definition.pressed ?? false));
    }
    if (state === "disabled") {
      if ("disabled" in element) {
        element.disabled = true;
      }
      element.setAttribute("aria-disabled", "true");
      if (definition.key === "dropdown") {
        root.setAttribute("aria-disabled", "true");
      }
    }
    if (state === "focused") {
      element.tabIndex = 0;
    }
    return { root, target: element };
  }

  function durationMilliseconds(value) {
    return value.split(",").reduce((maximum, raw) => {
      const part = raw.trim();
      const amount = parseFloat(part) || 0;
      const milliseconds = part.endsWith("ms") ? amount : amount * 1000;
      return Math.max(maximum, milliseconds);
    }, 0);
  }

  galleryStage = "semantic_matrix";
  const lifecycles = semanticRows(
    LIFECYCLE_CASES,
    "lifecycle",
    "nami-status-pill",
  );
  const intents = semanticRows(INTENT_CASES, "intent", "nami-badge");
  const lifecycleProgressSpecimens = lifecycleProgressRows(
    LIFECYCLE_PROGRESS_CASES,
  );
  galleryStage = "plan_matrix";
  galleryMeasurementStep = "plan_list_construction";
  const planSection = document.createElement("section");
  planSection.className = "nami-card";
  planSection.dataset.gallerySection = "plan_rows";
  planSection.style.gridArea = "work";
  // Each specimen is the data table's real frame: createTableHeader's header
  // and createTree's tree rows from one static window, filled by the page's
  // row decorator. The gallery stands in for the server: a disclosure toggle
  // recommits the window without the folder's children, and selection stays
  // in the row checkboxes.
  function createFileList(title, label, columns, definitions, decorate, caseName) {
    const heading = document.createElement("h2");
    renderText(heading, title);
    const list = document.createElement("div");
    list.className = `nami-file-list nami-table-scroll${caseName === "plan" ? " nami-plan-review" : ""}`;
    if (caseName === "plan") {
      list.style.display = "block";
      list.style.blockSize = "auto";
      list.style.gridTemplateRows = "none";
    }
    const grid = document.createElement("div");
    grid.className = `nami-file-list__grid nami-table-layout ${caseName === "plan" ? "nami-file-list__grid--plan" : "nami-inventory-review__grid"}`;
    const header = document.createElement("div");
    if (caseName !== "plan") header.classList.add("nami-inventory-review__columns");
    const masterCheckbox = document.createElement("input");
    masterCheckbox.className = "nami-checkbox";
    masterCheckbox.type = "checkbox";
    masterCheckbox.setAttribute("aria-label", `Select all ${label} rows`);
    const body = document.createElement("div");
    // The page's own body class gives the specimen its page's row styles. The
    // body stays this frame's vertical scroller under its own header, where
    // each panel scrolls its list.
    body.className = `nami-table__body ${caseName === "plan" ? "nami-plan-review__rows" : "nami-inventory-review__rows"}`;
    body.style.overflowX = "hidden";
    body.style.overflowY = "auto";
    body.ariaLabel = label;
    grid.append(header, body);
    list.append(grid);
    planSection.append(heading, list);
    const tableHeader = createTableHeader(
      header,
      grid,
      columns.map((column, index) => index === 0 ? { ...column, control: masterCheckbox } : column),
      (patch) => tableHeader.render({ ...patch, disabled: false }),
    );
    tableHeader.render({ sortColumn: "filename", sortDirection: "ascending", disabled: false });

    const collapsed = new Set();
    function windowRows() {
      const shown = definitions.filter((definition) => !collapsed.has(definition.parentKey));
      return shown.map((definition, index) => {
        const folder = definition.rowView.folder;
        const expanded = folder && !collapsed.has(definition.key);
        const siblings = shown.filter((other) => other.parentKey === definition.parentKey);
        return {
          node_id: definition.key,
          display: definition.rowView.nameText,
          depth: definition.rowView.depth,
          visible_index: index,
          parent_visible_index: definition.parentKey === undefined
            ? null
            : shown.findIndex((other) => other.key === definition.parentKey),
          first_child_visible_index: expanded ? index + 1 : null,
          position_in_set: siblings.indexOf(definition) + 1,
          set_size: siblings.length,
          expanded: folder ? expanded : null,
          definition,
          view: {
            ...definition.rowView,
            expanded,
            modifiedText: definition.rowView.modifiedText ?? "2026-09-17 12:34",
            modifiedKnown: true,
          },
        };
      });
    }
    const selectableCheckboxes = () => [...body.querySelectorAll('.nami-checkbox[type="checkbox"]')]
      .filter((checkbox) => !checkbox.disabled);
    const reconcileFolders = () => {
      for (const folder of body.querySelectorAll('[data-folder="true"]')) {
        const folderCheckbox = folder.querySelector(".nami-checkbox");
        const childCheckboxes = [...body.querySelectorAll(
          `[data-gallery-parent="${folder.dataset.galleryCase}"] .nami-checkbox`,
        )];
        if (childCheckboxes.length === 0) continue;
        const selected = childCheckboxes.filter((checkbox) => checkbox.checked).length;
        const all = selected === childCheckboxes.length;
        const mixed = selected > 0 && !all;
        folderCheckbox.checked = all;
        folderCheckbox.indeterminate = mixed;
        folderCheckbox.ariaChecked = mixed ? "mixed" : String(all);
      }
    };
    const reconcileMasterCheckbox = () => {
      const checkboxes = selectableCheckboxes();
      const all = checkboxes.every((checkbox) => checkbox.checked && !checkbox.indeterminate);
      const none = checkboxes.every((checkbox) => !checkbox.checked && !checkbox.indeterminate);
      masterCheckbox.checked = all;
      masterCheckbox.indeterminate = !all && !none;
      masterCheckbox.ariaChecked = masterCheckbox.indeterminate ? "mixed" : String(all);
    };
    body.addEventListener("change", (event) => {
      const row = event.target.closest?.('[role="treeitem"]');
      if (row?.dataset.folder === "true") {
        for (const checkbox of body.querySelectorAll(
          `[data-gallery-parent="${row.dataset.galleryCase}"] .nami-checkbox`,
        )) {
          checkbox.checked = event.target.checked;
        }
      }
      reconcileFolders();
      reconcileMasterCheckbox();
    });
    masterCheckbox.addEventListener("change", () => {
      for (const checkbox of selectableCheckboxes()) {
        checkbox.checked = masterCheckbox.checked;
        checkbox.indeterminate = false;
        checkbox.ariaChecked = String(masterCheckbox.checked);
      }
      reconcileFolders();
      reconcileMasterCheckbox();
    });

    let tree = null;
    function commit() {
      const rows = windowRows();
      // A passive commit leaves no row active, as a panel's first paint does.
      tree.commitPassiveWindow(tree.beginWindowRequest(), {
        offset: 0, total: rows.length, rows, anchor_node_id: null, anchor_visible_index: null,
      });
    }
    // Builds the table afresh with every folder expanded; a disclosure click
    // makes its row active, so evidence that needs no active row resets first.
    function reset() {
      tree?.dispose();
      collapsed.clear();
      tree = createTree(body, {
        decorateRow: (element, row) => {
          decorate(element, row.view);
          element.dataset.galleryCase = row.definition.key;
          element.dataset.galleryList = caseName;
          if (row.definition.parentKey !== undefined) {
            element.dataset.galleryParent = row.definition.parentKey;
          }
        },
        toggle: (nodeId, expanded) => {
          if (expanded) collapsed.delete(nodeId);
          else collapsed.add(nodeId);
          commit();
        },
      }, 24);
      commit();
      body.blur();
      reconcileMasterCheckbox();
    }
    reset();
    return {
      list,
      grid,
      header,
      body,
      masterCheckbox,
      rows: () => [...body.querySelectorAll(':scope > [role="treeitem"]')],
      reset,
    };
  }

  const planSpecimen = createFileList(
    "Projected sync plan rows",
    "Projected sync plan specimen",
    [
      { name: "selection", label: "Select", minimum: 2 },
      { name: "name", label: "Name", minimum: 12, sort: "filename", flexible: true },
      { name: "primary", label: "Action", minimum: 6 },
      { name: "secondary", label: "Checksum", minimum: 7 },
      { name: "size", label: "Size", minimum: 5, sort: "size" },
      { name: "modified", label: "Modified", minimum: 7, sort: "mtime" },
      { name: "notes", label: "Notes", minimum: 14 },
    ],
    PLAN_ROW_CASES,
    decoratePlanRow,
    "plan",
  );
  const integritySpecimen = createFileList(
    "Projected integrity rows",
    "Projected integrity specimen",
    [
      { name: "selection", label: "Selection", minimum: 2 },
      { name: "name", label: "Filename", minimum: 12, sort: "filename", flexible: true },
      { name: "primary", label: "Presence", minimum: 8 },
      { name: "secondary", label: "Checksum", minimum: 7 },
      { name: "size", label: "Size", minimum: 5, sort: "size" },
      { name: "modified", label: "Modified", minimum: 7, sort: "mtime" },
      { name: "notes", label: "Notes", minimum: 14 },
    ],
    INTEGRITY_ROW_CASES,
    decorateIntegrityRow,
    "integrity",
  );
  app.append(planSection);
  galleryMeasurementStep = "plan_review_construction";
  let renderedGalleryTask = null;
  let galleryWindowRequests = [];
  const planReviewCallbacks = Object.fromEntries([
    "onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute", "onControl",
    "onPlanAgain", "onHighlight", "onHighlightedSelect", "onExecutionDetail",
    "onFollowOverride", "onNavigateCurrent", "onRevealMove",
  ].map((name) => [name, () => {}]));
  // app.js builds the real task function view model for the title strip's
  // selector; this fixture opens Integrity once a Plan has run and keeps Sync
  // unavailable for an inventory.
  const { executionExists: galleryExecutionExists } = await import("/task_record.js");
  const { slot } = await import("/read_token.js");
  const galleryTaskFunctions = (task, shown) => {
    const sync = shown === "plan" || task.snapshot.taskKind !== "inventory";
    const integrity = shown === "verify" || !sync || galleryExecutionExists(task);
    return [
      { id: "plan", label: "Sync", available: sync, current: shown === "plan",
        reason: sync ? null : "This task has no sync plan" },
      { id: "verify", label: "Integrity", available: integrity, current: shown === "verify",
        reason: integrity ? null : "This plan has not run yet" },
    ];
  };

  planReviewCallbacks.onWindow = (review, offset) => {
    galleryWindowRequests.push(offset);
    if (offset === null || renderedGalleryTask === null) return;
    review.window = {
      ...review.window,
      offset,
      rows: Array.from(
        { length: Math.min(64, Math.max(0, review.window.total - offset)) },
        (_, index) => galleryRow(offset + index),
      ),
    };
    planReviewPanel.render(renderedGalleryTask);
  };
  const galleryDetailsState = {expanded:false};
  const planReviewPanel = createPlanReviewPanel(planReviewCallbacks, galleryDetailsState);
  planReviewPanel.element.dataset.gallerySection = "plan_review_controls";
  planReviewPanel.element.style.blockSize = "480px";
  planReviewPanel.element.style.gridColumn = "1 / -1";
  app.append(planReviewPanel.element);
  const planReviewTask = taskFixture({
    taskId: "task-gallery-plan", taskKind: "sync-plan",
    requestId: "5".repeat(32), planRequestId: "5".repeat(32),
    sessionId: "4".repeat(32), sessionKind: "sync-plan",
    reviewSessionId: "4".repeat(32),
    review: {
      summary: {
        source_path: "C:\\source",
        target_path: "D:\\target",
        selected_operation_count: 12,
        selectable_operation_count: 21,
        preflight_ready: true,
        preflight_refusal_count: 0,
        warning_count: 0,
        required_bytes: "5368709120",
        search_query: "",
        filters: ["update", "move_update"],
        matched_item_count: 3,
        filter_counts: {
          all: 21, copy: 4, mkdir: 1, move: 3, rename: 1, update: 2,
          move_update: 1, trash: 2, delete: 1, noop: 2, error: 0,
          unsupported: 1, blocked: 2, notice: 1, recall: 0,
        },
        sort_column: "path", sort_direction: "ascending",
        selection_state: "reviewing", scope_selectable_operation_count: 21,
        scope_selected_operation_count: 12,
      },
      window: {
        disposition: "current", view_revision: 0, highlight_revision: 0,
        offset: 0, total: 0, rows: [],
        execution: {
          execution_revision: 0, session_id: null, result: null,
          started_at: null, ended_at: null,
          failed_operation_count: null, disk_capacity_failure_count: null,
          has_successful_copied_files: null,
          gap: null, trash_location: null,
        },
      },
      pending: null,
      message: null,
      action: slot("review-action"),
    },
    error: null,
    executionExists: false,
    sessionState: "completed",
    closePending: false,
    executionAttempt: null,
    form: { options: { verify_after_execute: true, deletion_policy: "trash" } },
  });
  galleryMeasurementStep = "plan_review_initial_render";
  const galleryMovePath = "projects\\archive\\a-long-relative-destination-that-remains-available-in-the-tooltip";
  const galleryMoveDisplay = `…\\${galleryMovePath.split("\\").at(-1)}`;
  planReviewTask.review.review.window.total = 1;
  planReviewTask.review.review.window.rows = [{
    node_id: `node-${"8".repeat(32)}`, display: `12 items moved to ${galleryMoveDisplay}`,
    depth: 0, is_container: true, visible_index: 0, parent_visible_index: null,
    first_child_visible_index: null, position_in_set: 1, set_size: 1,
    expanded: false, row_kind: "prior-group", operation_id: null, operation_kind: null,
    presentation_kind: null, prior_name: null,
    reason: null, blocked_reason: null, selection: "disabled", highlighted: false,
    selectable_operation_count: 0, selected_operation_count: 0, operation_count: 0,
    size: null, mtime_ns: null, dependency_count: 0, risk: "none",
    move_peer_id: `node-${"9".repeat(32)}`,
    move_group: { count: 12, destination_display: galleryMoveDisplay },
    notice: null, selection_exclusion_reason: null, execution: null,
  }];
  planReviewPanel.render(planReviewTask);
  const galleryMovePill = planReviewPanel.element.querySelector(".nami-plan-move-pill");
  const moveStatePreview = document.createElement('div');
  moveStatePreview.style.position = 'fixed';
  moveStatePreview.style.insetInlineStart = '-10000px';
  moveStatePreview.style.insetBlockStart = '0';
  document.body.append(moveStatePreview);
  const moveStatePills = Object.fromEntries(["hover", "pressed", "focused"].map((state) => {
    const pill = galleryMovePill.cloneNode(true);
    pill.id = `gallery-move-pill-${state}`;
    moveStatePreview.append(pill);
    return [state, pill];
  }));
  const galleryMoveBadgeStyle = getComputedStyle(galleryMovePill.querySelector(".nami-badge"));
  const galleryDark = document.documentElement.dataset.theme === "dark";
  const galleryForced = matchMedia("(forced-colors: active)").matches;
  if (!galleryForced && (galleryMoveBadgeStyle.backgroundColor !== (galleryDark ? "rgb(51, 17, 85)" : "rgb(187, 136, 238)")
      || galleryMoveBadgeStyle.color !== (galleryDark ? "rgb(187, 136, 238)" : "rgb(51, 17, 85)"))
      || galleryMovePill.title !== `12 items moved to ${galleryMoveDisplay}`
      || galleryMovePill.ariaLabel !== galleryMovePill.title
      || getComputedStyle(galleryMovePill.querySelector(".nami-plan-move-pill__destination")).textOverflow !== "ellipsis") {
    throw new Error("move pill color, cap or accessible destination changed");
  }
  const planDetailsToggle = planReviewPanel.element.querySelector('[data-action="toggle-execution-details"]');
  const planItemPane = planReviewPanel.element.querySelector(".nami-plan-review__detail");
  planDetailsToggle.click();
  if (planDetailsToggle.ariaExpanded !== "true"
      || planItemPane.closest("[hidden]") !== null
      || !planItemPane.textContent.includes("Highlight an item to see its details.")) {
    throw new Error("Plan status card must show the empty item pane when expanded");
  }
  planDetailsToggle.click();
  galleryMeasurementStep = "plan_review_static_contract";
  const semanticSettings = planReviewPanel.element.querySelector(".nami-plan-review__settings");
  const filterSpecimen = planReviewPanel.element.querySelector('[data-filter="noop"]');
  galleryMeasurementStep = "plan_review_filter_spacing";
  if (filterSpecimen.children[1].textContent !== "No change"
      || filterSpecimen.children[2].textContent !== "2"
      || getComputedStyle(filterSpecimen).wordSpacing !== "0px") {
    throw new Error("filter label/count spacing must not stretch words");
  }
  const pathValues = [...planReviewPanel.element.querySelectorAll(".nami-labeled-path__value")];
  galleryMeasurementStep = "plan_review_path_alignment";
  if (Math.abs(pathValues[0].getBoundingClientRect().left - pathValues[1].getBoundingClientRect().left) > 0.5) {
    throw new Error("Plan path starts must align");
  }
  const resetBounds = planReviewPanel.element.querySelector('[data-action="plan-again"]').getBoundingClientRect();
  galleryMeasurementStep = "plan_review_reset_geometry";
  if (Math.abs(resetBounds.width - resetBounds.height) > 0.5) throw new Error("Plan again must be square");
  const semanticPaths = planReviewPanel.element.querySelector(".nami-plan-review__paths");
  const settingBounds = semanticSettings.getBoundingClientRect();
  const pathBounds = semanticPaths.getBoundingClientRect();
  const statusDetail = planReviewPanel.element.querySelector(".nami-plan-review__status-summary");
  const statusFeedback = planReviewPanel.element.querySelector(".nami-plan-review__status");
  galleryMeasurementStep = "plan_review_status_typography";
  if (getComputedStyle(statusFeedback).fontSize !== getComputedStyle(statusDetail).fontSize
      || getComputedStyle(statusFeedback).color !== getComputedStyle(statusDetail).color) {
    throw new Error("status feedback must share secondary status typography and color");
  }
  galleryMeasurementStep = "plan_review_caption_typography";
  if (getComputedStyle(semanticPaths).fontSize !== "12px"
      || getComputedStyle(semanticSettings).fontSize !== "12px") {
    throw new Error("Plan paths and semantic settings must use caption size");
  }
  galleryMeasurementStep = "plan_review_setting_alignment";
  if (Math.abs(settingBounds.left - resetBounds.left) > 4) {
    throw new Error("semantic icons must align optically with the Plan-again button");
  }
  galleryMeasurementStep = "plan_review_path_label_gap";
  for (const value of pathValues) {
    const label = value.previousElementSibling;
    if (value.getBoundingClientRect().left - label.getBoundingClientRect().right > 4.5) {
      throw new Error("path label gap must stay compact");
    }
  }
  const semanticColorProbe = document.createElement("span");
  semanticSettings.append(semanticColorProbe);
  galleryMeasurementStep = "plan_review_setting_states";
  for (const [verify, deletion, glyphs, tones] of [
    [true, "trash", ["arrow-sync-checkmark-filled", "delete"], ["accent", "muted"]],
    [false, "additive", ["arrow-sync", "document-add-filled"], ["muted", "accent"]],
  ]) {
    planReviewTask.attempts.start.form.options = { verify_after_execute: verify, deletion_policy: deletion };
    planReviewPanel.render(planReviewTask);
    const rows = [...semanticSettings.children].slice(0, 2);
    for (const [index, row] of rows.entries()) {
      const icon = row.querySelector(".nami-icon");
      const token = tones[index] === "accent" ? "--color-accent-fill" : "--color-neutral-foreground-tertiary";
      semanticColorProbe.style.color = `var(${token})`;
      if (!icon.classList.contains(`nami-icon--${glyphs[index]}`)
          || getComputedStyle(icon).color !== getComputedStyle(semanticColorProbe).color
          || getComputedStyle(row.lastElementChild).color !== getComputedStyle(row).color) {
        throw new Error("semantic setting icon/label color mismatch");
      }
    }
    const currentSettings = semanticSettings.getBoundingClientRect();
    const currentPaths = semanticPaths.getBoundingClientRect();
    if (Math.abs(currentSettings.left - settingBounds.left) > 0.5
        || Math.abs(currentSettings.width - settingBounds.width) > 0.5
        || Math.abs(currentPaths.width - pathBounds.width) > 0.5) {
      throw new Error("semantic setting text shifted the path/setting slots");
    }
  }
  semanticColorProbe.style.color = "var(--color-neutral-foreground-tertiary)";
  const tertiaryColor = getComputedStyle(semanticColorProbe).color;
  // Forced colors give the active and highlighted rows' cells HighlightText,
  // as Inventory's do, so the tertiary check skips them: the panel's first
  // window makes its first row active.
  const forcedColors = matchMedia("(forced-colors: active)").matches;
  for (const cell of app.querySelectorAll(".nami-file-row__size, .nami-plan-row__modified, .nami-file-row__notes")) {
    if (forcedColors && cell.closest('[data-active="true"], [data-highlighted="true"]') !== null) continue;
    if (getComputedStyle(cell).color !== tertiaryColor) throw new Error("metadata must use tertiary text");
  }
  semanticColorProbe.remove();
  galleryMeasurementStep = "plan_review_session_states";
  planReviewPanel.render(taskWith(planReviewTask, { review: null, sessionState: "active" }));
  for (const action of ["execute", "plan-again", "pause"]) {
    if (!planReviewPanel.element.querySelector(`[data-action="${action}"]`)?.disabled) {
      throw new Error(`loading Plan advertises unavailable ${action}`);
    }
  }
  // A named planning session can be canceled before its first live status.
  const cancelPlanning = planReviewPanel.element.querySelector('[data-action="cancel"]');
  if (cancelPlanning.disabled || cancelPlanning.ariaLabel !== "Cancel planning") {
    throw new Error("loading Plan must offer Cancel planning");
  }
  if (!planReviewPanel.element.querySelector(".nami-plan-review__progress")
      .classList.contains("nami-progress--indeterminate")) {
    throw new Error("loading Plan status must show indeterminate planning");
  }
  planReviewPanel.render(taskWith(planReviewTask, { review: null, sessionState: "failed", error: cause("plan_unavailable") }));
  if (planReviewPanel.element.querySelector(".nami-plan-review__progress")
      .classList.contains("nami-progress--indeterminate")) {
    throw new Error("failed planning must stop indeterminate progress");
  }
  planReviewPanel.dispose();
  planReviewTask.attempts.start.form.options = { verify_after_execute: true, deletion_policy: "trash" };
  planReviewPanel.render(planReviewTask);
  if (planReviewPanel.element.querySelector('[data-action="execute"]').disabled) {
    throw new Error("loaded review must restore Execute after reuse");
  }
  if (planReviewPanel.element.querySelector(".nami-plan-review__progress")
      .classList.contains("nami-progress--indeterminate")) {
    throw new Error("ready Plan progress must return to idle");
  }
  galleryMeasurementStep = "plan_review_filter_menu";
  const filterTrigger = planReviewPanel.element.querySelector('[data-action="filter-menu"]');
  if (filterTrigger.children[2].textContent !== "Filters ·"
      || filterTrigger.children[3].textContent !== "3/21" || filterTrigger.dataset.active !== "true") {
    throw new Error("Filter trigger must show matching and total items");
  }
  filterTrigger.scrollIntoView({block: "center"});
  await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  filterTrigger.click();
  const menuCounts = [...planReviewPanel.element.querySelectorAll('.nami-filter-menu__popup:not([hidden]) .nami-filter-count')];
  if (menuCounts.length < 2 || menuCounts.some((count) =>
    Math.abs(count.getBoundingClientRect().right - menuCounts[0].getBoundingClientRect().right) > 0.5)) {
    throw new Error("filter menu counts must align right");
  }

  const settleFilterTransition = async () => {
    const animations = filterTrigger.getAnimations();
    let timeout;
    try {
      await Promise.race([
        Promise.all(animations.map((animation) => animation.finished)),
        new Promise((_, reject) => {
          timeout = setTimeout(() => reject(new Error("filter transition did not settle")), 1000);
        }),
      ]);
      await new Promise((resolve) => requestAnimationFrame(resolve));
    } finally {
      clearTimeout(timeout);
    }
  };
  await settleFilterTransition();
  const filterColorReference = document.createElement("span");
  filterColorReference.style.cssText = "position:fixed;visibility:hidden;forced-color-adjust:none";
  filterColorReference.style.backgroundColor = "var(--color-accent-fill)";
  filterColorReference.style.color = "var(--color-accent-fill-foreground)";
  app.append(filterColorReference);
  const activeFilterStyle = getComputedStyle(filterTrigger);
  const primaryFilterStyle = getComputedStyle(filterColorReference);
  const filterAccentPair = activeFilterStyle.backgroundColor === primaryFilterStyle.backgroundColor
    && activeFilterStyle.color === primaryFilterStyle.color;
  const activeFilterFill = activeFilterStyle.backgroundColor;
  if (shownGlyphs(filterTrigger).join() !== "nami-icon--filter-filled,nami-icon--chevron-down-filled") {
    throw new Error(`an active Filter trigger must display only Filled icons: ${shownGlyphs(filterTrigger)}`);
  }
  const popup = planReviewPanel.element.querySelector(".nami-filter-menu__popup");
  const selectedFilter = popup.querySelector('[data-filter="update"]');
  selectedFilter.focus();
  planReviewTask.review.review.pending = "view";
  planReviewPanel.render(planReviewTask);
  if (popup.hidden || document.activeElement !== selectedFilter) throw new Error("pending filter focus lost");
  popup.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  if (!popup.hidden || document.activeElement !== filterTrigger) throw new Error("pending Escape focus lost");
  planReviewTask.review.review.pending = null;
  planReviewPanel.render(planReviewTask);
  const savedFilters = planReviewTask.review.review.summary.filters;
  const savedMatchedItems = planReviewTask.review.review.summary.matched_item_count;
  planReviewTask.review.review.summary.filters = [];
  planReviewTask.review.review.summary.matched_item_count = 21;
  planReviewPanel.render(planReviewTask);
  if (filterTrigger.children[2].textContent !== "Filters ·"
      || filterTrigger.children[3].textContent !== "21/21" || filterTrigger.dataset.active !== "false") {
    throw new Error("All must retain a neutral Filter item counter");
  }
  if (shownGlyphs(filterTrigger).join() !== "nami-icon--filter,nami-icon--chevron-down") {
    throw new Error(`a neutral Filter trigger must display only Regular icons: ${shownGlyphs(filterTrigger)}`);
  }
  await settleFilterTransition();
  filterColorReference.style.backgroundColor = "var(--color-button-fill)";
  filterColorReference.style.color = "var(--color-neutral-foreground)";
  const inactiveFilterStyle = getComputedStyle(filterTrigger);
  const neutralFilterStyle = getComputedStyle(filterColorReference);
  const filterNeutralPair = inactiveFilterStyle.backgroundColor === neutralFilterStyle.backgroundColor
    && inactiveFilterStyle.color === neutralFilterStyle.color;
  const inactiveFilterFill = inactiveFilterStyle.backgroundColor;
  filterColorReference.remove();
  planReviewTask.review.review.summary.filters = savedFilters;
  planReviewTask.review.review.summary.matched_item_count = savedMatchedItems;
  planReviewPanel.render(planReviewTask);

  const longDiagnostic = `literal terminal diagnostic ${"x".repeat(1600)}`;
  const longTrashLocation = `D:\\${"segment\\".repeat(4095)}file`;
  if (longTrashLocation.length !== 32767) throw new Error("trash-location fixture bound drifted");
  const calmExecutionResult = {
    headline: "success", filesystem: "completed", integrity: "not-run",
    recording: "ok", audit: "ok", disposition: "ran", canceled: false,
    phases: [], bytes_done: "0", bytes_total: "0", error: null,
    recording_degraded_items: 0, recording_issues: [],
    omitted_detail_count: 0, presentation_omitted_detail_count: 0,
    review_refusal: null,
  };
  const longExecutionResult = {
    ...calmExecutionResult,
    headline: "partial", filesystem: "failed", recording: "degraded",
    audit: "degraded",
    phases: [
      { phase: "prepare", status: "failed", error: longDiagnostic },
      { phase: "execute", status: "failed", error: longDiagnostic },
      { phase: "verify", status: "failed", error: longDiagnostic },
    ],
    error: longDiagnostic,
    recording_degraded_items: 1,
    recording_issues: [{ reason: "final-flush-failed", detail: longDiagnostic }],
  };
  const longExecutionDetail = {
    state: "current",
    operationId: "5".repeat(32),
    executionRevision: 1,
    focusNodeId: `node-${"7".repeat(32)}`,
    message: null,
    response: {
      disposition: "current", execution_revision: 1,
      operation_id: "5".repeat(32),
      operation: {
        kind: "copy", path: "long-diagnostic.bin",
        result: "failed", reason: "io-error",
        detail: { diagnostic: longDiagnostic },
        recording: "degraded", recording_detail: longDiagnostic,
        detail_omitted_count: 0,
      },
      automatic_verification: null,
      evidence: { state: "recorded-copy", content: {algorithm:"xxh3_128",
        digest:"0123456789abcdef0123456789abcdef", size:"4096", provenance:"copy",
        observed_at:"2026-09-23T08:00:04+00:00"} },
    },
  };

  const populatedRow = {
    node_id: `node-${"7".repeat(32)}`, display: "long-diagnostic.bin", depth: 0,
    is_container: false, visible_index: 0, parent_visible_index: null,
    first_child_visible_index: null, position_in_set: 1, set_size: 1000,
    expanded: false, row_kind: "operation", operation_id: "5".repeat(32),
    operation_kind: "copy", presentation_kind: "copy", prior_name: null, reason: null, blocked_reason: null,
    selection: "selected", selectable_operation_count: 1,
    selected_operation_count: 1, operation_count: 1, size: "4096",
    mtime_ns: "1000000000", dependency_count: 0, risk: "none",
    move_peer_id: null, move_group: null, notice: null, selection_exclusion_reason: null,
    execution: {
      operation: {
        result: "failed", reason: "io-error", recording: "degraded",
        recording_reason: "final-flush-failed", detail_omitted_count: 0,
      },
      automatic_verification: null,
      evidence: null,
    },
  };
  let galleryFocusedOperationId = null;


  function galleryRow(index) {
    const longOperation = index === 400;
    const identity = index.toString(16).padStart(32, "0");
    const selected = index < 12;
    return {
      ...populatedRow,
      node_id: longOperation ? populatedRow.node_id : "node-" + identity,
      operation_id: longOperation ? populatedRow.operation_id : identity,
      display: longOperation ? populatedRow.display : "operation-" + index + ".bin",
      visible_index: index,
      position_in_set: index + 1,
      selection: selected ? "selected" : "unselected",
      selected_operation_count: selected ? 1 : 0,
      highlighted: (longOperation ? populatedRow.operation_id : identity) === galleryFocusedOperationId,
      execution: longOperation ? populatedRow.execution : null,
    };
  }

  planReviewCallbacks.onHighlight = (review, gesture, nodeId) => {
    if (gesture !== "replace") throw new Error("gallery row activation changed");
    const row = review.window.rows.find((item) => item.node_id === nodeId);
    if (row?.operation_id !== populatedRow.operation_id) {
      throw new Error("gallery focus did not target the retained operation");
    }
    galleryFocusedOperationId = row.operation_id;
    review.summary.highlight_focus_node_id = row.node_id;
    review.summary.highlight_focus_visible_index = row.visible_index;
    review.summary.highlight_revision = (review.summary.highlight_revision ?? 0) + 1;
    for (const item of review.window.rows) item.highlighted = item.node_id === row.node_id;
    review.executionDetail = longExecutionDetail;
    review.planDetail = {nodeId:row.node_id, state:"current", response:{detail:{
      path:"TargetCase\\" + "long-directory\\".repeat(12) + "long-diagnostic.bin", path_origin:"target",
      source_path:"SourceCase\\" + "original-directory\\".repeat(12) + "long-diagnostic.bin",
      prior_path:null, move_destination_path:null, notice:null}}};
    planReviewPanel.render(renderedGalleryTask);
  };

  let diagnosticDefaultRailWidth = null;
  function expectedLocalTime(value) {
    return new Date(value).toLocaleString("sv-SE", {
      year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    });
  }
  async function diagnosticLayout(caseName, blockSize, expanded, populated) {
    if (blockSize === null) planReviewPanel.element.style.removeProperty("block-size");
    else planReviewPanel.element.style.blockSize = `${blockSize}px`;
    const result = populated ? longExecutionResult : calmExecutionResult;
    galleryFocusedOperationId = null;
    galleryWindowRequests = [];
    renderedGalleryTask = taskWith(planReviewTask, {
      requestId: "7".repeat(32), sessionKind: "sync-execution",
      sessionId: "6".repeat(32), executionSessionId: "6".repeat(32),
      reviewSessionId: "6".repeat(32),
      executionExists: true,
      sessionState: populated ? "failed" : "completed",
      review: {
        ...planReviewTask.review.review,
        summary: {
          ...planReviewTask.review.review.summary, selection_state: "committed",
          matched_item_count: populated ? 3 : 0,
          highlight_focus_node_id: null, highlight_focus_visible_index: null,
          highlight_revision: 0,
        },
        window: {
          ...planReviewTask.review.review.window,
          execution: {
            execution_revision: 1, session_id: "6".repeat(32), result,
            started_at: "2026-09-23T08:00:00+00:00",
            ended_at: "2026-09-23T08:00:04+00:00",
            failed_operation_count: populated ? 1 : 0,
            has_successful_copied_files: populated,
            disk_capacity_failure_count: 0, gap: null,
            trash_location: populated ? longTrashLocation : null,
          },
          offset: 0,
          total: populated ? 1000 : 0,
          rows: populated ? [galleryRow(0)] : [],
        },
        executionDetail: null,
      },
    });
    planReviewPanel.render(renderedGalleryTask);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const toggle = planReviewPanel.element.querySelector(".nami-plan-review__details-toggle");
    if (!(toggle instanceof HTMLButtonElement)) throw new TypeError(`${caseName} Details toggle is unavailable`);
    if ((toggle.getAttribute("aria-expanded") === "true") !== expanded && !toggle.hidden) toggle.click();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const pageScroll = { x: window.scrollX, y: window.scrollY };
    planReviewPanel.element.scrollIntoView({ block: "end", inline: "nearest" });
    const content = planReviewPanel.element.querySelector(".nami-plan-review__content");
    const table = planReviewPanel.element.querySelector(".nami-plan-review__table-card");
    const tableHeader = table?.querySelector(".nami-file-list__header");
    const viewport = planReviewPanel.element.querySelector(".nami-plan-review__list");
    const diagnostics = planReviewPanel.element.querySelector(".nami-plan-review__diagnostics");
    const globalDiagnostics = planReviewPanel.element.querySelector(".nami-plan-review__global-diagnostics");
    const issueRegion = planReviewPanel.element.querySelector(".nami-plan-review__execution-issues");
    const trashRegion = planReviewPanel.element.querySelector(".nami-plan-review__execution-trash");
    const detailRegion = planReviewPanel.element.querySelector(".nami-plan-review__detail");
    const detailBody = detailRegion.querySelector(".nami-plan-review__detail-body");
    if (!(content instanceof HTMLElement) || !(table instanceof HTMLElement)
        || !(tableHeader instanceof HTMLElement)
        || !(viewport instanceof HTMLElement) || !(diagnostics instanceof HTMLElement)
        || !(globalDiagnostics instanceof HTMLElement)
        || !(issueRegion instanceof HTMLElement) || !(trashRegion instanceof HTMLElement)
        || !(detailRegion instanceof HTMLElement) || !(detailBody instanceof HTMLElement)) {
      throw new TypeError(`${caseName} diagnostic geometry is unavailable`);
    }
    const initialOffset = renderedGalleryTask.review.review.window.offset;
    if (populated) {
      viewport.scrollTop = 400 * 24;
      viewport.dispatchEvent(new Event("scroll"));
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
    const adoptedOffset = renderedGalleryTask.review.review.window.offset;
    let visibleRow = populated ? [...viewport.querySelectorAll("[data-node-id]")]
      .find((row) => row.id.endsWith("-row-400")) : null;
    if (populated && visibleRow instanceof HTMLElement) {
      const focusedNodeId = visibleRow.dataset.nodeId;
      visibleRow.click();
      await new Promise((resolve) => requestAnimationFrame(resolve));
      visibleRow = [...viewport.querySelectorAll("[data-node-id]")]
        .find((row) => row.dataset.nodeId === focusedNodeId && row.isConnected) ?? null;
    }
    const rootBounds = planReviewPanel.element.getBoundingClientRect();
    const contentBounds = content.getBoundingClientRect();
    const tableBounds = table.getBoundingClientRect();
    const visibleColumns = diagnostics.hidden
      ? [] : [globalDiagnostics, detailRegion].filter((region) => !region.hidden);
    const visibleCount = expanded ? 2 : 0;
    const rootFits = planReviewPanel.element.scrollHeight <= planReviewPanel.element.clientHeight + 1
      && contentBounds.bottom <= rootBounds.bottom + 1;
    const tableUsable = tableBounds.height > 0 && viewport.clientHeight >= 48;
    function controlFits(control) {
      if (control.closest("[hidden]") !== null) return true;
      const bounds = control.getBoundingClientRect();
      return bounds.width > 0 && bounds.height > 0
        && bounds.left >= rootBounds.left - 1 && bounds.right <= rootBounds.right + 1;
    }
    const hiddenMenuControl = planReviewPanel.element.querySelector(
      ".nami-filter-menu__popup[hidden] button",
    );
    const hiddenDescendantExempt = hiddenMenuControl instanceof HTMLButtonElement
      && controlFits(hiddenMenuControl);
    const collapsedControl = document.createElement("button");
    collapsedControl.tabIndex = 0;
    collapsedControl.style.cssText = [
      "appearance: none", "position: absolute", "inline-size: 0", "block-size: 0",
      "min-inline-size: 0", "min-block-size: 0", "padding: 0", "border: 0",
      "margin: 0", "overflow: hidden",
    ].join(";");
    planReviewPanel.element.append(collapsedControl);
    const visibleCollapsedRejected = !controlFits(collapsedControl);
    collapsedControl.remove();
    const list = table.querySelector(".nami-plan-review__list");
    const viewportBounds = viewport.getBoundingClientRect();
    const listBounds = list.getBoundingClientRect();
    const rowBounds = visibleRow?.getBoundingClientRect();
    const wholeRowReachable = !populated || (
      rowBounds !== undefined
      && rowBounds.height >= 23.5
      && rowBounds.top >= Math.max(tableHeader.getBoundingClientRect().bottom, rootBounds.top) - 1
      && rowBounds.bottom <= Math.min(
        viewportBounds.bottom, listBounds.top + list.clientHeight, rootBounds.bottom,
      ) + 1
    );
    const otherControlsFit = [...planReviewPanel.element.querySelectorAll("button")]
      .filter((control) => !control.closest(".nami-plan-review__list"))
      .every(controlFits);
    function hitTableControl(control) {
      const bounds = control.getBoundingClientRect();
      const x = (bounds.left + bounds.right) / 2;
      const y = (bounds.top + bounds.bottom) / 2;
      const hit = document.elementFromPoint(x, y);
      return bounds.width > 0 && bounds.height > 0
        && bounds.left >= Math.max(listBounds.left, rootBounds.left) - 1
        && bounds.right <= Math.min(listBounds.left + list.clientWidth, rootBounds.right) + 1
        && y >= listBounds.top && y <= listBounds.top + list.clientHeight
        && (hit === control || control.contains(hit));
    }
    let rowActivationReachable = !populated;
    if (populated && visibleRow !== null) {
      const previousFocus = document.activeElement;
      const previousLeft = list.scrollLeft;
      const previousTop = viewport.scrollTop;
      list.scrollLeft = list.scrollWidth;
      await new Promise((resolve) => requestAnimationFrame(resolve));
      list.scrollLeft = 0;
      const rowVisibleBounds = visibleRow.getBoundingClientRect();
      const rowX = Math.max(listBounds.left, rowVisibleBounds.left) + 48;
      const rowY = (rowVisibleBounds.top + rowVisibleBounds.bottom) / 2;
      const rowHit = document.elementFromPoint(rowX, rowY);
      // The tree root takes focus; the activated row is its active descendant.
      const treeRoot = viewport.querySelector(".nami-plan-review__rows");
      treeRoot.focus({ preventScroll: true });
      rowActivationReachable = wholeRowReachable
        && rowHit !== null && visibleRow.contains(rowHit)
        && document.activeElement === treeRoot
        && treeRoot.getAttribute("aria-activedescendant") === visibleRow.id
        && visibleRow.dataset.highlighted === "true";
      if (previousFocus instanceof HTMLElement) previousFocus.focus({ preventScroll: true });
      list.scrollLeft = previousLeft;
      viewport.scrollTop = previousTop;
    }
    const previousLeft = list.scrollLeft;
    const headerControls = [...list.querySelectorAll(".nami-file-list__header button")];
    const headerScrollObservations = [];
    const headersReachable = headerControls.map((control) => {
      const observation = () => {
        const rect = control.getBoundingClientRect();
        return [list.scrollLeft, rect.left, rect.right, listBounds.left,
          listBounds.left + list.clientWidth].map((value) => Number(value.toFixed(3)));
      };
      list.scrollLeft = 0;
      const start = observation();
      list.scrollLeft = list.scrollWidth;
      const end = observation();
      list.scrollLeft += control.getBoundingClientRect().left - listBounds.left;
      headerScrollObservations.push([...start, ...end, ...observation()]);
      return hitTableControl(control);
    }).every(Boolean);
    list.scrollLeft = previousLeft;
    const noHorizontalControlClipping = otherControlsFit && rowActivationReachable && headersReachable;
    const cardinalityExact = diagnostics.hidden === (visibleCount === 0)
      && visibleColumns.length === visibleCount
      && (visibleCount === 0 || visibleColumns[1].getBoundingClientRect().top
        >= visibleColumns[0].getBoundingClientRect().bottom - 1);
    const issuesContentComplete = !expanded || !populated || (
      issueRegion.textContent.includes(longDiagnostic)
    );
    const trashContentComplete = !expanded || !populated || (
      trashRegion.textContent === `Trash location: ${longTrashLocation}`
    );
    const detailColumns = getComputedStyle(detailBody).gridTemplateColumns.split(" ").map(parseFloat);
    const detailContentComplete = !expanded || !populated || (
      Math.abs(detailColumns[1] / detailColumns[0] - 1.5) < 0.02
      && detailBody.querySelector(".nami-detail-divider") !== null
      && detailRegion.textContent.includes(longDiagnostic)
      && ["Source path", "Target path", "Evidence digest"].every((label) => {
        const term = [...detailBody.querySelectorAll("dt")].find(value => value.textContent === label);
        const value = term?.nextElementSibling;
        return value instanceof HTMLElement && value.textContent.length >= 32
          && getComputedStyle(term).gridColumn === "1 / -1"
          && getComputedStyle(value).gridColumn === "1 / -1"
          && value.scrollWidth <= value.clientWidth + 1;
      })
    );
    issueRegion.scrollTop = issueRegion.scrollHeight;
    trashRegion.scrollTop = trashRegion.scrollHeight;
    detailRegion.scrollTop = detailRegion.scrollHeight;
    const endReachable = (region) => {
      for (let node = region; node instanceof HTMLElement
          && planReviewPanel.element.contains(node); node = node.parentElement) {
        if (node.scrollHeight <= node.clientHeight + 1) continue;
        const overflowY = getComputedStyle(node).overflowY;
        if (overflowY === "hidden" || overflowY === "clip") return false;
        if (!["auto", "scroll", "overlay"].includes(overflowY)) continue;
        const previous = node.scrollTop;
        node.scrollTop = node.scrollHeight;
        const reached = node.scrollTop > 0
          && node.scrollTop + node.clientHeight >= node.scrollHeight - 1;
        node.scrollTop = previous;
        return reached;
      }
      return region.scrollHeight <= region.clientHeight + 1
        && region.getBoundingClientRect().bottom <= rootBounds.bottom + 1;
    };
    const issuesContentReachable = issuesContentComplete && (!expanded || !populated || endReachable(issueRegion));
    const trashContentReachable = trashContentComplete && (!expanded || !populated || endReachable(trashRegion));
    const detailContentReachable = detailContentComplete && (!expanded || !populated || endReachable(detailRegion));
    issueRegion.focus();
    const issuesKeyboardReachable = !expanded || !populated || document.activeElement === issueRegion;
    trashRegion.focus();
    const trashKeyboardReachable = !expanded || !populated || document.activeElement === trashRegion;
    detailRegion.focus();
    const detailKeyboardReachable = !expanded || !populated || document.activeElement === detailRegion;
    const lineHeight = parseFloat(getComputedStyle(detailBody).lineHeight);
    const readableBody = !expanded || !populated || detailRegion.clientHeight >= Math.max(48, lineHeight * 3);
    toggle.focus();
    const disclosureBounds = toggle.getBoundingClientRect();
    const summary = planReviewPanel.element.querySelector(".nami-plan-review__summary");
    function disclosureFitsRegion(region) {
      if (!(region instanceof HTMLElement)) return false;
      const bounds = region.getBoundingClientRect();
      const left = bounds.left + region.clientLeft;
      const top = bounds.top + region.clientTop;
      return disclosureBounds.left >= left - 1
        && disclosureBounds.right <= left + region.clientWidth + 1
        && disclosureBounds.top >= top - 1
        && disclosureBounds.bottom <= top + region.clientHeight + 1;
    }
    const disclosureHit = document.elementFromPoint(
      (disclosureBounds.left + disclosureBounds.right) / 2,
      (disclosureBounds.top + disclosureBounds.bottom) / 2,
    );
    const disclosureReachable = document.activeElement === toggle
      && disclosureBounds.width > 0 && disclosureBounds.height > 0
      && [planReviewPanel.element, summary].every(disclosureFitsRegion)
      && (disclosureHit === toggle || toggle.contains(disclosureHit));
    const placeholderPresent = !expanded || populated || (
      !detailRegion.hidden && detailRegion.textContent.trim().length > 0
      && detailBody.querySelectorAll("dt").length === 0
    );
    const detailMatchesFocusedRow = !expanded || !populated || (
      visibleRow?.dataset.highlighted === "true"
      && detailRegion.textContent.includes("long-diagnostic.bin")
      && detailRegion.textContent.includes(longDiagnostic)
    );
    const titleBounds = planReviewPanel.element.querySelector(".nami-plan-review__status-title")
      .getBoundingClientRect();
    const actionBounds = planReviewPanel.element.querySelector('[data-action="plan-again"]')
      .getBoundingClientRect();
    const titleActionAligned = titleBounds.height > 0 && actionBounds.height > 0
      && Math.abs((titleBounds.top + titleBounds.bottom) / 2
        - (actionBounds.top + actionBounds.bottom) / 2) <= Math.max(2, titleBounds.height / 2);
    const statusSummary = planReviewPanel.element.querySelector(".nami-plan-review__status-summary");
    const statusSummaryBounds = statusSummary?.getBoundingClientRect();
    const statusText = planReviewPanel.element.querySelector(".nami-plan-review__status");
    const statusTextBounds = statusText.getBoundingClientRect();
    const statusDetailsSameRow = statusSummaryBounds !== undefined
      && statusSummaryBounds.width > 0 && statusSummaryBounds.height > 0
      && disclosureBounds.left >= statusSummaryBounds.right - 1
      && statusTextBounds.width > 0 && statusTextBounds.height > 0
      && statusTextBounds.top >= statusSummaryBounds.bottom - 1
      && statusTextBounds.left === statusSummaryBounds.left
      && disclosureBounds.left >= statusTextBounds.right - 1
      && disclosureBounds.top >= statusSummaryBounds.top - 1
      && disclosureBounds.bottom <= statusTextBounds.bottom + 1
      && planReviewPanel.element.querySelector(".nami-plan-review__execution-alert") === null;
    const tableState = {
      offset: renderedGalleryTask.review.review.window.offset,
      scrollTop: viewport.scrollTop,
    };
    let collapseFocusRestored = true;
    let tableStatePreserved = true;
    if (expanded && populated) {
      detailRegion.focus();
      toggle.click();
      await new Promise((resolve) => requestAnimationFrame(resolve));
      collapseFocusRestored = diagnostics.hidden && document.activeElement === toggle;
      tableStatePreserved = renderedGalleryTask.review.review.window.offset === tableState.offset
        && viewport.scrollTop === tableState.scrollTop;
      toggle.click();
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
    const header = planReviewPanel.element.querySelector(".nami-plan-review__plan");
    const centralWidths = () => [header, summary, table].map((node) =>
      Number(node.getBoundingClientRect().width.toFixed(3)));
    const activeWidths = centralWidths();
    toggle.click();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const oppositeWidths = centralWidths();
    toggle.click();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const scrollPositions = () => [globalDiagnostics, detailRegion, viewport, planReviewPanel.element]
      .map((node) => Number(node.scrollTop.toFixed(3)));
    const savedCardScrolls = [globalDiagnostics.scrollTop, detailRegion.scrollTop];
    globalDiagnostics.scrollTop = 0;
    detailRegion.scrollTop = 0;
    const cardScrollPositions = [scrollPositions()];
    globalDiagnostics.scrollTop = globalDiagnostics.scrollHeight;
    cardScrollPositions.push(scrollPositions());
    detailRegion.scrollTop = detailRegion.scrollHeight;
    cardScrollPositions.push(scrollPositions());
    globalDiagnostics.scrollTop = savedCardScrolls[0];
    detailRegion.scrollTop = savedCardScrolls[1];
    const railWidth = galleryRail.element.getBoundingClientRect().width;
    if (diagnosticDefaultRailWidth === null) diagnosticDefaultRailWidth = railWidth;
    const railAligned = [...galleryRail.element.querySelectorAll(".nami-task-rail__row")].every((row) => {
      const card = row.querySelector(".nami-task-card");
      const close = row.querySelector(".nami-task-rail__close");
      const bounds = row.getBoundingClientRect();
      const paths = [...card.querySelectorAll(".nami-labeled-path__value")];
      return Math.abs(card.getBoundingClientRect().width - bounds.width) <= 1
        && close.getBoundingClientRect().right <= bounds.right + 1
        && paths.length === 2 && Math.abs(paths[0].getBoundingClientRect().left
          - paths[1].getBoundingClientRect().left) <= 1
        && [...card.querySelectorAll(".nami-task-card__status, .nami-task-card__paths, .nami-task-card__progress")]
          .every((field) => Math.abs(card.getBoundingClientRect().right
            - field.getBoundingClientRect().right - 18) <= 1);
    });
    const layoutResult = {
      case: caseName,
      block_size: Number(rootBounds.height.toFixed(3)),
      expanded,
      populated,
      logical_rows: populated ? 1000 : 0,
      loaded_rows: renderedGalleryTask.review.review.window.rows.length,
      disclosure_matches: toggle.getAttribute("aria-expanded") === String(expanded),
      diagnostics_visible: diagnostics.hidden === !expanded,
      rows_overflow: !populated || viewport.scrollHeight > viewport.clientHeight,
      scroll_advanced: !populated || viewport.scrollTop > 0,
      window_requested: !populated || galleryWindowRequests.some((offset) => Number.isInteger(offset)),
      window_adopted: !populated || adoptedOffset > initialOffset,
      viewport_bounded: viewport.clientHeight < (populated ? 1000 * 24 : rootBounds.height),
      row_height: populated ? (rowBounds?.height ?? 0) : 24,
      header_aligned: Math.abs(tableHeader.clientWidth - table.querySelector(".nami-file-list__grid").clientWidth) <= 1
        && (!populated || [...tableHeader.children].every((cell, index) => Math.abs(
          cell.getBoundingClientRect().left - visibleRow.children[index].getBoundingClientRect().left,
        ) <= 1)),
      whole_row_reachable: wholeRowReachable,
      both_columns_reachable: !expanded || visibleColumns.length === 2,
      row_activation_reachable: rowActivationReachable,
      placeholder_present: placeholderPresent,
      detail_matches_focused_row: detailMatchesFocusedRow,
      title_action_aligned: titleActionAligned,
      status_details_same_row: statusDetailsSameRow,
      completion_local: statusSummary.textContent.includes(`${populated ? "Failed" : "Completed"} ${expectedLocalTime("2026-09-23T08:00:04+00:00")} · 4s elapsed`),
      details_rectangles: [header, summary, table, diagnostics, globalDiagnostics, detailRegion].map(rectangle),
      central_widths: expanded ? [oppositeWidths, activeWidths] : [activeWidths, oppositeWidths],
      card_scroll_positions: cardScrollPositions,
      rem_size: parseFloat(getComputedStyle(document.documentElement).fontSize),
      rail_widths: [diagnosticDefaultRailWidth, railWidth],
      rail_aligned: railAligned,
      header_scroll_observations: headerScrollObservations,
      global_content_rows: [issueRegion.clientHeight, issueRegion.scrollHeight,
        trashRegion.clientHeight, trashRegion.scrollHeight,
        issueRegion.getBoundingClientRect().bottom, trashRegion.getBoundingClientRect().top],
      collapse_focus_restored: collapseFocusRestored,
      table_state_preserved: tableStatePreserved,
      visible_count: visibleCount,
      root_fits: rootFits,
      table_usable: tableUsable,
      hidden_descendant_exempt: hiddenDescendantExempt,
      visible_collapsed_rejected: visibleCollapsedRejected,
      no_horizontal_control_clipping: noHorizontalControlClipping,
      cardinality_exact: cardinalityExact,
      issues_content_reachable: issuesContentReachable,
      trash_content_reachable: trashContentReachable,
      detail_content_reachable: detailContentReachable,
      issues_keyboard_reachable: issuesKeyboardReachable,
      trash_keyboard_reachable: trashKeyboardReachable,
      detail_keyboard_reachable: detailKeyboardReachable,
      readable_body: readableBody,
      disclosure_reachable: disclosureReachable,
      stale_facts_cleared: populated || (
        issueRegion.hidden && trashRegion.hidden && placeholderPresent
      ),
    };
    window.scrollTo(pageScroll.x, pageScroll.y);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return layoutResult;
  }

  async function inventoryPanelObservation() {
    const pageScroll = { x: window.scrollX, y: window.scrollY };
    const settled = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const specimen = globalThis.__namiGalleryInventory;
    const cases = ["verified", "unverified", "modified", "reappeared", "unsupported", "missing", "mismatched",
      "acknowledged", "reappeared-mismatch", "folder", "child", "notice", "partial", "overflow"];
    const rollup = specimen.summary.rollup;
    const rowAt = (index) => {
      const state = cases[index] ?? "verified";
      // Numeric IDs keep this gallery's independent appearance selectors stable.
      const row = { ...specimen.rows[index], node_id: String(index + 1),
        presence: ["unsupported", "missing"].includes(state) ? state : "present",
        verification_state: ["unsupported", "missing", "reappeared"].includes(state) ? "unverified" : state,
        reappeared: state === "reappeared",
        has_baseline: state !== "unverified",
        recorded_checksum: state === "unverified" ? null : specimen.rows[index].recorded_checksum };
      if (state === "acknowledged") Object.assign(row, {presence:"missing", verification_state:"unverified", acknowledged:true});
      if (state === "reappeared-mismatch") Object.assign(row, {verification_state:"mismatched", reappeared:true});
      if (["folder", "partial", "overflow"].includes(state)) Object.assign(row, {
        row_id:null, presence:null, verification_state:null, display:state, is_container:true,
        expanded:state === "folder", first_child_visible_index:state === "folder" ? 10 : null,
        rollup:{...rollup, size_partial:state === "partial", size_overflow:state === "overflow"}});
      if (state === "child") Object.assign(row, {display:"child.txt", depth:1, parent_visible_index:9, verification_state:"verified"});
      if (state === "notice") Object.assign(row, {row_id:null, presence:null, verification_state:null,
        display:"access_denied unreadable", selectable:false,
        warning:{code:"access_denied", detail:"Cannot read this item."}});
      return row;
    };
    const rows = specimen.rows.map((_row, index) => rowAt(index));
    const windowAt = (offset) => ({ ...specimen.window, offset, rows: rows.slice(offset, offset + 64) });
    const review = { summary: specimen.summary,
      window: windowAt(0), detail: null,
      pending: null, message: null, queuedSearchQuery: null, action: slot("review-action") };
    const inventoryTask = taskFixture({ taskId: specimen.summary.task_id, requestId: specimen.summary.request_id,
      sessionState: "completed", sessionReleased: true, taskKind: "inventory", inventoryReview: review });
    const requests = [];
    const panel = createInventoryReviewPanel({
      onWindow: async (_owner, offset) => { requests.push(offset); return {window:windowAt(offset), summary:review.summary}; },
      onDetail() {}, onViewChange() {}, onRefresh() {}, onReload() {}, onCheckOutcome() {}, onVisibility() {},
      onSelect() {}, onStart() {}, onControl() {},
    }, galleryDetailsState);
    const root = panel.element;
    root.dataset.gallerySection = "inventory_panel";
    root.style.gridColumn = "1 / -1";
    root.style.inlineSize = "1000px";
    root.style.blockSize = "640px";
    app.append(root);
    panel.render(inventoryTask);
    await settled();
    const statusLine = root.querySelector(".nami-plan-review__status");
    const statusCard = root.querySelector(".nami-plan-review__summary");
    const statusEvidence = { single_line: statusCard.querySelectorAll(".nami-plan-review__status").length === 1 };
    const statusLayouts = [];
    // A second real Plan review, sized like Inventory, is the header reference.
    const setupReference = createPlanReviewPanel({ ...planReviewCallbacks, onWindow() {} }, galleryDetailsState);
    setupReference.element.style.gridColumn = "1 / -1";
    setupReference.element.style.blockSize = "640px";
    app.append(setupReference.element);
    setupReference.render(planReviewTask);
    const setupHeights = [];
    for (const width of [1000, 640]) {
      root.style.inlineSize = `${width}px`;
      setupReference.element.style.inlineSize = `${width}px`;
      await settled();
      setupHeights.push([root, setupReference.element].map((value) =>
        Number(value.querySelector(".nami-plan-review__plan").getBoundingClientRect().height.toFixed(3))));
      const itemFilter = root.querySelector('[data-action="filter-menu"]');
      const searchBounds = root.querySelector('.nami-plan-review__search').getBoundingClientRect();
      const filterBounds = itemFilter.getBoundingClientRect();
      if (itemFilter.children[3].textContent !== "300/300"
          || !(filterBounds.right <= searchBounds.left + 1 || filterBounds.bottom <= searchBounds.top + 1)) {
        throw new Error("Inventory Filter item count or Search separation is invalid");
      }
      const factsBounds = statusCard.querySelector('.nami-plan-review__status-summary').getBoundingClientRect();
      const statusBounds = statusLine.getBoundingClientRect();
      const toggleBounds = statusCard.querySelector('[data-action="inventory-details"]').getBoundingClientRect();
      statusLayouts.push(statusBounds.top >= factsBounds.bottom - 1
        && statusBounds.left === factsBounds.left
        && toggleBounds.left >= Math.max(statusBounds.right, factsBounds.right) - 1
        && statusCard.querySelectorAll('.nami-plan-review__status-meta > p').length === 2
        && statusCard.querySelector('[data-inventory-task-facts], [data-inventory-integrity-facts]') === null);
    }
    setupReference.dispose();
    setupReference.element.remove();
    root.style.inlineSize = "1000px";
    await settled();
    const track = root.querySelector(".nami-plan-review__progress");
    statusEvidence.two_detail_lines = statusLayouts.every(Boolean);
    panel.render(taskWith(inventoryTask, { sessionState: "active", sessionReleased: false, inventoryLoading: true }));
    await settled();
    statusEvidence.loading_same_line = root.querySelector(".nami-plan-review__status") === statusLine
      && statusLine.textContent.includes("Loading inventory view…")
      && statusCard.querySelectorAll(".nami-plan-review__status").length === 1;
    statusEvidence.active_animation = getComputedStyle(track.firstElementChild).animationName;
    statusEvidence.active_indeterminate = track.classList.contains("nami-progress--indeterminate");
    panel.render(inventoryTask);
    await settled();
    statusEvidence.terminal_animation = getComputedStyle(track.firstElementChild).animationName;
    statusEvidence.terminal_track_visible = track.getBoundingClientRect().height > 0;
    statusEvidence.track_height = Number(track.getBoundingClientRect().height.toFixed(3));
    // The bar's effective value, wherever the painter sets it.
    statusEvidence.terminal_value = getComputedStyle(track.firstElementChild).getPropertyValue("--nami-progress-value").trim();
    const headers = [...root.querySelectorAll(".nami-inventory-review__columns > div")];
    const viewport = root.querySelector(".nami-inventory-review__list");
    const widths = () => headers.map((value) => Number(value.getBoundingClientRect().width.toFixed(3)));
    const firstRow = () => viewport.querySelector(".nami-inventory-row");
    const observedAt = "2026-12-31T23:04:59.999999+00:00";
    review.detail = { row: rows[0], state: "current", response: { detail: specimen.detail } };
    panel.render(inventoryTask);
    const detailValue = (label) => [...root.querySelectorAll(".nami-plan-review__detail dt")]
      .find((term) => term.textContent === label).nextElementSibling.textContent;
    const timestamps = { modified: firstRow().querySelector(".nami-inventory-row__modified").textContent,
      subject: detailValue("Observed modified"), observed: detailValue("Last observed"),
      expected_modified: expectedLocalTime(1000), expected_observed: expectedLocalTime(observedAt) };
    review.detail = null;
    panel.render(inventoryTask);
    const rectangle = (value) => {
      const rect = value.getBoundingClientRect();
      return [rect.left, rect.top, rect.right, rect.bottom].map((number) => Number(number.toFixed(3)));
    };
    const firstWidths = widths();
    const rowWidths = [...firstRow().children].map((value) => Number(value.getBoundingClientRect().width.toFixed(3)));
    const headerPositions = headers.map(rectangle);
    const rowPositions = [...firstRow().children].map(rectangle);
    const unhighlightedPositions = [...firstRow().children].map(rectangle);
    firstRow().ariaSelected = "true";
    firstRow().dataset.highlighted = "true";
    const highlightedPositions = [...firstRow().children].map(rectangle);
    firstRow().ariaSelected = "false";
    firstRow().dataset.highlighted = "false";
    // The title strip's selector as the shell renders it for each review page;
    // its current option carries the accent underline.
    const { createViewSelector } = await import("/view_selector.js");
    const stripSelector = (task, shown) => {
      const selector = createViewSelector("Task function", () => {});
      selector.render(galleryTaskFunctions(task, shown));
      app.append(selector.element);
      return selector;
    };
    const planSelector = stripSelector(planReviewTask, "plan");
    const inventorySelector = stripSelector(inventoryTask, "verify");
    const accentedSelection = (segment) => {
      const checked = segment.ariaChecked;
      try {
        const selected = getComputedStyle(segment, "::after").backgroundColor;
        segment.ariaChecked = "false";
        const unselected = getComputedStyle(segment, "::after").backgroundColor;
        return selected !== unselected;
      } finally {
        segment.ariaChecked = checked;
      }
    };
    const selectorOption = (selector, action) => selector.element.querySelector(`[data-action="${action}"]`);
    const selectedState = {
      stable_columns: JSON.stringify(unhighlightedPositions) === JSON.stringify(highlightedPositions),
      plan_accent: accentedSelection(selectorOption(planSelector, "pane-plan")),
      inventory_accent: accentedSelection(selectorOption(inventorySelector, "pane-verify")),
      plan_interactive: selectorOption(planSelector, "pane-plan").ariaDisabled !== "true",
      inventory_interactive: selectorOption(inventorySelector, "pane-verify").ariaDisabled !== "true",
    };
    for (const selector of [planSelector, inventorySelector]) selector.element.remove();
    const toolbarControls = [...root.querySelector('.nami-plan-review__actions').querySelectorAll('button')]
      .filter(control => control.closest('[hidden]') === null);
    const toolbarEvidence = {
      order: toolbarControls.map(control => control.dataset.action),
      labels: toolbarControls.map(control => control.textContent),
      names: toolbarControls.map(control => control.ariaLabel || control.textContent),
      primary: toolbarControls.map(control => control.classList.contains('nami-button--primary')),
      rectangles: toolbarControls.map(rectangle),
      selected_refresh_absent: root.querySelector('[data-action="inventory-refresh-selected"]') === null,
      refresh_glyph: getComputedStyle(root.querySelector('[data-action="inventory-refresh"] .nami-icon')).maskImage,
    };
    const statusRectangles = [".nami-plan-review__status-title", ".nami-plan-review__actions > .nami-inventory-review__actions",
      ".nami-plan-review__status-summary", ".nami-plan-review__status", '[data-action="inventory-details"]']
      .map((selector) => rectangle(root.querySelector(selector)));
    const body = root.querySelector(".nami-inventory-review__rows");
    const scrollOwners = { outer_x: getComputedStyle(viewport).overflowX,
      outer_y: getComputedStyle(viewport).overflowY,
      header_position: getComputedStyle(headers[0].parentElement).position,
      body_x: getComputedStyle(body).overflowX, body_y: getComputedStyle(body).overflowY };
    // A fresh list marks no row until focus (M2-B5): focus it to observe the active row.
    body.focus({preventScroll:true});
    await settled();
    const labels = cases.map((name, index) => {
      const state = viewport.querySelector(`[data-node-id="${index + 1}"] .nami-file-state-label`);
      const style = getComputedStyle(state);
      return { case: name, text: state.textContent, foreground: style.color, background: style.backgroundColor,
        height: Number(state.getBoundingClientRect().height.toFixed(3)) };
    });
    const styleValues = value => {
      const style = getComputedStyle(value);
      return [style.fontFamily, style.fontSize, style.fontWeight, style.lineHeight, style.color];
    };
    const specimenRow = name => integritySpecimen.body.querySelector(`[data-gallery-case="${name}"]`);
    const itemRow = index => viewport.querySelector(`[data-node-id="${index + 1}"]`);
    const pairedStyle = (value, reference) => [styleValues(value), styleValues(reference)];
    const activeRow = viewport.querySelector('[data-active="true"]');
    const appearance = {
      typography: {
        header:pairedStyle(headers[1], planSpecimen.header.children[1]),
        name:pairedStyle(itemRow(2).querySelector('.nami-file-row__name'), specimenRow('baselined').querySelector('.nami-file-row__name')),
        folder:pairedStyle(itemRow(9).querySelector('.nami-file-row__name'), specimenRow('folder').querySelector('.nami-file-row__name')),
        presence:pairedStyle(itemRow(2).querySelector('.nami-file-state-label'), specimenRow('modified').querySelector('.nami-file-state-label')),
        checksum:pairedStyle(itemRow(2).querySelector('.nami-inventory-row__checksum'), specimenRow('baselined').querySelector('.nami-integrity-row__checksum')),
        size:pairedStyle(itemRow(2).querySelector('.nami-file-row__size'), planSpecimen.rows()[0].querySelector('.nami-file-row__size')),
        modified:pairedStyle(itemRow(2).querySelector('.nami-inventory-row__modified'), planSpecimen.rows()[0].querySelector('.nami-plan-row__modified')),
        notes:pairedStyle(itemRow(2).querySelector('.nami-file-row__notes'), planSpecimen.rows()[0].querySelector('.nami-file-row__notes')),
      },
      zebra:[getComputedStyle(itemRow(1)).backgroundColor, getComputedStyle(itemRow(2)).backgroundColor],
      reference_zebra:[getComputedStyle(specimenRow('verified')).backgroundColor, getComputedStyle(specimenRow('folder')).backgroundColor],
      transparent_cells:[...itemRow(2).children].every(cell => transparentColor(getComputedStyle(cell).backgroundColor)),
      checkboxes:[...root.querySelectorAll('input[type="checkbox"]')].map(value => ({disabled:value.disabled,
        checked:value.checked, mixed:value.indeterminate, width:value.getBoundingClientRect().width,
        height:value.getBoundingClientRect().height, background:getComputedStyle(value).backgroundColor,
        border:getComputedStyle(value).borderColor})),
      reference_checkbox:[getComputedStyle(specimenRow('unsupported').querySelector('.nami-checkbox')).backgroundColor,
        getComputedStyle(specimenRow('unsupported').querySelector('.nami-checkbox')).borderColor],
      active_colors:[getComputedStyle(activeRow.querySelector('.nami-tree-row__label')).color,
        getComputedStyle(activeRow).backgroundColor],
      active_node_id:activeRow.dataset.nodeId,
      active_text_colors:['.nami-tree-row__label', '.nami-file-state-label', '.nami-inventory-row__checksum',
        '.nami-file-row__size', '.nami-inventory-row__modified', '.nami-file-row__notes']
        .map(selector => getComputedStyle(activeRow.querySelector(selector)).color),
      notes:cases.map((_name, index) => itemRow(index).querySelector('.nami-file-row__notes').textContent),
      name_indent:[9,10].map(index => parseFloat(getComputedStyle(itemRow(index).querySelector('.nami-file-row__name')).paddingLeft)),
    };
    const inventoryFolder = itemRow(9);
    const planFolder = planSpecimen.body.querySelector('[data-folder="true"]');
    const planDisclosure = planFolder.querySelector('.nami-file-row__disclosure');
    const savedPlanExpanded = planFolder.ariaExpanded;
    appearance.chevrons = [];
    function chevronGeometry(disclosure) {
      const chevron = disclosure.querySelector('.nami-file-row__chevron');
      const matrix = value => getComputedStyle(value).transform === 'none'
        ? new DOMMatrixReadOnly() : new DOMMatrixReadOnly(getComputedStyle(value).transform);
      const transform = matrix(disclosure).multiply(matrix(chevron));
      const style = getComputedStyle(chevron);
      return [transform.a, transform.b, transform.c, transform.d,
        parseFloat(style.width), parseFloat(style.borderInlineEndWidth)];
    }
    for (const expanded of [false, true]) {
      inventoryFolder.ariaExpanded = String(expanded);
      planFolder.ariaExpanded = String(expanded);
      await settled();
      appearance.chevrons.push([
        ...chevronGeometry(inventoryFolder.querySelector('.nami-tree-row__disclosure')),
        ...chevronGeometry(planDisclosure),
      ]);
    }
    inventoryFolder.ariaExpanded = 'true';
    planFolder.ariaExpanded = savedPlanExpanded;
    itemRow(3).click();
    await settled();
    const filledActiveRow = viewport.querySelector('[data-active="true"]');
    const filledActiveLabel = filledActiveRow.querySelector('.nami-file-state-label');
    appearance.active_filled_presence = {node_id:filledActiveRow.dataset.nodeId,
      colors:[getComputedStyle(filledActiveLabel).color, getComputedStyle(filledActiveLabel).backgroundColor]};
    activeRow.click();
    await settled();
    const checksumCell = firstRow().querySelector(".nami-inventory-row__checksum");
    const checksumEvidence = { text: checksumCell.textContent, title: checksumCell.title,
      absent: viewport.querySelector('[data-node-id="2"] .nami-inventory-row__checksum').textContent };
    root.style.inlineSize = "1200px";
    await settled();
    const grownWidths = widths();
    const handle = headers[1].querySelector("[role=separator]");
    handle.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    await settled();
    const manualBefore = widths();
    handle.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    await settled();
    const manualAfter = widths();
    handle.dispatchEvent(new KeyboardEvent("keydown", { key:"ArrowLeft", bubbles:true }));
    await settled();
    const pointerBefore = widths();
    const sizeHandle = headers[4].querySelector('[role=separator]');
    sizeHandle.dispatchEvent(new PointerEvent('pointerdown', {clientX:200, bubbles:true}));
    window.dispatchEvent(new PointerEvent('pointermove', {clientX:208}));
    window.dispatchEvent(new PointerEvent('pointerup', {clientX:208}));
    await settled();
    const pointerAfter = widths();
    handle.dispatchEvent(new KeyboardEvent('keydown', {key:'ArrowRight', bubbles:true}));
    await settled();
    const notesMinimum = widths();
    sizeHandle.dispatchEvent(new KeyboardEvent('keydown', {key:'ArrowRight', bubbles:true}));
    await settled();
    const clampedWidths = widths();
    root.style.inlineSize = '640px';
    await settled();
    const listElement = root.querySelector('.nami-inventory-review__list');
    const overflow = {client_width:listElement.clientWidth, scroll_width:listElement.scrollWidth,
      widths:widths(), edges_aligned:headers.every((value,index) => {
        const cell = firstRow().children[index];
        return Math.abs(value.getBoundingClientRect().left - cell.getBoundingClientRect().left) <= 1
          && Math.abs(value.getBoundingClientRect().right - cell.getBoundingClientRect().right) <= 1;
      })};
    listElement.scrollLeft = listElement.scrollWidth;
    await settled();
    overflow.last_header_right = headers.at(-1).getBoundingClientRect().right;
    overflow.last_row_right = firstRow().lastElementChild.getBoundingClientRect().right;
    overflow.viewport_right = listElement.getBoundingClientRect().right;
    listElement.scrollLeft = 0;
    root.style.inlineSize = '1200px';
    await settled();
    const resizing = {pointer_before:pointerBefore, pointer_after:pointerAfter,
      notes_minimum:notesMinimum, clamped_widths:clampedWidths, overflow};
    const diagnostics = root.querySelector(".nami-inventory-review__diagnostics");
    const initiallyHidden = diagnostics.hidden;
    const toggle = root.querySelector('[data-action="inventory-details"]');
    toggle.click();
    await settled();
    const rootBounds = root.getBoundingClientRect();
    const detailsBounds = diagnostics.getBoundingClientRect();
    const global = diagnostics.querySelector(".nami-plan-review__global-diagnostics");
    const item = diagnostics.querySelector(".nami-plan-review__detail");
    const selection = window.getSelection();
    const selectedText = (node) => {
      selection.removeAllRanges();
      const range = document.createRange();
      range.selectNodeContents(node);
      selection.addRange(range);
      return selection.toString();
    };
    const placeholderPresent = item.textContent.includes("Highlight an item to see its details.");
    review.detail = {row:rows[0], state:"current", response:{detail:{...specimen.detail,
      row:{...specimen.detail.row, path:"LongCase\\" + "original-directory\\".repeat(12) + "evidence-0.txt"}}}};
    panel.render(inventoryTask);
    await settled();
    const detailTerm = (label) => [...item.querySelectorAll("dt")].find(term => term.textContent === label);
    let detailSpecimen = detailTerm("Path").nextElementSibling;
    const displayedPath = review.detail.response.detail.row.path;
    const digestValue = detailTerm("Checksum").nextElementSibling;
    if (![detailSpecimen, digestValue].every(value => getComputedStyle(value).gridColumn === "1 / -1"
      && value.scrollWidth <= value.clientWidth + 1)
        || !detailSpecimen.textContent.includes("LongCase\\original-directory")
        || digestValue.textContent !== specimen.detail.attestation.content.digest
        || getComputedStyle(item.querySelector("dl")).fontSize !== getComputedStyle(item.querySelector(".nami-plan-review__detail-status")).fontSize) {
      throw new Error("Inventory mixed details lost complete paths, hashes or shared body typography");
    }
    const columns = getComputedStyle(item.querySelector("dl")).gridTemplateColumns.split(" ").map(parseFloat);
    if (Math.abs(columns[1] / columns[0] - 1.5) > 0.02
        || !item.querySelector(".nami-detail-divider")) {
      throw new Error("Inventory detail groups lost divider or 1:1.5 columns");
    }
    const fileDetail = review.detail;
    review.detail = {row:{...rows[0], is_container:true, rollup:{...rows[0].rollup, missing:0, acknowledged:0}},
      state:"current", response:{detail:{...specimen.detail, row:{...specimen.detail.row, presence:"present"}}}};
    panel.render(inventoryTask);
    if (detailTerm("Observed size") || detailTerm("Checksum") || !detailTerm("Folder scope")
        || !item.querySelector(".nami-inventory-review__actions").hidden
        || !item.lastElementChild.hidden) throw new Error("Folder details expose file facts or orphaned advisory");
    review.detail = fileDetail;
    panel.render(inventoryTask);
    for (const state of ["missing", "unsupported", "mismatched", "error"]) {
      review.detail.response.detail.row = {...specimen.detail.row,
        presence:state === "missing" ? "missing" : "present", verification_state:state};
      panel.render(inventoryTask);
      const header = item.querySelector(".nami-plan-review__detail-status");
      const stateLabel = header.querySelector(".nami-file-state-label");
      if (getComputedStyle(stateLabel).backgroundColor === "rgba(0, 0, 0, 0)"
          || stateLabel.getBoundingClientRect().height < 16) {
        throw new Error("Inventory exceptional detail status lost its shared filled label");
      }
    }
    review.detail.response.detail.row = {...specimen.detail.row, path:displayedPath};
    panel.render(inventoryTask);
    detailSpecimen = detailTerm("Path").nextElementSibling;
    if (!item.contains(detailSpecimen)) throw new Error("copy witness lost its connected path value");
    const detailSelection = selectedText(detailSpecimen);
    let copySelection = null;
    const observeCopy = (event) => {
      copySelection = selection.toString();
      event.preventDefault(); // Exercise the copy event without replacing the user's clipboard.
    };
    document.addEventListener("copy", observeCopy, { once: true });
    document.dispatchEvent(new ClipboardEvent("copy", { bubbles: true, cancelable: true }));
    const input = root.querySelector('input[type="search"]');
    const previousInput = input.value;
    input.value = "editable path";
    input.focus();
    input.setSelectionRange(0, input.value.length);
    const inputSelectable = input.value.slice(input.selectionStart, input.selectionEnd) === "editable path"
      && getComputedStyle(input).userSelect === "text";
    input.value = previousInput;
    const textSelection = {
      card_labels_blocked: selectedText(root.querySelector(".nami-plan-review__status-title")) === "",
      detail_exact: detailSelection === detailSpecimen.textContent,
      copy_event_exact: copySelection === detailSpecimen.textContent,
      editable_input: inputSelectable,
      task_details_selectable: getComputedStyle(global).userSelect === "text",
    };
    selection.removeAllRanges();
    planReviewPanel.render(taskWith(planReviewTask, {review:{...planReviewTask.review.review,
      summary:{...planReviewTask.review.review.summary, highlight_focus_node_id:null}}}));
    const planToggle = planReviewPanel.element.querySelector('[data-action="toggle-execution-details"]');
    if (planToggle.ariaExpanded !== "true") throw new Error("Plan did not inherit Inventory disclosure");
    planToggle.click();
    panel.render(inventoryTask);
    if (toggle.ariaExpanded !== "false") throw new Error("manual Details close did not reach Inventory");
    toggle.click();
    review.detail = null;
    panel.render(inventoryTask);
    const detailEvidence = { initially_hidden: initiallyHidden, expanded: !diagnostics.hidden,
      root_height: rootBounds.height, column_height: detailsBounds.height,
      root_width: rootBounds.width, column_width: detailsBounds.width,
      card_rectangles: [global, item].map(rectangle),
      rem_size: parseFloat(getComputedStyle(document.documentElement).fontSize),
      global_overflow: getComputedStyle(global).overflowY, item_overflow: getComputedStyle(item).overflowY,
      placeholder: placeholderPresent && item.textContent.includes("Highlight an item to see its details."), text_selection: textSelection };
    item.focus();
    toggle.click();
    detailEvidence.focus_restored = document.activeElement === toggle && diagnostics.hidden;
    await settled();
    const workCallbacks = {onWindow:async () => null, onDetail() {}, onViewChange() {}, onRefresh() {},
      onReload() {}, onCheckOutcome() {}, onVisibility() {}, onSelect() {}, onStart() {}, onControl() {}};
    const setupCallbacks = Object.fromEntries(["onEdit", "onValidate", "onPick", "onRecent", "onRecentPair",
      "onRefreshRecents", "onMode", "onOption", "onAddFilter", "onRemoveFilter", "onMount", "onPlanAgainMount",
      "onStartPlan", "onStartInventory", "onAddPair", "onRemoveBatchRow", "onClearBatchResults", "onStartBatch",
      "onPlanAgain"].map(name => [name, () => {}]));
    const newWorkPanel = () => createWorkPanel(setupCallbacks,
      {...planReviewCallbacks, onWindow:async () => null}, document.createElement("section"), workCallbacks);
    const work = newWorkPanel();
    work.element.style.blockSize = "640px";
    app.append(work.element);
    work.render(planReviewTask, galleryView);
    const workToggle = (action) => work.element.querySelector(`[data-action="${action}"]`);
    if (workToggle("toggle-execution-details").ariaExpanded !== "false") throw new Error("new work panel starts open");
    workToggle("toggle-execution-details").click();
    work.render(inventoryTask, galleryView);
    if (workToggle("inventory-details").ariaExpanded !== "true") throw new Error("work panel did not share Plan disclosure");
    work.renderSettings();
    work.render(taskWith(inventoryTask, {taskId:"gallery-fresh-inventory", inventoryReview:{...review, detail:null}}), galleryView);
    if (workToggle("inventory-details").ariaExpanded !== "true"
        || work.element.querySelector(".nami-plan-review__detail-body").children.length !== 0) {
      throw new Error("new task lost disclosure or reused another task's item facts");
    }
    workToggle("inventory-details").click();
    work.render(planReviewTask, galleryView);
    if (workToggle("toggle-execution-details").ariaExpanded !== "false") throw new Error("manual close did not reach Plan");
    const restarted = newWorkPanel();
    app.append(restarted.element);
    restarted.render(inventoryTask, galleryView);
    if (restarted.element.querySelector('[data-action="inventory-details"]').ariaExpanded !== "false") {
      throw new Error("new app work panel retained prior disclosure");
    }
    for (const instance of [work, restarted]) { instance.render(null); instance.element.remove(); }
    const retainedWindow = review.window;
    const retainedFocus = document.activeElement;
    const liveTask = taskWith(inventoryTask, {sessionId:"gallery-integrity", sessionKind:"verify",
      sessionState:"active", sessionReleased:false,
      snapshot:{session_id:"gallery-integrity", session_state:"active", phase:"verify", terminal_result:null,
        presentation:{value:25, determinate:true, indeterminate:false, items_done:0, items_total:1}},
      progressPresentation:{itemPercent:25, activeItem:{item_type:"integrity",
        item_id:`${review.summary.location_id}:${rows[0].row_id}`}}});
    panel.render(liveTask);
    const liveRow = firstRow();
    const liveTree = root.querySelector('[role="tree"]');
    liveTree.focus({preventScroll:true});
    const liveActiveDescendant = liveTree.getAttribute("aria-activedescendant");
    liveTask.snapshot.progressPresentation = {...liveTask.snapshot.progressPresentation, itemPercent:60};
    panel.render(liveTask);
    await settled();
    const livePresence = liveRow.querySelector(".nami-integrity-row__presence");
    const inlineProgress = livePresence.querySelector('[role="progressbar"]');
    const inlineBar = inlineProgress.firstElementChild;
    inlineBar.style.transition = "none";
    const itemProgress = {value:inlineProgress.ariaValueNow,
      ratio:inlineBar.getBoundingClientRect().width / inlineProgress.getBoundingClientRect().width,
      height:inlineProgress.getBoundingClientRect().height,
      row_retained:firstRow() === liveRow, focus_retained:document.activeElement === liveTree
        && liveTree.getAttribute("aria-activedescendant") === liveActiveDescendant,
      notes_clear:!liveRow.querySelector('.nami-file-row__notes').textContent};
    review.window = {...review.window, integrity:{location_id:review.summary.location_id,
      session_id:liveTask.snapshot.sessionId, mode:"verify", revision:1, complete:true, gap:false, outcome:"completed",
      items:[{row_id:rows[0].row_id, result:"verified", reason:null, recording:"ok",
        record_disposition:null, detail_omitted_count:0}]}};
    panel.render(liveTask);
    itemProgress.result_in_presence = firstRow().querySelector('.nami-integrity-row__presence').textContent === "Verified"
      && !firstRow().querySelector('[role="progressbar"]');
    review.window = retainedWindow;
    panel.render(inventoryTask);
    retainedFocus?.focus({preventScroll:true});
    await settled();
    const viewportHeight = viewport.clientHeight;
    viewport.scrollTop = 250 * 24;
    viewport.dispatchEvent(new Event("scroll"));
    await settled();
    await settled();
    const adoptedOffset = review.window.offset;
    const evidence = { headers: headers.map((value) => value.textContent), checkbox_count: root.querySelectorAll('input[type="checkbox"]').length,
      appearance, resizing, timestamps, switcher: [...inventorySelector.element.querySelectorAll(".nami-selector-bar__item")].map((value) => ({ text: value.textContent,
        selected: value.ariaChecked, disabled: value.ariaDisabled === "true" })), labels, checksum: checksumEvidence,
      first_widths: firstWidths, row_widths: rowWidths, grown_widths: grownWidths,
      header_positions: headerPositions, row_positions: rowPositions, selected_state: selectedState, item_progress: itemProgress,
      reload_actions_top: [root.querySelector('[data-action="inventory-reload"]'),
        planReviewPanel.element.querySelector('[data-action="plan-reload"]')]
        .map(control => control.closest('.nami-plan-review__actions') !== null),
      status_rectangles: statusRectangles, toolbar: toolbarEvidence, setup_heights: setupHeights, status: statusEvidence, scroll_owners: scrollOwners,
      manual_before: manualBefore, manual_after: manualAfter, details: detailEvidence,
      refresh_on_status: root.querySelector('[data-action="inventory-refresh"]').closest(".nami-plan-review__summary") !== null,
      root_fits: root.scrollHeight <= root.clientHeight + 1,
      viewport_height: viewportHeight, viewport_scroll_height: viewport.scrollHeight,
      adopted_offset: adoptedOffset, window_requests: requests.slice(),
      row_height: firstRow().getBoundingClientRect().height };
    viewport.scrollTop = viewport.scrollHeight;
    viewport.dispatchEvent(new Event("scroll"));
    await settled();
    await settled();
    const tailRow = body.querySelectorAll("[data-node-id]").item(body.querySelectorAll("[data-node-id]").length - 1);
    const tailHeader = headers[0].parentElement;
    evidence.tail_geometry = { header: rectangle(tailHeader), row: rectangle(tailRow),
      viewport: rectangle(viewport), client_height: viewport.clientHeight,
      scroll_top: viewport.scrollTop,
      columns_aligned: headers.every((value, index) => Math.abs(value.getBoundingClientRect().left
        - tailRow.children[index].getBoundingClientRect().left) < 1) };
    panel.dispose();
    root.remove();
    window.scrollTo(pageScroll.x, pageScroll.y);
    await settled();
    return evidence;
  }
  galleryMeasurementStep = "inventory_panel";
  const inventoryPanelEvidence = await inventoryPanelObservation();
  const diagnosticLayoutEvidence = [];
  // These Plan-pane block sizes model the available area at default and supported-minimum
  // windows; they do not set a product viewport or restore the retired file-list width.
  const minimumDiagnosticBlockSize = 480;
  const defaultDiagnosticBlockSize = minimumDiagnosticBlockSize + 160;
  // The native minimum fixture height is separate from the retired file-list width guard.
  const minimumNativeWindowHeight = minimumDiagnosticBlockSize + 160;
  galleryMeasurementStep = "diagnostic_default_folded_empty";
  diagnosticLayoutEvidence.push(
    await diagnosticLayout("default-folded-empty", defaultDiagnosticBlockSize, false, false),
  );
  galleryMeasurementStep = "diagnostic_default_folded_populated";
  diagnosticLayoutEvidence.push(
    await diagnosticLayout("default-folded-populated", defaultDiagnosticBlockSize, false, true),
  );
  galleryMeasurementStep = "diagnostic_default_expanded_empty";
  diagnosticLayoutEvidence.push(
    await diagnosticLayout("default-expanded-empty", defaultDiagnosticBlockSize, true, false),
  );
  galleryMeasurementStep = "diagnostic_default_expanded_populated";
  diagnosticLayoutEvidence.push(
    await diagnosticLayout("default-expanded-populated", defaultDiagnosticBlockSize, true, true),
  );
  function assertLinkedVerifyToolbar() {
    const filter = planReviewPanel.element.querySelector('[data-action="filter-menu"]');
    const search = planReviewPanel.element.querySelector(".nami-plan-review__search");
    const planSearch = search.getBoundingClientRect();
    planReviewPanel.render(taskWith(renderedGalleryTask, { workPane: "verify", sessionReleased: false,
      sessionState: "active", linkedVerificationStarted: true }));
    const verifySearch = search.getBoundingClientRect();
    if (!filter.checkVisibility() || filter.ariaDisabled !== "true" || verifySearch.width <= 0
        || Math.abs(verifySearch.width - planSearch.width) > 1
        || Math.abs(verifySearch.right - planSearch.right) > 1) {
      throw new Error("Linked Verify must keep disabled Filters and preserve the Plan Search position");
    }
    planReviewPanel.render(renderedGalleryTask);
  }
  const defaultWindowSize = {
    outer_width: window.outerWidth,
    outer_height: window.outerHeight,
  };
  const nativeDefault = await dispatchInteractive(
    "test_report",
    Object.freeze({ phase: "diagnostic_status" }),
    validNativeFailureSnapshot,
  );
  let minimumWindowEvidence = null;
  assertLinkedVerifyToolbar();
  planReviewPanel.element.style.blockSize = "480px";
  planReviewPanel.render(planReviewTask);
  galleryStage = "control_matrix";
  const controlsSection = document.createElement("section");
  controlsSection.className = "nami-card";
  controlsSection.dataset.gallerySection = "controls";
  controlsSection.style.gridColumn = "1 / -1";
  const controlsTitle = document.createElement("h2");
  renderText(controlsTitle, "Control states");
  controlsSection.append(controlsTitle);
  app.append(controlsSection);
  for (const definition of CONTROL_CASES) {
    const group = document.createElement("div");
    specimenGrid(group, definition.key === "context_menu" ? 13 : 11);
    group.style.marginBlockEnd = "var(--space-4)";
    controlsSection.append(group);
    for (const state of CONTROL_STATES) {
      const { root, target } = controlElement(definition, state.key);
      const element = target;
      element.id = `gallery-control-${definition.key}-${state.key}`;
      const specimen = document.createElement("div");
      specimen.dataset.gallerySpecimen = `${definition.key}-${state.key}`;
      specimen.style.display = "grid";
      specimen.style.gridTemplateColumns = "minmax(0, 1fr)";
      specimen.style.alignContent = "start";
      specimen.style.gap = "var(--space-2)";
      const label = document.createElement("span");
      label.style.color = "var(--color-neutral-foreground-secondary)";
      label.style.minBlockSize = "2lh";
      renderText(label, `${definition.key.replaceAll("_", " ")} — ${state.key}`);
      specimen.append(label, root);
      group.append(specimen);
    }
  }
  const mixedCheckbox = document.createElement("input");
  mixedCheckbox.className = "nami-checkbox";
  mixedCheckbox.type = "checkbox";
  mixedCheckbox.indeterminate = true;
  mixedCheckbox.setAttribute("aria-checked", "mixed");
  mixedCheckbox.setAttribute("aria-label", "Mixed tri-state specimen");
  controlsSection.append(mixedCheckbox);
  const uncheckedCheckbox = document.createElement("input");
  uncheckedCheckbox.className = "nami-checkbox";
  uncheckedCheckbox.type = "checkbox";
  uncheckedCheckbox.setAttribute("aria-label", "Unchecked checkbox specimen");
  controlsSection.append(uncheckedCheckbox);
  const checkedCheckbox = document.createElement("input");
  checkedCheckbox.className = "nami-checkbox";
  checkedCheckbox.type = "checkbox";
  checkedCheckbox.checked = true;
  checkedCheckbox.setAttribute("aria-label", "Checked checkbox specimen");
  controlsSection.append(checkedCheckbox);

  const hdrIsolation = document.createElement("section");
  hdrIsolation.className = "nami-card";
  hdrIsolation.dataset.gallerySection = "hdr_flyout_isolation";
  specimenGrid(hdrIsolation, 16);
  const hdrHeading = document.createElement("h2");
  hdrHeading.style.gridColumn = "1 / -1";
  renderText(hdrHeading, "HDR flyout isolation");
  hdrIsolation.append(hdrHeading);
  for (const [labelText, isolate] of [
    ["Normal translucent surface with shadow", "normal"],
    ["Translucent surface without shadow", "shadowless"],
    ["Opaque surface with shadow", "opaque"],
  ]) {
    const surface = document.createElement("div");
    surface.className = "nami-menu";
    surface.dataset.galleryHdrIsolate = isolate;
    if (isolate === "shadowless") {
      surface.style.boxShadow = "none";
    } else {
      surface.style.boxShadow = "var(--elevation-8)";
      if (isolate === "opaque") {
        surface.style.background = "var(--color-flyout-background-solid)";
      }
    }
    const item = document.createElement("button");
    item.className = "nami-menu__item";
    item.type = "button";
    renderText(item, labelText);
    surface.append(item);
    hdrIsolation.append(surface);
  }
  controlsSection.append(hdrIsolation);

  const ordinaryThemeOption = document.querySelector("#theme-option-system");
  const pressedThemeOptionSource = document.querySelector(
    `#theme-option-${alternateTheme}`,
  );
  if (
    !(ordinaryThemeOption instanceof HTMLElement)
    || !(pressedThemeOptionSource instanceof HTMLElement)
  ) {
    throw new TypeError("production combobox option probes are unavailable");
  }
  const ordinaryOptionRestBackground = getComputedStyle(
    ordinaryThemeOption,
  ).backgroundColor;
  const optionStatePopup = document.createElement("div");
  optionStatePopup.className = "nami-combobox__popup";
  optionStatePopup.setAttribute("aria-hidden", "true");
  optionStatePopup.style.position = "fixed";
  optionStatePopup.style.insetInlineStart = "-10000px";
  optionStatePopup.style.insetBlockStart = "0";
  optionStatePopup.style.display = "grid";
  const hoveredThemeOption = ordinaryThemeOption.cloneNode(true);
  const pressedThemeOption = pressedThemeOptionSource.cloneNode(true);
  hoveredThemeOption.id = "gallery-theme-option-hover";
  pressedThemeOption.id = "gallery-theme-option-pressed";
  optionStatePopup.append(hoveredThemeOption, pressedThemeOption);
  document.body.append(optionStatePopup);

  // Each pseudo-state specimen is a real composed review surface showing Go
  // to current and the Autoscroll toggle while off; the ordinary twin is the same button
  // outside its floating surface.
  const { createReviewSurface } = await import("/review_surface.js");
  const navigationPreview = document.createElement("div");
  navigationPreview.setAttribute("aria-hidden", "true");
  navigationPreview.style.position = "fixed";
  navigationPreview.style.insetInlineEnd = "-10000px";
  const navigationSurfaces = ["rest", "hover", "pressed"].map((state) => {
    const surface = createReviewSurface({
      pageClass: "nami-plan-review", onTaskFunction() {},
      status: { actions: { pause: "pause", resume: "resume", cancel: "cancel", check: "retry-outcome", reload: "plan-reload" },
        onControl() {}, onOutcome() {} },
      detailsAction: "toggle-execution-details",
      toolbar: { filters: [], action: "plan", subject: "operation", searchLabel: "Search this plan",
        onSearch() {}, onFilters() {}, onNavigateCurrent() {}, fallbackFocus: document.createElement("div") },
      contentClass: "nami-plan-review__content",
    }, galleryDetailsState);
    surface.toolbar.render({ scope: `gallery-navigation-${state}`, owner: {}, query: "",
      admits: { search: true, filters: true, navigation: true }, selected: [], counts: {}, matched: 0, total: 0,
      follow: { hasTarget: true, eligible: true, enabled: false } });
    navigationPreview.append(surface.element);
    return [state, surface];
  });
  const navigationStates = {};
  for (const action of ["go-current-operation", "toggle-operation-follow"]) {
    navigationStates[action] = navigationSurfaces.map(([state, review]) => {
      const control = review.element.querySelector(`[data-action="${action}"]`);
      control.id = `gallery-navigation-${action}-${state}`;
      const ordinary = control.cloneNode(true);
      // The clone sits outside the review root whose rule hides [hidden] icons.
      for (const icon of ordinary.querySelectorAll(".nami-icon[hidden]")) icon.remove();
      ordinary.id = `gallery-navigation-${action}-${state}-ordinary`;
      navigationPreview.append(ordinary);
      return { state, control, surface: control.parentElement, ordinary };
    });
  }
  document.body.append(navigationPreview);
  for (const [action, states] of Object.entries(navigationStates)) {
    const expected = action === "go-current-operation"
      ? "nami-icon--navigation-location-target" : "nami-icon--location-arrow-filled";
    for (const { control, ordinary } of states) {
      if (shownGlyphs(control).join() !== expected || shownGlyphs(ordinary).join() !== expected) {
        throw new Error(`${action} must display only ${expected}: ${shownGlyphs(control)} / ${shownGlyphs(ordinary)}`);
      }
    }
  }

  const pseudoTargets = CONTROL_CASES.flatMap((definition) => [
    { selector: `#gallery-control-${definition.key}-hover`, classes: ["hover"] },
    { selector: `#gallery-control-${definition.key}-pressed`, classes: ["hover", "active"] },
    { selector: `#gallery-control-${definition.key}-focused`, classes: ["focus", "focus-visible"] },
  ]);
  pseudoTargets.push(
    ...Object.keys(navigationStates).flatMap((action) => [
      { selector: `#gallery-navigation-${action}-hover`, classes: ["hover"] },
      { selector: `#gallery-navigation-${action}-pressed`, classes: ["hover", "active"] },
      { selector: `#gallery-navigation-${action}-hover-ordinary`, classes: ["hover"] },
      { selector: `#gallery-navigation-${action}-pressed-ordinary`, classes: ["hover", "active"] },
    ]),
    { selector: "#gallery-move-pill-hover", classes: ["hover"] },
    { selector: "#gallery-move-pill-pressed", classes: ["hover", "active"] },
    { selector: "#gallery-move-pill-focused", classes: ["focus", "focus-visible"] },
    { selector: "#gallery-theme-option-hover", classes: ["hover"] },
    {
      selector: "#gallery-theme-option-pressed",
      classes: ["hover", "active"],
    },
  );
  galleryStage = "pseudo_states";
  galleryMeasurementStep = "pseudo_state_settlement";
  galleryFailureReason = "native_pseudo_pending";
  await dispatchInteractive(
    "test_report",
    Object.freeze({ phase: "prepare", targets: pseudoTargets }),
    validAccepted,
  );
  const pseudoDeadline = performance.now() + 5000;
  while (globalThis.__namiGalleryPseudoReady !== true) {
    if (performance.now() >= pseudoDeadline) {
      throw new Error("native pseudo-state preparation timed out");
    }
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  await new Promise((resolve) => setTimeout(resolve, PSEUDO_STATE_SETTLE_MS));

  galleryStage = "measurement";
  galleryMeasurementStep = "control_styles";
  galleryFailureReason = "control_invariant";
  const controlsSurfaceProbe = document.createElement("div");
  controlsSurfaceProbe.style.background = "var(--color-card-background-solid)";
  controlsSurfaceProbe.style.position = "fixed";
  controlsSurfaceProbe.style.visibility = "hidden";
  document.body.append(controlsSurfaceProbe);
  const controlsSurrounding = getComputedStyle(controlsSurfaceProbe).backgroundColor;
  controlsSurfaceProbe.remove();
  const controls = [];
  let nonessentialMax = 0;
  let indeterminateIterationCount = "";
  for (const definition of CONTROL_CASES) {
    for (const state of CONTROL_STATES) {
      const element = document.querySelector(`#gallery-control-${definition.key}-${state.key}`);
      if (!(element instanceof HTMLElement)) {
        throw new TypeError("gallery control specimen is unavailable");
      }
      const style = getComputedStyle(element);
      const thumbStyle = getComputedStyle(element, "::after");
      const thumbWidth = Number.parseFloat(thumbStyle.width);
      const thumbHeight = Number.parseFloat(thumbStyle.height);
      const thumbInlineStart = Number.parseFloat(thumbStyle.insetInlineStart);
      const thumbBlockStart = Number.parseFloat(thumbStyle.insetBlockStart);
      const borderInlineStart = Number.parseFloat(style.borderInlineStartWidth);
      const borderBlockStart = Number.parseFloat(style.borderBlockStartWidth);
      const transform = thumbStyle.transform === "none"
        ? new DOMMatrixReadOnly()
        : new DOMMatrixReadOnly(thumbStyle.transform);
      const controlWidth = Number.parseFloat(style.width);
      const motionTarget = definition.key.startsWith("progress_")
        ? element.querySelector(".nami-progress__bar") || element
        : element;
      const motionStyle = getComputedStyle(motionTarget);
      const root = ["context_menu", "segmented_control"].includes(definition.key)
        ? element.parentElement
        : element;
      const rootStyle = root instanceof HTMLElement ? getComputedStyle(root) : style;
      nonessentialMax = Math.max(
        nonessentialMax,
        durationMilliseconds(motionStyle.transitionDuration),
        durationMilliseconds(motionStyle.animationDuration),
      );
      if (definition.key === "progress_indeterminate") {
        indeterminateIterationCount = motionStyle.animationIterationCount;
      }
      const outlineVisible = style.outlineStyle !== "none" &&
        parseFloat(style.outlineWidth) > 0;
      controls.push({
        control: definition.key,
        state: state.key,
        label: `${definition.key.replaceAll("_", " ")} — ${state.key}`,
        foreground: style.color,
        background: style.backgroundColor,
        background_image: style.backgroundImage,
        fill_background: motionStyle.backgroundColor,
        border: style.borderColor,
        border_width: style.borderWidth,
        border_style: style.borderStyle,
        border_block_start: style.borderBlockStartColor,
        border_block_end: style.borderBlockEndColor,
        border_block_start_width: style.borderBlockStartWidth,
        border_block_end_width: style.borderBlockEndWidth,
        root_border: rootStyle.borderColor,
        root_border_width: rootStyle.borderWidth,
        root_border_style: rootStyle.borderStyle,
        root_background: rootStyle.backgroundColor,
        boundary: outlineVisible ? style.outlineColor : style.borderColor,
        outline_width: style.outlineWidth,
        outline_color: style.outlineColor,
        outline_style: style.outlineStyle,
        box_shadow: style.boxShadow,
        surrounding: controlsSurrounding,
        visual_filter: style.filter,
        opacity: style.opacity,
        transform: style.transform,
        transition_duration: motionStyle.transitionDuration,
        animation_duration: motionStyle.animationDuration,
        animation_name: motionStyle.animationName,
        control_width: style.width,
        control_height: style.height,
        thumb_background: thumbStyle.backgroundColor,
        thumb_width: thumbStyle.width,
        thumb_height: thumbStyle.height,
        thumb_inset_block_start: thumbStyle.insetBlockStart,
        thumb_inset_inline_start: thumbStyle.insetInlineStart,
        thumb_transform: thumbStyle.transform,
        thumb_center_block: String(borderBlockStart + thumbBlockStart + transform.m42 + (thumbHeight / 2)),
        thumb_edge_start: String(borderInlineStart + thumbInlineStart),
        thumb_edge_end: String(controlWidth - borderInlineStart - thumbInlineStart - thumbWidth),
      });
    }
  }

  const lifecycleProgress = lifecycleProgressSpecimens.map(({
    definition,
    progress,
    bar,
    motionBar,
  }) => {
    const progressStyle = getComputedStyle(progress);
    const barStyle = getComputedStyle(bar);
    const motionStyle = getComputedStyle(motionBar);
    const motionFrozen = motionStyle.animationName === "none"
      || motionStyle.animationPlayState === "paused"
      || durationMilliseconds(motionStyle.animationDuration) === 0;
    return {
      case: definition.key,
      lifecycle: definition.lifecycle,
      hue: definition.hue,
      expected_frozen: definition.frozen,
      motion_frozen: motionFrozen,
      track_background: progressStyle.backgroundColor,
      fill_background: barStyle.backgroundColor,
      animation_name: motionStyle.animationName,
      animation_duration: motionStyle.animationDuration,
      animation_iteration_count: motionStyle.animationIterationCount,
      animation_play_state: motionStyle.animationPlayState,
    };
  });

  const planSectionStyle = getComputedStyle(planSection);
  const planSectionContentWidth = planSection.clientWidth
    - parseFloat(planSectionStyle.paddingLeft)
    - parseFloat(planSectionStyle.paddingRight);
  const galleryUsesWorkArea = planSectionStyle.gridArea === "work";
  function toneAndKey(cell) {
    const semantic = cell.matches(
      "[data-intent], [data-integrity], [data-lifecycle]",
    )
      ? cell
      : cell.querySelector(
        "[data-intent], [data-integrity], [data-lifecycle]",
      );
    if (!(semantic instanceof HTMLElement)) {
      return ["", ""];
    }
    if (semantic.dataset.intent !== undefined) {
      return ["intent", semantic.dataset.intent];
    }
    if (semantic.dataset.integrity !== undefined) {
      return ["integrity", semantic.dataset.integrity];
    }
    if (semantic.dataset.lifecycle !== undefined) {
      return ["lifecycle", semantic.dataset.lifecycle];
    }
    return ["", ""];
  }

  function collectFileListEvidence(specimen, definitions) {
    galleryMeasurementStep = "file_list_specimen";
    galleryFailureReason = "file_list_invariant";
    const {
      list,
      grid,
      header,
      body,
      masterCheckbox,
    } = specimen;
    const rootFontSize = parseFloat(
      getComputedStyle(document.documentElement).fontSize,
    );
    const fillsWorkArea = Math.abs(
      list.getBoundingClientRect().width - planSectionContentWidth,
    ) < 0.5;
    galleryMeasurementStep = "hierarchy_selection";
    galleryFailureReason = "hierarchy_invariant";
    const folderRow = () => body.querySelector(':scope > [data-folder="true"]');
    const childRows = () => [...body.querySelectorAll(":scope > [data-gallery-parent]")];
    const shownChildren = childRows().map((row) => row.dataset.galleryCase).join();
    const folderDisclosure = folderRow()?.querySelector(".nami-file-row__disclosure");
    if (!(folderDisclosure instanceof HTMLElement) || childRows().length < 2) {
      throw new TypeError("gallery hierarchy specimen is unavailable");
    }
    // The tree's disclosure asks the gallery's stand-in server to fold the
    // folder, and the recommitted window leaves its children out.
    folderDisclosure.click();
    const collapseHidesChildren = childRows().length === 0
      && folderRow()?.getAttribute("aria-expanded") === "false";
    folderRow().querySelector(".nami-file-row__disclosure").click();
    const collapseRestoresChildren = childRows().map((row) => row.dataset.galleryCase).join() === shownChildren
      && folderRow()?.getAttribute("aria-expanded") === "true";
    // The disclosure click made the folder row active; start again from the
    // first paint, which has no active row.
    specimen.reset();
    const folderCheckbox = body.querySelector(
      '[data-folder="true"] .nami-checkbox',
    );
    const childCheckboxes = childRows().map((row) =>
      row.querySelector(".nami-checkbox")
    );
    const uncheckedChild = childCheckboxes.find(
      (checkbox) => checkbox instanceof HTMLInputElement && !checkbox.checked,
    );
    if (
      !(folderCheckbox instanceof HTMLInputElement)
      || !(uncheckedChild instanceof HTMLInputElement)
    ) {
      throw new TypeError("gallery partial selection specimen is unavailable");
    }
    uncheckedChild.checked = true;
    uncheckedChild.dispatchEvent(new Event("change", { bubbles: true }));
    const childSelectionSelectsFolder = folderCheckbox.checked
      && !folderCheckbox.indeterminate
      && folderCheckbox.ariaChecked === "true";
    uncheckedChild.checked = false;
    uncheckedChild.dispatchEvent(new Event("change", { bubbles: true }));
    const childSelectionRestoresMixed = !folderCheckbox.checked
      && folderCheckbox.indeterminate
      && folderCheckbox.ariaChecked === "mixed";
    const rowCheckboxes = [...body.querySelectorAll(
      '.nami-checkbox[type="checkbox"]',
    )];
    const selectionSnapshot = rowCheckboxes.map((checkbox) => ({
      checked: checkbox.checked,
      indeterminate: checkbox.indeterminate,
      ariaChecked: checkbox.getAttribute("aria-checked"),
    }));
    galleryMeasurementStep = "master_selection";
    galleryFailureReason = "selection_invariant";
    const masterInitiallyMixed = !masterCheckbox.checked
      && masterCheckbox.indeterminate
      && masterCheckbox.ariaChecked === "mixed";
    masterCheckbox.checked = true;
    masterCheckbox.dispatchEvent(new Event("change", { bubbles: true }));
    const masterSelectsAll = rowCheckboxes.every(
      (checkbox) => checkbox.disabled || (checkbox.checked && !checkbox.indeterminate),
    ) && masterCheckbox.checked && !masterCheckbox.indeterminate;
    masterCheckbox.checked = false;
    masterCheckbox.dispatchEvent(new Event("change", { bubbles: true }));
    const masterDeselectsAll = rowCheckboxes.every(
      (checkbox) => checkbox.disabled || (!checkbox.checked && !checkbox.indeterminate),
    ) && !masterCheckbox.checked && !masterCheckbox.indeterminate;
    for (const [index, checkbox] of rowCheckboxes.entries()) {
      const snapshot = selectionSnapshot[index];
      checkbox.checked = snapshot.checked;
      checkbox.indeterminate = snapshot.indeterminate;
      if (snapshot.ariaChecked === null) {
        checkbox.removeAttribute("aria-checked");
      } else {
        checkbox.setAttribute("aria-checked", snapshot.ariaChecked);
      }
    }
    masterCheckbox.checked = false;
    masterCheckbox.indeterminate = true;
    masterCheckbox.ariaChecked = "mixed";
    const selectionResizer = header.querySelector(
      '.nami-file-list__column-resizer[data-column="selection"]',
    );
    const nameResizer = header.querySelector(
      '.nami-file-list__column-resizer[data-column="name"]',
    );
    if (
      !(selectionResizer instanceof HTMLElement)
      || !(nameResizer instanceof HTMLElement)
    ) {
      throw new TypeError("gallery column resize specimen is unavailable");
    }
    const geometry = () => {
      const cells = [...header.children];
      const bounds = cells.map((cell) => cell.getBoundingClientRect());
      const listBounds = list.getBoundingClientRect();
      return {
        widths: bounds.map((bound) => Number(bound.width.toFixed(3))),
        lefts: bounds.map((bound) => Number(bound.left.toFixed(3))),
        right: Number(bounds[bounds.length - 1].right.toFixed(3)),
        rightSpan: Number(
          (bounds[bounds.length - 1].right - listBounds.left).toFixed(3),
        ),
        gridWidth: Number(grid.getBoundingClientRect().width.toFixed(3)),
        listWidth: Number(listBounds.width.toFixed(3)),
      };
    };
    const columnsAlign = () => {
      const row = specimen.rows()[0];
      if (!(row instanceof HTMLElement)) return false;
      const headerLefts = [...header.children].map(
        (cell) => cell.getBoundingClientRect().left,
      );
      const bodyLefts = [...row.children].map(
        (cell) => cell.getBoundingClientRect().left,
      );
      return headerLefts.length === bodyLefts.length
        && headerLefts.every(
          (left, index) => Math.abs(left - bodyLefts[index]) <= 0.5,
        );
    };
    const initialLayoutFrozen = grid.dataset.columnsFrozen === "true";
    planSection.style.setProperty("inline-size", "70rem");
    const initialGeometry = geometry();
    const normalColumnsAlign = columnsAlign();
    nameResizer.dispatchEvent(new PointerEvent("pointerdown", {
      bubbles: true,
      clientX: 200,
    }));
    const frozenGeometry = geometry();
    galleryMeasurementStep = "column_resize";
    galleryFailureReason = "column_resize_invariant";
    const requestedPointerDelta = -Math.min(
      8,
      Math.max(0, frozenGeometry.widths[1] - rootFontSize * 12),
    );
    window.dispatchEvent(new PointerEvent("pointermove", {
      clientX: 200 + requestedPointerDelta,
    }));
    window.dispatchEvent(new PointerEvent("pointerup", {
      clientX: 200 + requestedPointerDelta,
    }));
    const pointerGeometry = geometry();
    const resizedColumnsAlign = columnsAlign();
    const resizeDelta = pointerGeometry.widths[1] - frozenGeometry.widths[1];
    const notesIndex = header.children.length - 1;
    const notesResizeDelta = pointerGeometry.widths[notesIndex]
      - frozenGeometry.widths[notesIndex];
    const columnResizeChangesWidth = Math.abs(resizeDelta) > 0.5;

    selectionResizer.dispatchEvent(new KeyboardEvent("keydown", {
      bubbles: true,
      key: "ArrowRight",
    }));
    const keyboardGeometry = geometry();
    const keyboardResizeDelta = keyboardGeometry.widths[0]
      - pointerGeometry.widths[0];
    const keyboardNotesDelta = keyboardGeometry.widths[notesIndex]
      - pointerGeometry.widths[notesIndex];

    const availableNameWidth = keyboardGeometry.widths[1] - rootFontSize * 12;
    const viewportResizeAmount = Math.min(32, Math.max(0, availableNameWidth / 2));
    list.style.setProperty(
      "inline-size",
      `${keyboardGeometry.listWidth - viewportResizeAmount}px`,
    );
    const viewportNarrowGeometry = geometry();
    const narrowColumnsAlign = columnsAlign();
    list.style.removeProperty("inline-size");
    const viewportRestoredGeometry = geometry();

    nameResizer.dispatchEvent(new PointerEvent("pointerdown", {
      bubbles: true,
      clientX: 200,
    }));
    window.dispatchEvent(new PointerEvent("pointermove", { clientX: 10200 }));
    window.dispatchEvent(new PointerEvent("pointerup", { clientX: 10200 }));
    const notesMinimumGeometry = geometry();

    nameResizer.dispatchEvent(new PointerEvent("pointerdown", {
      bubbles: true,
      clientX: 200,
    }));
    window.dispatchEvent(new PointerEvent("pointermove", { clientX: -9800 }));
    window.dispatchEvent(new PointerEvent("pointerup", { clientX: -9800 }));
    const nameMinimumGeometry = geometry();

    list.style.setProperty("inline-size", "36rem");
    const constrainedGeometry = geometry();
    const constrainedColumnsAlign = columnsAlign();
    const renderedRows = specimen.rows();
    galleryMeasurementStep = "file_rows";
    galleryFailureReason = "file_row_invariant";
    const rows = renderedRows.map((row, index) => {
      if (!(row instanceof HTMLElement)) {
        throw new TypeError("gallery file row is unavailable");
      }
      const definition = definitions[index];
      const cells = [...row.children];
      const checkbox = row.querySelector(".nami-checkbox");
      const name = row.querySelector('.nami-file-row__name');
      const size = row.querySelector('.nami-file-row__size');
      const primary = row.querySelector(".nami-integrity-row__presence, .nami-plan-row__intent");
      const secondary = row.querySelector(".nami-integrity-row__checksum, .nami-plan-row__checksum");
      const primaryLabel = primary?.querySelector(".nami-file-state-label");
      const inlineProgress = primary?.querySelector(".nami-progress--inline");
      const notes = row.querySelector('.nami-file-row__notes');
      if (
        definition === undefined
        || !(checkbox instanceof HTMLInputElement)
        || !(name instanceof HTMLElement)
        || !(size instanceof HTMLElement)
        || !(primary instanceof HTMLElement)
        || !(secondary instanceof HTMLElement)
        || !(
          primaryLabel instanceof HTMLElement
          || inlineProgress instanceof HTMLElement
        )
        || !(notes instanceof HTMLElement)
        || cells.length !== header.children.length
        || !cells.every((cell) => cell instanceof HTMLElement)
      ) {
        throw new TypeError("gallery file row structure is unavailable");
      }
      const [primaryTone, primaryKey] = toneAndKey(primary);
      const [secondaryTone, secondaryKey] = toneAndKey(secondary);
      const primaryVisual = inlineProgress instanceof HTMLElement
        ? inlineProgress
        : primaryLabel;
      const primaryStyle = getComputedStyle(
        inlineProgress instanceof HTMLElement ? primary : primaryVisual,
      );
      const primaryAliases = resolvedStateAliases(primary);
      const primaryColor = inlineProgress instanceof HTMLElement
        ? primaryAliases.foreground
        : primaryStyle.color;
      const primaryBackground = inlineProgress instanceof HTMLElement
        ? primaryAliases.background
        : primaryStyle.backgroundColor;
      const primaryBounds = primaryVisual.getBoundingClientRect();
      const primaryCellBounds = primary.getBoundingClientRect();
      const primaryCellStyle = getComputedStyle(primary);
      const progressBar = inlineProgress?.querySelector(".nami-progress__bar");
      const progressStyle = inlineProgress instanceof HTMLElement
        ? getComputedStyle(inlineProgress)
        : null;
      const progressBarStyle = progressBar instanceof HTMLElement
        ? getComputedStyle(progressBar)
        : null;
      const secondaryColor = getComputedStyle(secondary).color;
      const checkboxBounds = checkbox.getBoundingClientRect();
      const rowStyle = getComputedStyle(row);
      return {
        case: definition.key,
        role: row.getAttribute("role"),
        cell_roles: cells.map((cell) => cell.getAttribute("role")),
        checkbox_label: checkbox.getAttribute("aria-label"),
        checkbox_checked: checkbox.checked,
        checkbox_disabled: checkbox.disabled,
        checkbox_indeterminate: checkbox.indeterminate,
        checkbox_aria_checked: checkbox.getAttribute("aria-checked"),
        checkbox_width: checkboxBounds.width,
        checkbox_height: checkboxBounds.height,
        depth: Number(row.style.getPropertyValue("--nami-file-depth")),
        folder: row.dataset.folder === "true",
        expanded: row.getAttribute("aria-expanded"),
        name: row.querySelector(".nami-file-row__name-text")?.textContent,
        size: size.textContent,
        primary: inlineProgress instanceof HTMLElement
          ? inlineProgress.getAttribute("aria-label")
          : primary.textContent,
        primary_tone: primaryTone,
        primary_key: primaryKey,
        primary_form: inlineProgress instanceof HTMLElement
          ? "progress"
          : primaryTone === ""
          ? ""
          : transparentColor(primaryBackground) ? "text" : "fill",
        secondary: secondary.textContent,
        secondary_tone: secondaryTone,
        secondary_key: secondaryKey,
        notes: notes.textContent,
        background: rowStyle.backgroundColor,
        primary_foreground: primaryColor,
        primary_background: primaryBackground,
        primary_height: primaryBounds.height,
        primary_width: primaryBounds.width,
        primary_cell_width: primaryCellBounds.width,
        primary_cell_padding_left: parseFloat(primaryCellStyle.paddingLeft),
        primary_cell_padding_right: parseFloat(primaryCellStyle.paddingRight),
        primary_progress_value: inlineProgress instanceof HTMLElement
          ? Number(inlineProgress.getAttribute("aria-valuenow"))
          : null,
        primary_progress_bar_width: progressBar instanceof HTMLElement
          ? progressBar.getBoundingClientRect().width
          : 0,
        primary_progress_track: progressStyle?.backgroundColor ?? "",
        primary_progress_fill: progressBarStyle?.backgroundColor ?? "",
        primary_alias_foreground: primaryTone === ""
          ? primaryColor
          : primaryAliases.foreground,
        primary_alias_background: primaryTone === ""
          ? primaryBackground
          : primaryAliases.background,
        secondary_color: secondaryColor,
        secondary_alias_color: secondaryTone === ""
          ? secondaryColor
          : resolvedStateAliases(secondary).foreground,
        cell_backgrounds: cells.map(
          (cell) => getComputedStyle(cell).backgroundColor,
        ),
        cells_transparent: cells.every(
          (cell) => transparentColor(getComputedStyle(cell).backgroundColor),
        ),
        column_lefts: cells.map(
          (cell) => Number(cell.getBoundingClientRect().left.toFixed(3)),
        ),
        name_padding_left: Number(
          parseFloat(getComputedStyle(name).paddingLeft).toFixed(3),
        ),
        row_height: row.getBoundingClientRect().height,
        font_size: parseFloat(rowStyle.fontSize),
      };
    });
    const headerCells = [...header.children];
    const bodyBounds = body.getBoundingClientRect();
    const lastRow = renderedRows[renderedRows.length - 1];
    galleryMeasurementStep = "file_list_structure";
    galleryFailureReason = "file_list_invariant";
    if (
      !(lastRow instanceof HTMLElement)
      || headerCells.length !== header.children.length
      || !headerCells.every((cell) => cell instanceof HTMLElement)
    ) {
      throw new TypeError("gallery file list structure is unavailable");
    }
    // Compare both edges before the overflow probe resizes the grid and moves the document.
    const bodyEndsAtLastRow = Math.abs(bodyBounds.bottom - lastRow.getBoundingClientRect().bottom) < 0.5;
    const rowsHeight = renderedRows.reduce(
      (total, row) => total + row.getBoundingClientRect().height,
      0,
    );
    const headerStyle = getComputedStyle(header);
    const bodyStyle = getComputedStyle(body);
    const headerScrollbarStyle = getComputedStyle(
      header,
      "::-webkit-scrollbar",
    );
    const bodyScrollbarStyle = getComputedStyle(
      body,
      "::-webkit-scrollbar",
    );
    grid.style.setProperty("block-size", "12rem");
    const retainedRows = [...body.children];
    body.replaceChildren();
    const emptyHeaderClientWidth = header.clientWidth;
    const emptyBodyClientWidth = body.clientWidth;
    body.append(...retainedRows);
    const verticalHeaderBounds = header.getBoundingClientRect();
    const verticalBodyBounds = body.getBoundingClientRect();
    const verticalRow = renderedRows[0];
    const verticalHeaderLefts = headerCells.map((cell) =>
      Number(cell.getBoundingClientRect().left.toFixed(3)));
    const verticalBodyLefts = [...verticalRow.children].map((cell) =>
      Number(cell.getBoundingClientRect().left.toFixed(3)));
    const verticalBodyOverflows = body.scrollHeight > body.clientHeight;
    const verticalColumnsAlign = verticalHeaderLefts.every((left, index) =>
      Math.abs(left - verticalBodyLefts[index]) <= 0.5);
    const verticalBodyBelowHeader = verticalBodyBounds.top
      >= verticalHeaderBounds.bottom - 0.5;
    const verticalHeaderClientWidth = header.clientWidth;
    const verticalBodyClientWidth = body.clientWidth;
    const outerScrollStart = list.scrollLeft;
    const scrollHeaderStart = headerCells[0].getBoundingClientRect().left;
    const scrollBodyStart = verticalRow.children[0].getBoundingClientRect().left;
    list.scrollLeft = Math.min(48, list.scrollWidth - list.clientWidth);
    const outerScrollAmount = list.scrollLeft - outerScrollStart;
    const scrollHeaderDelta = headerCells[0].getBoundingClientRect().left
      - scrollHeaderStart;
    const scrollBodyDelta = verticalRow.children[0].getBoundingClientRect().left
      - scrollBodyStart;
    const innerHorizontalScrollLefts = [header.scrollLeft, body.scrollLeft];
    list.scrollLeft = list.scrollWidth;
    const maxScrollHeaderRight = headerCells.at(-1).getBoundingClientRect().right;
    const maxScrollBodyRight = verticalRow.lastElementChild
      .getBoundingClientRect().right;
    const maxScrollViewportRight = list.getBoundingClientRect().right;
    const maxScrollHeaderContentRight = header.getBoundingClientRect().left
      + header.clientWidth;
    const maxScrollBodyContentRight = body.getBoundingClientRect().left
      + body.clientWidth;
    list.scrollLeft = outerScrollStart;
    grid.style.removeProperty("block-size");
    const resizerElements = [...header.querySelectorAll(
      ".nami-file-list__column-resizer",
    )];
    const evidence = {
      table_role: list.getAttribute("role"),
      header_role: header.getAttribute("role"),
      body_role: body.getAttribute("role"),
      gallery_uses_work_area: galleryUsesWorkArea,
      gallery_fills_work_area: fillsWorkArea,
      collapse_hides_children: collapseHidesChildren,
      collapse_restores_children: collapseRestoresChildren,
      child_selection_selects_folder: childSelectionSelectsFolder,
      child_selection_restores_mixed: childSelectionRestoresMixed,
      master_initially_mixed: masterInitiallyMixed,
      master_selects_all: masterSelectsAll,
      master_deselects_all: masterDeselectsAll,
      master_label: masterCheckbox.getAttribute("aria-label"),
      resize_handle_count: resizerElements.length,
      resize_handle_columns: resizerElements.map(
        (resizer) => resizer.dataset.column,
      ),
      resize_handle_roles: resizerElements.map(
        (resizer) => resizer.getAttribute("role"),
      ),
      resize_handle_labels: resizerElements.map(
        (resizer) => resizer.getAttribute("aria-label"),
      ),
      notes_resizer_absent: header.querySelector(
        '.nami-file-list__column-resizer[data-column="notes"]',
      ) === null,
      initial_layout_frozen: initialLayoutFrozen,
      normal_columns_align: normalColumnsAlign,
      initial_column_widths: initialGeometry.widths,
      initial_column_lefts: initialGeometry.lefts,
      initial_right: initialGeometry.right,
      frozen_column_widths: frozenGeometry.widths,
      frozen_column_lefts: frozenGeometry.lefts,
      frozen_right: frozenGeometry.right,
      frozen_layout_active: grid.dataset.columnsFrozen === "true",
      pointer_column_widths: pointerGeometry.widths,
      pointer_column_lefts: pointerGeometry.lefts,
      pointer_right: pointerGeometry.right,
      column_resize_changes_width: columnResizeChangesWidth,
      resized_columns_align: resizedColumnsAlign,
      requested_pointer_delta: requestedPointerDelta,
      column_resize_delta: Number(resizeDelta.toFixed(3)),
      column_notes_delta: Number(notesResizeDelta.toFixed(3)),
      keyboard_column_widths: keyboardGeometry.widths,
      keyboard_column_lefts: keyboardGeometry.lefts,
      keyboard_right: keyboardGeometry.right,
      keyboard_resize_delta: Number(keyboardResizeDelta.toFixed(3)),
      keyboard_notes_delta: Number(keyboardNotesDelta.toFixed(3)),
      viewport_resize_amount: Number(viewportResizeAmount.toFixed(3)),
      viewport_narrow_widths: viewportNarrowGeometry.widths,
      viewport_narrow_right: viewportNarrowGeometry.right,
      viewport_narrow_right_span: viewportNarrowGeometry.rightSpan,
      viewport_narrow_list_width: viewportNarrowGeometry.listWidth,
      narrow_columns_align: narrowColumnsAlign,
      viewport_restored_widths: viewportRestoredGeometry.widths,
      viewport_restored_right: viewportRestoredGeometry.right,
      notes_minimum_widths: notesMinimumGeometry.widths,
      name_minimum_widths: nameMinimumGeometry.widths,
      name_minimum: rootFontSize * 12,
      notes_minimum: rootFontSize * 14,
      constrained_column_widths: constrainedGeometry.widths,
      constrained_grid_width: constrainedGeometry.gridWidth,
      constrained_right_span: constrainedGeometry.right
        - list.getBoundingClientRect().left,
      constrained_columns_align: constrainedColumnsAlign,
      header_foreground: headerStyle.color,
      header_background: headerStyle.backgroundColor,
      header_texts: headerCells.map((cell) => cell.textContent),
      header_cell_roles: headerCells.map((cell) => cell.getAttribute("role")),
      // The header has no table roles: each sort button names its column and,
      // when sorted, its direction; nothing in the table carries aria-sort.
      sort_button_labels: [...header.querySelectorAll(".nami-plan-review__sort")]
        .map((button) => button.getAttribute("aria-label")),
      sort_button_pressed: [...header.querySelectorAll(".nami-plan-review__sort")]
        .map((button) => button.getAttribute("aria-pressed")),
      aria_sort_count: list.querySelectorAll("[aria-sort]").length,
      column_count: headerCells.length,
      row_count: rows.length,
      body_child_count: body.children.length,
      checkbox_count: body.querySelectorAll('.nami-checkbox[type="checkbox"]').length,
      body_ends_at_last_row: bodyEndsAtLastRow,
      body_height_matches_rows: Math.abs(bodyBounds.height - rowsHeight) < 0.5,
      vertical_body_overflows: verticalBodyOverflows,
      vertical_columns_align: verticalColumnsAlign,
      vertical_body_below_header: verticalBodyBelowHeader,
      vertical_header_client_width: verticalHeaderClientWidth,
      vertical_body_client_width: verticalBodyClientWidth,
      header_inline_gutter_width: header.offsetWidth - header.clientWidth,
      body_inline_gutter_width: body.offsetWidth - body.clientWidth,
      empty_header_client_width: emptyHeaderClientWidth,
      empty_body_client_width: emptyBodyClientWidth,
      header_scrollbar_width: headerScrollbarStyle.width,
      body_scrollbar_width: bodyScrollbarStyle.width,
      header_scrollbar_gutter: headerStyle.scrollbarGutter,
      body_scrollbar_gutter: bodyStyle.scrollbarGutter,
      outer_scroll_amount: outerScrollAmount,
      scroll_header_delta: scrollHeaderDelta,
      scroll_body_delta: scrollBodyDelta,
      inner_horizontal_scroll_lefts: innerHorizontalScrollLefts,
      max_scroll_header_right: maxScrollHeaderRight,
      max_scroll_body_right: maxScrollBodyRight,
      max_scroll_viewport_right: maxScrollViewportRight,
      max_scroll_header_content_right: maxScrollHeaderContentRight,
      max_scroll_body_content_right: maxScrollBodyContentRight,
      horizontal_overflow: list.scrollWidth > list.clientWidth,
      overflow_x: getComputedStyle(list).overflowX,
      client_width: list.clientWidth,
      scroll_width: list.scrollWidth,
      rows,
    };
    list.style.removeProperty("inline-size");
    planSection.style.removeProperty("inline-size");
    return evidence;
  }

  const planEvidence = collectFileListEvidence(planSpecimen, PLAN_ROW_CASES);
  const integrityEvidence = collectFileListEvidence(
    integritySpecimen,
    INTEGRITY_ROW_CASES,
  );

  galleryMeasurementStep = "icon_registry";
  galleryFailureReason = "icon_invariant";
  const systemColors = {};
  for (const name of [
    "Canvas",
    "CanvasText",
    "Highlight",
    "HighlightText",
    "GrayText",
    "LinkText",
    "ButtonText",
    "ButtonFace",
  ]) {
    const probe = document.createElement("span");
    probe.style.color = name;
    app.append(probe);
    systemColors[name] = getComputedStyle(probe).color;
    probe.remove();
  }
  const buttonBorderProbe = document.createElement("span");
  buttonBorderProbe.style.border = "1px solid ButtonBorder";
  app.append(buttonBorderProbe);
  systemColors.ButtonBorder = getComputedStyle(buttonBorderProbe).borderColor;
  buttonBorderProbe.remove();
  const sizeIcons = ["sm", "md", "lg"].map((size) => {
    const glyph = icon("info", size);
    semanticProbes.append(glyph);
    const style = getComputedStyle(glyph);
    return { size, width: style.width, height: style.height };
  });
  const inventory = document.createElement("section");
  inventory.dataset.gallerySection = "icon_inventory";
  specimenGrid(inventory, 19);
  inventory.className = "nami-card";
  const inventoryTitle = document.createElement("h2");
  inventoryTitle.style.gridColumn = "1 / -1";
  inventoryTitle.textContent = "Icon inventory — 16, 20, 24 px";
  inventory.append(inventoryTitle);
  const inventoryIcons = [];
  for (const name of ICON_NAMES) {
    const row = document.createElement("div");
    row.style.display = "grid";
    row.style.gridTemplateColumns = "minmax(0, 1fr) 16px 20px 24px";
    row.style.alignItems = "center";
    row.style.gap = "var(--space-2)";
    const label = document.createElement("span");
    label.style.overflowWrap = "anywhere";
    label.textContent = `${name} `;
    row.append(label);
    for (const size of ["sm", "md", "lg"]) {
      const glyph = icon(name, size);
      row.append(glyph);
      inventoryIcons.push({ name, size, glyph });
    }
    inventory.append(row);
  }
  app.append(inventory);
  const galleryIcons = [...document.querySelectorAll(".nami-icon")];
  const stateSamples = CONTROL_STATES.map(({ key: state }) => {
    const control = document.querySelector(`#gallery-control-button-${state}`);
    const glyph = control?.querySelector(".nami-icon--info");
    if (!(control instanceof HTMLElement) || !(glyph instanceof HTMLElement)) {
      throw new TypeError("button icon state specimen is unavailable");
    }
    const controlColor = getComputedStyle(control).color;
    const iconColor = getComputedStyle(glyph).backgroundColor;
    return {
      state,
      icon_color: iconColor,
      control_color: controlColor,
      control_background: getComputedStyle(control).backgroundColor,
      inherits: iconColor === controlColor,
    };
  });
  const maskImages = Object.fromEntries(inventoryIcons.map(({ name, size, glyph }) =>
    [`${name}:${size}`, getComputedStyle(glyph).maskImage],
  ));
  const maskLoads = {};
  const decodedMasks = new Set();
  // Check each asset once, sequentially: this is decode evidence, not a burst
  // load test of the local asset server. Every glyph/size mapping is retained.
  for (const [key, value] of Object.entries(maskImages)) {
    const match = /^url\(["']?([^"')]+)["']?\)$/.exec(value);
    if (match === null) throw new Error(`Invalid icon mask: ${key}: ${value}`);
    const url = new URL(match[1], document.baseURI);
    if (url.origin !== location.origin || !url.pathname.startsWith("/icons/")) {
      throw new Error(`Nonlocal icon mask: ${key}: ${url.href}`);
    }
    if (!decodedMasks.has(url.href)) {
      const result = await new Promise((resolve) => {
        const image = new Image();
        const finish = (event) => resolve({
          event, width: image.naturalWidth, height: image.naturalHeight,
        });
        image.onload = () => finish("load");
        image.onerror = () => finish("error");
        image.src = url.href;
      });
      if (result.event !== "load" || result.width <= 0 || result.height <= 0) {
        throw new Error(`Icon decode failed: ${JSON.stringify({
          key, url: url.href, ...result,
          resources: performance.getEntriesByName(url.href).map((entry) => entry.toJSON()),
        })}`);
      }
      decodedMasks.add(url.href);
    }
    maskLoads[key] = true;
  }
  const iconEvidence = {
    registry_frozen: Object.isFrozen(ICON_NAMES),
    registry_names: [...ICON_NAMES],
    all_registry_created: ICON_NAMES.every((name) =>
      galleryIcons.some((glyph) => glyph.classList.contains(`nami-icon--${name}`)),
    ),
    all_current_color: galleryIcons.every((glyph) => {
      const style = getComputedStyle(glyph);
      return style.backgroundColor === style.color;
    }),
    all_mask_images: galleryIcons.every((glyph) => {
      const value = getComputedStyle(glyph).maskImage;
      const match = /^url\(["']?([^"')]+)["']?\)$/.exec(value);
      if (match === null || match[1].startsWith("data:")) {
        return false;
      }
      const resolved = new URL(match[1], document.baseURI);
      return resolved.origin === location.origin && resolved.pathname.startsWith("/icons/");
    }),
    unexpected_svg_count: app.querySelectorAll("svg").length,
    unexpected_path_count: app.querySelectorAll("path").length,
    sizes: sizeIcons,
    state_samples: stateSamples,
    mask_images: maskImages,
    mask_loads: maskLoads,
    system_colors: systemColors,
  };
  semanticProbes.remove();
  const mixedStyle = getComputedStyle(mixedCheckbox, "::after");
  const mixedCheckboxStyle = getComputedStyle(mixedCheckbox);
  const uncheckedCheckboxStyle = getComputedStyle(uncheckedCheckbox);
  galleryMeasurementStep = "dialog_exit";
  galleryFailureReason = "dialog_invariant";
  const dialogExit = await dialogExitEvidence();
  galleryMeasurementStep = "confirmation_preview";
  galleryFailureReason = "dialog_invariant";
  const confirmationPreviewEvidence = await measureConfirmationPreview();
  galleryMeasurementStep = "about_notices";
  const aboutNoticesEvidence = await measureAboutNotices();
  themeTrigger.blur();
  themeTrigger.click();
  await new Promise((resolve) =>
    requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const themePopup = document.querySelector("#theme-options");
  const selectedThemeOption = themePopup?.querySelector(
    '.nami-combobox__option[aria-selected="true"]',
  );
  galleryMeasurementStep = "combobox_layout";
  galleryFailureReason = "combobox_invariant";
  const selectionPill = selectedThemeOption?.querySelector(
    ".nami-combobox__selection",
  );
  if (
    !(themePopup instanceof HTMLElement)
    || !(selectedThemeOption instanceof HTMLElement)
    || !(hoveredThemeOption instanceof HTMLElement)
    || !(pressedThemeOption instanceof HTMLElement)
    || !(selectionPill instanceof HTMLElement)
    || themePopup.hidden
  ) {
    throw new TypeError("production combobox popup evidence is unavailable");
  }
  const triggerBounds = themeTrigger.getBoundingClientRect();
  const popupBounds = themePopup.getBoundingClientRect();
  const selectedBounds = selectedThemeOption.getBoundingClientRect();
  const triggerStyle = getComputedStyle(themeTrigger);
  const popupStyle = getComputedStyle(themePopup);
  const comboboxEvidence = {
    trigger_role: themeTrigger.getAttribute("role"),
    popup_role: themePopup.getAttribute("role"),
    expanded: themeTrigger.getAttribute("aria-expanded"),
    selected: selectedThemeOption.getAttribute("aria-selected"),
    option_count: themePopup.querySelectorAll(".nami-combobox__option").length,
    popup_width_delta: Number(
      Math.abs(popupBounds.width - triggerBounds.width).toFixed(3),
    ),
    popup_within_viewport: popupBounds.top >= 7.5
      && popupBounds.left >= 7.5
      && popupBounds.right <= window.innerWidth - 7.5
      && popupBounds.bottom <= window.innerHeight - 7.5,
    selected_center_error: Number(Math.abs(
      (selectedBounds.top + selectedBounds.height / 2)
      - (triggerBounds.top + triggerBounds.height / 2)
    ).toFixed(3)),
    placement_clamped: popupBounds.top <= 8.5
      || popupBounds.bottom >= window.innerHeight - 8.5,
    trigger_background_image: triggerStyle.backgroundImage,
    trigger_outline_style: triggerStyle.outlineStyle,
    popup_background: popupStyle.backgroundColor,
    popup_border: popupStyle.borderColor,
    popup_border_width: popupStyle.borderWidth,
    popup_shadow: popupStyle.boxShadow,
    popup_backdrop_filter: popupStyle.backdropFilter,
    ordinary_option_background: ordinaryOptionRestBackground,
    selected_option_background: getComputedStyle(
      selectedThemeOption,
    ).backgroundColor,
    hovered_option_background: getComputedStyle(
      hoveredThemeOption,
    ).backgroundColor,
    pressed_option_background: getComputedStyle(
      pressedThemeOption,
    ).backgroundColor,
    selected_pill_width: selectionPill.getBoundingClientRect().width,
    selected_pill_background: getComputedStyle(selectionPill).backgroundColor,
  };
  galleryMeasurementStep = "task_rail_layout";
  galleryFailureReason = "task_rail_invariant";
  const taskCards = [...galleryRail.element.querySelectorAll(".nami-task-card")];
  const taskSamples = [...galleryRail.element.querySelectorAll(".nami-task-rail__row .nami-task-card")]
    .map(card => [card.querySelector(".nami-task-card__title").textContent, card.dataset.headlineStatus]);
  if (JSON.stringify(taskSamples) !== JSON.stringify([
    ["Execution in progress", "executing"], ["Plan ready", "plan"],
    ["Execution completed with issues", "degraded"],
  ])) throw new Error("representative task specimens are invalid");
  for (const card of galleryRail.element.querySelectorAll(".nami-task-rail__row .nami-task-card")) {
    if (getComputedStyle(card.querySelector(".nami-task-card__paths")).color !== tertiaryColor) {
      throw new Error("task paths must use tertiary text");
    }
    for (const field of card.querySelectorAll(".nami-task-card__status, .nami-task-card__paths, .nami-task-card__progress")) {
      if (Math.abs(card.getBoundingClientRect().right - field.getBoundingClientRect().right - 18) > 0.5) {
        throw new Error("task detail endpoint must be inset 18px");
      }
    }
    const values = [...card.querySelectorAll(".nami-labeled-path__value")];
    if (values.length !== 2 || Math.abs(values[0].getBoundingClientRect().left - values[1].getBoundingClientRect().left) > 0.5) {
      throw new Error("task rail path starts must align");
    }
  }
  const selectedTaskCard = galleryRail.element.querySelector(
    '.nami-task-card[aria-selected="true"]',
  );
  const currentTaskCard = galleryRail.element.querySelector(
    '.nami-task-card[aria-current="page"]',
  );
  if (
    !(selectedTaskCard instanceof HTMLElement)
    || !(currentTaskCard instanceof HTMLElement)
  ) {
    throw new TypeError("gallery selected task specimens are unavailable");
  }
  const taskRailBounds = galleryRail.element.getBoundingClientRect();
  function railHeadlineLayout(layout) {
    const title = selectedTaskCard.querySelector(".nami-task-card__title");
    const detail = selectedTaskCard.querySelector(".nami-task-card__status");
    const baselineCardHeight = selectedTaskCard.getBoundingClientRect().height;
    const setTask = (task) => galleryRail.render([task, ...railTasks.slice(1)], "task-gallery-executing", false);
    const live = (state, extra = {}) => taskWith(railTasks[0], { snapshot: liveSnapshot("1".repeat(32), state, extra) });
    for (const task of [
      ...["sync-plan", "comparison", "inventory", "storage"].map((taskKind) =>
        taskFixture({ taskId: "task-gallery-executing", label: "Saved", restoreState: "ready", taskKind })),
      live("pending"), live("pending", { external_wait: true }), live("held"),
      live("pausing"), live("canceling"), live("completed"),
      taskWith(railTasks[0], { error: cause("plan_unavailable") }),
      taskWith(railTasks[0], { error: cause("setup_unreadable") }),
      taskWith(railTasks[0], { error: cause("save_uncertain") }),
    ]) {
      setTask(task);
      if (!detail.textContent || detail.clientWidth <= 0 || detail.scrollWidth > detail.clientWidth + 1
          || detail.scrollHeight > parseFloat(getComputedStyle(detail).lineHeight) + 1) {
        throw new Error(`Task status does not fit at ${layout}: ${detail.textContent}`);
      }
    }
    setTask(live("running", { live_audit_degraded: true, presentation: {
      ...railTasks[0].snapshot.snapshot.presentation, items_done: 99000, items_total: 100000,
      throughput_bytes_per_second: 1536, eta_seconds: 65,
    } }));
    if (detail.scrollWidth > detail.clientWidth + 1 || detail.scrollHeight > detail.clientHeight + 1
        || !detail.textContent.includes("History recording degraded. 99000 of 100000 · 1min 5s · 1.50 KiB/s.")) {
      throw new Error("The task status must fit both its warning and progress");
    }
    const error = cause("execution_refused", { origin: "preflight", codes: Array(20).fill("root_changed") });
    setTask(taskWith(railTasks[0], { error }));
    const observations = [];
    for (const headline of ["Execution completed with issues", "Inventory scan completed",
      "Verification needs review", "Verification completed"]) {
      renderText(title, headline);
      const titleStyle = getComputedStyle(title);
      const detailStyle = getComputedStyle(detail);
      const bounds = title.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(title);
      const lines = [...range.getClientRects()];
      const observation = {
        layout, title: headline,
        rail_width: Number(galleryRail.element.getBoundingClientRect().width.toFixed(3)),
        title_lines: lines.length, font_size: parseFloat(titleStyle.fontSize),
        card_height: Number(selectedTaskCard.getBoundingClientRect().height.toFixed(3)),
        baseline_card_height: Number(baselineCardHeight.toFixed(3)),
        title_height: Number(bounds.height.toFixed(3)),
        detail_height: Number(detail.getBoundingClientRect().height.toFixed(3)),
        fits: lines.length > 0 && lines.every(line => line.left >= bounds.left - 0.5
          && line.right <= bounds.right - parseFloat(titleStyle.paddingRight) + 0.5)
          && title.scrollHeight <= title.clientHeight + 1
          && detail.getBoundingClientRect().height <= parseFloat(detailStyle.lineHeight) + 1
          && detail.textContent === "Execution refused. Review issues."
          && detail.title === wording(error) && detail.scrollWidth <= detail.clientWidth + 1,
      };
      if (!observation.fits) {
        throw new Error("task headline or detail layout is invalid");
      }
      observations.push(observation);
    }
    galleryRail.render(railTasks, "task-gallery-executing", false);
    return observations;
  }
  function assertGalleryHeaderLayout() {
    const strip = galleryHeader.getBoundingClientRect();
    const reserve = parseFloat(getComputedStyle(galleryHeader).getPropertyValue("--caption-buttons-reserve"));
    const title = heading.getBoundingClientRect();
    const message = status.getBoundingClientRect();
    if (!(title.left >= 0 && title.right <= message.left && message.width > 0
        && message.right <= document.documentElement.clientWidth - reserve + 1
        && status.scrollWidth <= status.clientWidth + 1
        && Math.abs(title.top + title.bottom - message.top - message.bottom) <= 2)) {
      throw new Error("gallery title or status intrudes into the caption controls");
    }
    const contentTop = Math.min(galleryRail.element.getBoundingClientRect().top,
      planSection.getBoundingClientRect().top);
    const actions = [themeField, previewButton, previewResult, stopAllButton, closeButton,
      ...aboutButtons, ...feedbackButtons, feedbackStatus];
    const boxes = actions.map((node) => node.getBoundingClientRect());
    for (const [index, box] of boxes.entries()) {
      if (box.width <= 0 || box.height <= 0 || box.left < 0
          || box.right > document.documentElement.clientWidth + 1
          || box.top < strip.bottom || box.bottom > contentTop
          || boxes.slice(index + 1).some((other) => box.left < other.right
            && box.right > other.left && box.top < other.bottom && box.bottom > other.top)) {
        throw new Error("gallery controls overlap or leave their space above the rail and work");
      }
    }
  }
  assertGalleryHeaderLayout();
  const headlineLayout = railHeadlineLayout("catalog");
  const planBounds = planSection.getBoundingClientRect();
  const accentTokens = Object.fromEntries([
    ["fill", "--color-accent-fill"],
    ["fill_hover", "--color-accent-fill-hover"],
    ["fill_pressed", "--color-accent-fill-pressed"],
    ["foreground", "--color-accent-fill-foreground"],
  ].map(([name, token]) => {
    const probe = document.createElement("span");
    probe.style.backgroundColor = `var(${token})`;
    probe.style.position = "fixed";
    probe.style.visibility = "hidden";
    app.append(probe);
    const resolved = getComputedStyle(probe).backgroundColor;
    probe.remove();
    return [name, resolved];
  }));
  galleryMeasurementStep = "native_minimum_request";
  galleryFailureReason = "native_minimum_pending";
  await dispatchInteractive(
    "test_report",
    Object.freeze({ phase: "minimum_window" }),
    validAccepted,
  );
  let nativeMinimum = null;
  for (let frame = 0; frame < 300; frame += 1) {
    nativeMinimum = await dispatchInteractive(
      "test_report",
      Object.freeze({ phase: "minimum_window_status" }),
      validMinimumWindowStatus,
    );
    if (minimumWindowSettled(
      nativeMinimum, window.innerWidth, window.innerHeight,
    )) break;
    if (frame === 299) throw new Error("native minimum window did not settle");
    await new Promise((resolve) => requestAnimationFrame(resolve));
  }
  if (nativeMinimum === null || nativeMinimum.complete !== true
      || Math.abs(nativeMinimum.minimum_width - 1024 * nativeMinimum.owner_scale) > 1
      || Math.abs(nativeMinimum.minimum_height
        - minimumNativeWindowHeight * nativeMinimum.owner_scale) > 1) {
    galleryFailureReason = "native_minimum_dimensions";
    throw new Error("native minimum window completion is invalid");
  }
  galleryMeasurementStep = "native_minimum_layout";
  galleryFailureReason = "layout_invariant";
  assertGalleryHeaderLayout();
  const catalogNodes = [...app.children];
  const catalogRootStyle = {
    blockSize: app.style.blockSize,
    gridTemplateRows: app.style.gridTemplateRows,
    overflow: app.style.overflow,
    paddingInlineEnd: app.style.paddingInlineEnd,
    scrollbarGutter: document.documentElement.style.scrollbarGutter,
  };
  const catalogPanelStyle = {
    blockSize: planReviewPanel.element.style.blockSize,
    gridColumn: planReviewPanel.element.style.gridColumn,
  };
  // Removing the matrix from the document drops WebView2's forced pseudo-states.
  const controlsIndex = catalogNodes.indexOf(controlsSection);
  controlsSection.hidden = true;
  for (const node of catalogNodes) if (node !== controlsSection) node.remove();
  app.style.removeProperty("block-size");
  app.style.removeProperty("grid-template-rows");
  app.style.removeProperty("overflow");
  app.style.removeProperty("padding-inline-end");
  document.documentElement.style.removeProperty("scrollbar-gutter");
  const minimumHeader = document.createElement("header");
  minimumHeader.className = "nami-shell__header";
  const minimumHeading = document.createElement("h1");
  const minimumStatus = document.createElement("p");
  minimumStatus.id = "host-status";
  renderText(minimumHeading, "NamiSync");
  renderText(minimumStatus, "Execution review");
  // The shell shows the task function selector after the title on a review page.
  const { createViewSelector } = await import("/view_selector.js");
  const minimumSelector = createViewSelector("Task function", () => {});
  minimumSelector.render(galleryTaskFunctions(planReviewTask, "plan"));
  const minimumTools = document.createElement("div");
  minimumTools.className = "nami-shell__tools";
  minimumTools.append(minimumSelector.element, minimumStatus);
  minimumHeader.append(minimumHeading, minimumTools);
  const minimumRail = galleryRail.element;
  const minimumWork = document.createElement("main");
  minimumWork.className = "nami-work-panel";
  const minimumWorkBody = document.createElement("div");
  minimumWorkBody.className = "nami-work-panel__body";
  minimumWork.append(minimumWorkBody);
  planReviewPanel.element.style.removeProperty("block-size");
  planReviewPanel.element.style.removeProperty("grid-column");
  minimumWorkBody.append(planReviewPanel.element);
  app.append(minimumHeader, minimumRail, minimumWork);
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const shellPadding = getComputedStyle(app);
  const pageRightGap = innerWidth - minimumWorkBody.getBoundingClientRect().right;
  if (getComputedStyle(document.documentElement).scrollbarGutter !== "auto"
      || getComputedStyle(minimumWork).scrollbarGutter !== "stable"
      || parseFloat(shellPadding.paddingInlineStart) !== 24
      || parseFloat(shellPadding.paddingInlineEnd) !== 14
      || (!matchMedia("(forced-colors: active)").matches && Math.abs(pageRightGap - 24) > 1)) {
    throw new Error("Production shell padding must include exactly one work-panel gutter");
  }
  headlineLayout.push(...railHeadlineLayout("minimum"));
  const minimumLayoutEvidence = [
    await diagnosticLayout("minimum-folded-empty", null, false, false),
    await diagnosticLayout("minimum-folded-populated", null, false, true),
    await diagnosticLayout("minimum-expanded-empty", null, true, false),
    await diagnosticLayout("minimum-expanded-populated", null, true, true),
  ];
  diagnosticLayoutEvidence.push(...minimumLayoutEvidence);
  const minimumFilterTrigger = planReviewPanel.element.querySelector('[data-action="filter-menu"]');
  const minimumSearchBounds = planReviewPanel.element.querySelector('.nami-plan-review__search').getBoundingClientRect();
  const minimumFilterBounds = minimumFilterTrigger.getBoundingClientRect();
  const minimumFilterCaption = document.createRange();
  minimumFilterCaption.selectNodeContents(minimumFilterTrigger.children[2]);
  if (minimumFilterTrigger.children[3].textContent !== "3/21"
      || minimumFilterCaption.getClientRects().length !== 1
      || Math.abs(minimumFilterBounds.bottom - minimumSearchBounds.bottom) > 1
      || minimumFilterBounds.right > minimumSearchBounds.left + 1) {
    throw new Error("Plan Filter item count or original inline Search layout is invalid");
  }
  const minimumFilterPopup = planReviewPanel.element.querySelector('.nami-filter-menu__popup');
  minimumFilterTrigger.click();
  minimumFilterPopup.dispatchEvent(new KeyboardEvent('keydown', {key:'Home', bubbles:true}));
  await new Promise(resolve => requestAnimationFrame(resolve));
  const firstFilter = minimumFilterPopup.querySelector('[data-filter="all"]');
  const firstFilterBounds = firstFilter.getBoundingClientRect();
  const firstFilterHit = document.elementFromPoint((firstFilterBounds.left + firstFilterBounds.right) / 2,
    (firstFilterBounds.top + firstFilterBounds.bottom) / 2);
  minimumFilterPopup.dispatchEvent(new KeyboardEvent('keydown', {key:'End', bubbles:true}));
  await new Promise(resolve => requestAnimationFrame(resolve));
  const finalFilter = minimumFilterPopup.querySelector('[data-filter="recall"]');
  const menuBounds = minimumFilterPopup.getBoundingClientRect();
  const finalFilterBounds = finalFilter.getBoundingClientRect();
  const clipBounds = minimumWork.getBoundingClientRect();
  const finalFilterHit = document.elementFromPoint((finalFilterBounds.left + finalFilterBounds.right) / 2,
    (finalFilterBounds.top + finalFilterBounds.bottom) / 2);
  const filterMenuGeometry = {
    accent_pair: filterAccentPair, neutral_pair: filterNeutralPair,
    active_fill: activeFilterFill, inactive_fill: inactiveFilterFill,
    popup_inside: menuBounds.top >= clipBounds.top && menuBounds.bottom <= clipBounds.bottom
      && menuBounds.left >= clipBounds.left && menuBounds.right <= clipBounds.right,
    first_reachable: firstFilterBounds.top >= menuBounds.top && firstFilterBounds.bottom <= menuBounds.bottom
      && firstFilter.contains(firstFilterHit),
    end_reachable: document.activeElement === finalFilter && finalFilterBounds.top >= menuBounds.top
      && finalFilterBounds.bottom <= menuBounds.bottom && finalFilter.contains(finalFilterHit),
    rectangles: [rectangle(minimumFilterTrigger), rectangle(minimumFilterPopup), rectangle(minimumWork),
      [firstFilterBounds.left, firstFilterBounds.top, firstFilterBounds.right, firstFilterBounds.bottom]
        .map(value => Math.round(value * 1000) / 1000), rectangle(finalFilter)],
  };
  minimumFilterPopup.dispatchEvent(new Event('scroll'));
  filterMenuGeometry.internal_scroll_preserved = !minimumFilterPopup.hidden;
  window.dispatchEvent(new Event('resize'));
  filterMenuGeometry.resize_kept = !minimumFilterPopup.hidden && document.activeElement === finalFilter;
  if (!minimumFilterPopup.hidden) minimumFilterTrigger.click();
  minimumFilterTrigger.click();
  minimumWorkBody.dispatchEvent(new Event('scroll'));
  filterMenuGeometry.outside_scroll_closed = minimumFilterPopup.hidden;
  if (!minimumFilterPopup.hidden) minimumFilterTrigger.click();
  galleryMeasurementStep = "plan_review_row_menu";
  const contextRow = planReviewPanel.element.querySelector('.nami-plan-review__rows [data-node-id]');
  contextRow.dispatchEvent(new MouseEvent('contextmenu', {bubbles:true, cancelable:true,
    clientX:clipBounds.right - 1, clientY:clipBounds.bottom - 1}));
  const rowPopup = planReviewPanel.element.querySelector('.nami-row-menu');
  const rowBounds = rowPopup.getBoundingClientRect();
  const rowRawRectangles = [rowBounds, clipBounds].map(bounds =>
    [bounds.left, bounds.top, bounds.right, bounds.bottom]);
  const rowRectangles = rowRawRectangles.map(bounds => bounds.map(value => Number(value.toFixed(3))));
  const [rowEdges, workEdges] = rowRectangles;
  const rowMenuGeometry = {
    shared_style:rowPopup.classList.contains('nami-menu')
      && [...rowPopup.children].every(item => item.classList.contains('nami-menu__item')),
    popup_inside:!rowPopup.hidden && rowEdges[0] >= workEdges[0] && rowEdges[2] <= workEdges[2]
      && rowEdges[1] >= workEdges[1] && rowEdges[3] <= workEdges[3],
    committed_inert:!rowPopup.querySelector('[data-action="row-selection"]'),
    rectangles:rowRectangles, raw_rectangles:rowRawRectangles,
  };
  rowPopup.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true}));
  // The tree root owns focus; the menu returns there with its row still active.
  const contextRoot = planReviewPanel.element.querySelector('.nami-plan-review__rows');
  rowMenuGeometry.escape_focus = rowPopup.hidden && document.activeElement === contextRoot
    && contextRoot.getAttribute('aria-activedescendant') === contextRow.id;
  contextRoot.dispatchEvent(new KeyboardEvent('keydown', {key:'F10', shiftKey:true, bubbles:true, cancelable:true}));
  // Focus no longer scrolls (M2-B15 D): an out-of-view active row is revealed
  // first and its menu opens on the next frame.
  await new Promise(resolve => requestAnimationFrame(resolve));
  rowMenuGeometry.keyboard_open = !rowPopup.hidden;
  rowPopup.dispatchEvent(new KeyboardEvent('keydown', {key:'End', bubbles:true}));
  rowMenuGeometry.end_focus = document.activeElement === rowPopup.lastElementChild;
  window.dispatchEvent(new Event('resize'));
  rowMenuGeometry.resize_closed = rowPopup.hidden;
  const minimumAllDiagnostics = minimumLayoutEvidence.at(-1);
  if (minimumAllDiagnostics === undefined) throw new Error("native minimum A1 evidence is missing");
  galleryMeasurementStep = "native_minimum_keyboard";
  galleryFailureReason = "layout_invariant";
  globalThis.__namiGalleryA1Keyboard = null;
  await dispatchInteractive(
    "test_report",
    Object.freeze({ phase: "a1_keyboard" }),
    validAccepted,
  );
  let nativeKeyboard = null;
  for (let frame = 0; frame < 300; frame += 1) {
    nativeKeyboard = globalThis.__namiGalleryA1Keyboard;
    if (nativeKeyboard !== null) break;
    if (frame === 299) throw new Error("native minimum keyboard evidence did not complete");
    await new Promise((resolve) => requestAnimationFrame(resolve));
  }
  if (!(Number.isFinite(nativeKeyboard?.before)
      && Number.isFinite(nativeKeyboard?.after)
      && nativeKeyboard.after > nativeKeyboard.before
      && nativeKeyboard.capture === true
      && Array.isArray(nativeKeyboard.dimensions)
      && nativeKeyboard.dimensions.length === 2
      && nativeKeyboard.dimensions.every((value) => Number.isInteger(value) && value > 0))) {
    throw new Error("native minimum keyboard or capture evidence is invalid");
  }
  const minimumWorkBounds = minimumWork.getBoundingClientRect();
  const minimumWorkContentBounds = minimumWorkBody.getBoundingClientRect();
  const minimumRootBounds = planReviewPanel.element.getBoundingClientRect();
  galleryMeasurementStep = "execution_axes";
  galleryFailureReason = "execution_axes_invariant";
  const executionAxes = planReviewPanel.element.querySelector(".nami-plan-review__execution-axes");
  if (!(executionAxes instanceof HTMLElement)) {
    throw new TypeError("native minimum execution axes are unavailable");
  }
  const axesLineHeight = parseFloat(getComputedStyle(executionAxes).lineHeight);
  minimumWindowEvidence = {
    filter_menu: filterMenuGeometry,
    row_menu: rowMenuGeometry,
    default_outer_width: defaultWindowSize.outer_width,
    default_outer_height: defaultWindowSize.outer_height,
    native_default_owner_scale: nativeDefault.owner_scale,
    native_default_outer_width: nativeDefault.outer_width,
    native_default_outer_height: nativeDefault.outer_height,
    outer_width: window.outerWidth,
    outer_height: window.outerHeight,
    inner_width: window.innerWidth,
    inner_height: window.innerHeight,
    native_owner_scale: nativeMinimum.owner_scale,
    native_minimum_width: nativeMinimum.minimum_width,
    native_minimum_height: nativeMinimum.minimum_height,
    native_outer_width: nativeMinimum.outer_width,
    native_outer_height: nativeMinimum.outer_height,
    native_client_width: nativeMinimum.client_width,
    native_client_height: nativeMinimum.client_height,
    work_width: Number(minimumWorkBounds.width.toFixed(3)),
    work_content_width: Number(minimumWorkContentBounds.width.toFixed(3)),
    work_content_aligned: Math.abs(minimumRootBounds.left - minimumWorkContentBounds.left) <= 1
      && Math.abs(minimumRootBounds.right - minimumWorkContentBounds.right) <= 1,
    work_height: Number(minimumWorkBounds.height.toFixed(3)),
    review_width: Number(minimumRootBounds.width.toFixed(3)),
    review_height: Number(minimumRootBounds.height.toFixed(3)),
    axes_wrapped: executionAxes.scrollHeight > axesLineHeight + 1,
    long_trash_length: longTrashLocation.length,
    keyboard_scroll_before: nativeKeyboard.before,
    keyboard_scroll_after: nativeKeyboard.after,
    keyboard_capture_width: nativeKeyboard.dimensions[0],
    keyboard_capture_height: nativeKeyboard.dimensions[1],
  };
  // Changing panes can queue scroll events. Observe the toolbar after the menu and keyboard checks.
  galleryMeasurementStep = "native_minimum_layout";
  assertLinkedVerifyToolbar();
  minimumHeader.remove();
  minimumWork.remove();
  controlsSection.before(...catalogNodes.slice(0, controlsIndex));
  controlsSection.after(...catalogNodes.slice(controlsIndex + 1));
  controlsSection.hidden = false;
  app.style.blockSize = catalogRootStyle.blockSize;
  app.style.gridTemplateRows = catalogRootStyle.gridTemplateRows;
  app.style.overflow = catalogRootStyle.overflow;
  app.style.paddingInlineEnd = catalogRootStyle.paddingInlineEnd;
  document.documentElement.style.scrollbarGutter = catalogRootStyle.scrollbarGutter;
  planReviewPanel.element.style.blockSize = catalogPanelStyle.blockSize;
  planReviewPanel.element.style.gridColumn = catalogPanelStyle.gridColumn;
  galleryMeasurementStep = "recent_ui_specimens";
  galleryFailureReason = "layout_invariant";
  // These panels remain in the manual gallery after the measurement matrix.
  const recentSection = document.createElement("section");
  recentSection.dataset.gallerySection = "recent_ui";
  recentSection.style.gridColumn = "1 / -1";
  const recentHeading = document.createElement("h2");
  renderText(recentHeading, "Execution refusals, prior moves and controls");
  recentSection.append(recentHeading);
  app.append(recentSection);
  const recentPanels = [];
  function recentPanel(label, task, overrides = {}) {
    const heading = document.createElement("h3");
    renderText(heading, label);
    const callbacks = Object.fromEntries(Object.keys(planReviewCallbacks).map((name) => [name, () => {}]));
    const panel = createPlanReviewPanel({ ...callbacks, ...overrides });
    panel.element.style.blockSize = "480px";
    panel.element.style.inlineSize = "min(100%, 48rem)";
    panel.render(task);
    // Gallery narration is not a product message: it goes to a gallery-owned
    // note beside the panel, never into the review's message holder.
    panel.note = document.createElement("p");
    panel.note.dataset.galleryNote = "";
    recentSection.append(heading, panel.element, panel.note);
    recentPanels.push(panel.element);
    return panel;
  }
  // Pages word the live snapshot's lifecycle and act from its capabilities; restate them for a previewed state.
  function withControlState(task, controlState) {
    task.snapshot.snapshot = {
      phase: null, terminal_result: null, progress_inconsistent: false,
      presentation: { item_percent: null, items_done: null, items_total: null, value: 0,
        determinate: false, indeterminate: false, throughput_bytes_per_second: null, eta_seconds: null },
      ...(task.snapshot.snapshot ?? {}),
      session_id: task.snapshot.sessionId, session_state: "active", lifecycle_state: controlState,
      session_progress: "continuation", can_pause: controlState === "running",
      can_resume: controlState === "paused", can_stop: controlState !== "canceling",
    };
    return task;
  }
  function recentTask(rows = []) {
    return taskWith(planReviewTask, {
      taskId: "gallery-recent", requestId: "7".repeat(32),
      planRequestId: "5".repeat(32), sessionKind: "sync-execution",
      sessionId: "6".repeat(32), executionSessionId: "6".repeat(32),
      reviewSessionId: "6".repeat(32),
      review: {
        ...planReviewTask.review.review, message: null,
        summary: { ...planReviewTask.review.review.summary, filters: [], matched_item_count: 0, highlight_focus_node_id: null },
        window: { ...planReviewTask.review.review.window, total: rows.length, rows },
      },
    });
  }
  // The review holds the refusal cause the app stores; the table words it.
  const refusalCases = [
    { origin: "preflight", codes: ["insufficient_space", "source_drift"] },
    { origin: "commitment", codes: [] },
    { origin: "ledger-replaced", codes: [] },
    { origin: "other", codes: [] },
  ];
  const refusalEvidence = refusalCases.map((fixture) => {
    const task = recentTask();
    task.snapshot.sessionState = "refused";
    task.review.review.summary.selection_state = "committed";
    task.review.review.message = cause("execution_refused", { origin: fixture.origin, codes: fixture.codes });
    task.review.review.window.execution = {
      ...task.review.review.window.execution, session_id: task.snapshot.sessionId,
      result: { ...calmExecutionResult, headline: "refused", filesystem: "refused", disposition: "unrun" },
      refusal: { origin: fixture.origin, codes: fixture.codes },
    };
    const panel = recentPanel(`${fixture.origin} refusal`, task);
    return {
      origin: task.review.review.window.execution.refusal.origin,
      codes: task.review.review.window.execution.refusal.codes,
      message: panel.element.querySelector(".nami-plan-review__status").textContent,
      title: panel.element.querySelector(".nami-plan-review__status-title").textContent,
    };
  });
  // Retry beside Plan again and Edit setup, the start in flight, and the two
  // notes about a task the host kept, the last beside Previous run (M2-B9b).
  // Texts belong to the page probes.
  const startAgainView = { canRetry: true, canEditSetup: true, canPlanAgain: true, setup: null };
  for (const [label, attempt, view, runToken = null] of [
    ["Retry offered after an unsuccessful run", null, startAgainView],
    ["Retry in flight", { running: true, dispatched: true, recovery: null }, {}],
    ["Retry whose outcome is unknown", { running: true, dispatched: true,
      recovery: { canCheck: true, checking: false, message: cause("outcome_unavailable") } }, {}],
    ["Previous attempt kept for its record", null, { ...startAgainView, keptNotice: cause("replace_kept_audit") }, "9".repeat(32)],
    ["Previous task not closed", null, { ...startAgainView, keptNotice: cause("replace_kept_close") }],
  ]) {
    const task = recentTask();
    task.snapshot.sessionState = "failed";
    task.snapshot.sessionReleased = true;
    task.snapshot.executionExists = true;
    task.review.review.summary.selection_state = "committed";
    task.review.review.window.execution = { ...task.review.review.window.execution, session_id: task.snapshot.sessionId,
      result: { ...calmExecutionResult, headline: "failed", filesystem: "failed" } };
    if (attempt !== null) task.review.review.pending = "replace";
    const panel = recentPanel(label, task);
    panel.render(taskWith(task, { predecessor: runToken && { task_id: "gallery-replaced", run_token: runToken, kept: "audit-degraded" },
      form: { ...task.form, setup: { can_edit: true },
      attempt: attempt && { kind: "replace", sessionId: task.snapshot.sessionId, opened: null, ...attempt } } }), view);
    const [retry, edit, again] = ["retry", "edit-setup", "plan-again"].map((name) => panel.element.querySelector(`[data-action="${name}"]`));
    const boxes = [retry, edit, again].map((button) => button.getBoundingClientRect());
    if (!retry.checkVisibility() || boxes.some((box) => box.height !== boxes[0].height || box.top !== boxes[0].top)
        || (retry.ariaDisabled === "true") !== (attempt !== null)
        || getComputedStyle(retry).backgroundColor !== getComputedStyle(edit).backgroundColor) {
      throw new Error(`Retry specimen: ${label}`);
    }
    const [note, link, details] = ["status", "previous-run", "details-toggle"].map((name) =>
      panel.element.querySelector(`.nami-plan-review__${name}`));
    const [noteBox, linkBox, detailsBox] = [note, link, details].map((node) => node.getBoundingClientRect());
    if (link.checkVisibility() !== (runToken !== null) || (runToken !== null
        && (noteBox.right > linkBox.left || linkBox.right > detailsBox.left || linkBox.top !== detailsBox.top
          || linkBox.height !== detailsBox.height || link.scrollWidth > link.clientWidth))) {
      throw new Error(`Previous run specimen: ${label}`);
    }
  }
  const priorRow = {
    ...planReviewTask.review.review.window.rows[0], display: `1 item moved to ${galleryMoveDisplay}`,
    expanded: false, position_in_set: 1, set_size: 3,
    move_group: { count: 1, destination_display: galleryMoveDisplay },
  };
  const destinationRow = {
    ...priorRow, node_id: priorRow.move_peer_id, display: galleryMovePath.split("\\").at(-1),
    row_kind: "folder", expanded: true, move_peer_id: null, move_group: null,
    position_in_set: 2, size: "4096", selection: "selected",
    selectable_operation_count: 1, selected_operation_count: 1, operation_count: 1,
  };
  const priorChild = {
    ...priorRow, node_id: `node-${"a".repeat(32)}`, display: "old-report.pdf",
    operation_kind: "move", presentation_kind: "move", row_kind: "prior-operation", depth: 1, is_container: false,
    operation_count: 1, reason: "identity_rename",
    move_peer_id: `node-${"b".repeat(32)}`, move_group: null,
    parent_visible_index: 0, position_in_set: 1, set_size: 1,
  };
  const canonicalRow = {
    ...priorChild, node_id: priorChild.move_peer_id, display: "report.pdf",
    row_kind: "operation", operation_id: "5".repeat(32), move_peer_id: priorChild.node_id,
    prior_name: null,
    selection: "selected", selectable_operation_count: 1,
    selected_operation_count: 1, operation_count: 1, size: "4096", mtime_ns: "1000000000",
    execution: { operation: null, automatic_verification: null, evidence: null },
  };
  const renamedRow = {
    ...canonicalRow, node_id: `node-${"c".repeat(32)}`, operation_id: "6".repeat(32),
    display: "Logo.PNG", operation_kind: "recase", presentation_kind: "rename",
    prior_name: "logo.png", move_peer_id: null, depth: 0, parent_visible_index: null,
    position_in_set: 3, set_size: 3,
  };
  const moveTask = recentTask();
  moveTask.review.review.summary.selected_operation_count = 2;
  moveTask.review.review.summary.selectable_operation_count = 2;
  moveTask.review.review.summary.scope_selected_operation_count = 2;
  moveTask.review.review.summary.scope_selectable_operation_count = 2;
  moveTask.review.review.summary.required_bytes = "8192";
  moveTask.review.review.summary.matched_item_count = 2;
  moveTask.review.review.summary.filter_counts = {
    all: 2, copy: 0, mkdir: 0, move: 1, rename: 1, update: 0, move_update: 0,
    trash: 0, delete: 0, noop: 0, error: 0, unsupported: 0, blocked: 0, notice: 0,
  };
  let revealedNode = null;
  function renderMoveRows(expanded, revealed) {
    const destinationIndex = expanded ? 2 : 1;
    const rows = [
      { ...priorRow, expanded, first_child_visible_index: expanded ? 1 : null },
      ...(expanded ? [priorChild] : []),
      { ...destinationRow, highlighted: revealed, first_child_visible_index: destinationIndex + 1 },
      { ...canonicalRow, parent_visible_index: destinationIndex },
      renamedRow,
    ].map((row, index) => ({ ...row, visible_index: index }));
    moveTask.review.review.window = { ...moveTask.review.review.window, rows, total: rows.length };
    moveTask.review.review.summary.highlight_focus_node_id = revealed ? destinationRow.node_id : null;
    moveTask.review.review.summary.highlight_revision = (moveTask.review.review.summary.highlight_revision ?? 0) + 1;
    movePanel.render(moveTask);
  }
  const movePanel = recentPanel("Prior location — reveal destination preview", moveTask, {
    onRevealMove: (review, nodeId) => {
      revealedNode = nodeId;
      renderText(movePanel.note, `Gallery preview: destination ${galleryMovePath} revealed. No files were changed.`);
      renderMoveRows(review.window.rows[0].expanded, true);
    },
    onViewChange: (review, patch) => {
      const expanded = patch.collapsed !== true;
      renderMoveRows(expanded, revealedNode !== null);
    },
  });
  renderMoveRows(false, false);
  const movePill = movePanel.element.querySelector(".nami-plan-move-pill");
  const moveTreeRow = () => movePanel.element.querySelector(".nami-plan-review__rows [data-node-id]");
  const initialCollapsed = moveTreeRow().ariaExpanded === "false";
  movePill.click();
  movePanel.element.querySelector(".nami-file-row__disclosure").click();
  const livePill = movePanel.element.querySelector(".nami-plan-move-pill");
  const liveBadge = livePill.querySelector(".nami-badge");
  const livePath = livePill.querySelector(".nami-plan-move-pill__destination");
  const movedAnnotation = movePanel.element.querySelector(`[data-node-id="${canonicalRow.node_id}"] .nami-plan-row__previous`);
  const renamedAnnotation = movePanel.element.querySelector(`[data-node-id="${renamedRow.node_id}"] .nami-plan-row__previous`);
  const actionStyle = getComputedStyle(movePanel.element.querySelector(".nami-file-state-label"));
  const renameFilename = renamedAnnotation.previousElementSibling;
  const moveStateStyle = (state, pill) => {
    const style = getComputedStyle(pill.querySelector('.nami-badge'));
    const controlStyle = getComputedStyle(pill);
    return { state, background: style.backgroundColor, foreground: style.color,
      border: controlStyle.borderTopColor, focus: controlStyle.boxShadow,
      outline: controlStyle.outlineStyle, outline_width: controlStyle.outlineWidth,
      opacity: style.opacity, control_opacity: controlStyle.opacity };
  };
  const moveStates = [moveStateStyle('rest', livePill),
    ...Object.entries(moveStatePills).map(([state, pill]) => moveStateStyle(state, pill))];
  moveStatePills.pressed.disabled = true;
  moveStates.push(moveStateStyle('disabled', moveStatePills.pressed));
  moveStatePills.pressed.disabled = false;
  const moveEvidence = {
    text_alignment: livePill.querySelector('.nami-plan-move-pill__count').getBoundingClientRect().left
      - renameFilename.getBoundingClientRect().left,
    rename_gap: renamedAnnotation.getBoundingClientRect().left - renameFilename.getBoundingClientRect().right,
    states: moveStates,
    destination: movePill.querySelector(".nami-plan-move-pill__destination").textContent,
    title: movePill.title, revealed_node: revealedNode,
    expanded: moveTreeRow().ariaExpanded,
    checkable: movePanel.element.querySelector(`[data-node-id="${priorRow.node_id}"] .nami-checkbox`) !== null,
    prior_child_visible: movePanel.element.querySelector(`[data-node-id="${priorChild.node_id}"]`) !== null,
    destination_highlighted: movePanel.element.querySelector(`[data-node-id="${destinationRow.node_id}"]`).ariaSelected,
    revealed_destination: destinationRow.node_id,
    prior_action: movePanel.element.querySelector(`[data-node-id="${priorChild.node_id}"] .nami-plan-row__intent`).textContent,
    prior_metadata: movePanel.element.querySelector(`[data-node-id="${priorChild.node_id}"] .nami-file-row__size`).textContent
      + movePanel.element.querySelector(`[data-node-id="${priorChild.node_id}"] .nami-plan-row__modified`).textContent,
    prior_selection_disabled: movePanel.element.querySelector(`[data-node-id="${priorChild.node_id}"] .nami-checkbox`).disabled,
    initial_collapsed: initialCollapsed,
    path_in_badge: livePath.parentElement === liveBadge,
    badge_matches_action_radius: getComputedStyle(liveBadge).borderRadius === actionStyle.borderRadius,
    path_clipped: livePath.scrollWidth > livePath.clientWidth && getComputedStyle(livePath).textOverflow === "ellipsis",
    moved_annotation: movedAnnotation.textContent,
    renamed_annotation: renamedAnnotation.textContent,
    rename_action: movePanel.element.querySelector(`[data-node-id="${renamedRow.node_id}"] .nami-plan-row__intent`).textContent,
    annotations_purple: getComputedStyle(movedAnnotation).color === getComputedStyle(renamedAnnotation).color
      && getComputedStyle(renamedAnnotation).color === getComputedStyle(movePanel.element.querySelector(`[data-node-id="${renamedRow.node_id}"] .nami-file-state-label`)).color,
    hierarchy: moveTask.review.review.window.rows.map((row) => [row.visible_index, row.depth,
      row.parent_visible_index, row.first_child_visible_index, row.position_in_set, row.set_size]),
    row_indexes: [...movePanel.element.querySelectorAll("[data-node-id]")]
      .map((row) => row.id.match(/-row-(\d+)$/)?.[1] ?? null),
    message: movePanel.note.textContent,
  };
  const moveGrid = movePanel.element.querySelector(".nami-file-list__grid");
  const savedNameWidth = moveGrid.style.getPropertyValue("--nami-file-column-name");
  const savedPriorName = renamedRow.prior_name;
  moveGrid.style.setProperty("--nami-file-column-name", "320px");
  renamedRow.prior_name = `${"x".repeat(247)}logo.png`;
  renderMoveRows(true, true);
  const longOriginRow = movePanel.element.querySelector(`[data-node-id="${renamedRow.node_id}"]`);
  const longOrigin = longOriginRow.querySelector(".nami-plan-row__previous");
  const retainedFilename = longOriginRow.querySelector(".nami-file-row__name-text");
  moveEvidence.long_origin_keeps_filename = retainedFilename.clientWidth >= retainedFilename.scrollWidth;
  moveEvidence.long_origin_clipped = longOrigin.clientWidth < longOrigin.scrollWidth
    && getComputedStyle(longOrigin).textOverflow === "ellipsis";
  renamedRow.prior_name = savedPriorName;
  if (savedNameWidth === "") moveGrid.style.removeProperty("--nami-file-column-name");
  else moveGrid.style.setProperty("--nami-file-column-name", savedNameWidth);
  renderMoveRows(true, true);
  renderText(movePanel.note, "Click the move pill to preview revealing its destination. Expand the prior group independently.");
  movePanel.render(moveTask);
  const controlTask = recentTask();
  controlTask.snapshot.sessionState = "active";
  withControlState(controlTask, "running");
  controlTask.review.review.summary.selection_state = "committed";
  controlTask.review.review.window.execution = { ...controlTask.review.review.window.execution, session_id: controlTask.snapshot.sessionId };
  const localCommands = [];
  const controlPanel = recentPanel("Pause / Resume and two-click Cancel preview", controlTask, {
    onControl: (review, action) => {
      localCommands.push(action);
      withControlState(controlTask, action === "pause" ? "paused" : "running");
      renderText(controlPanel.note, action === "cancel"
        ? "Gallery preview canceled. No files were changed; controls are ready to try again."
        : `Gallery preview ${action === "pause" ? "paused" : "resumed"}. No files were changed.`);
      controlPanel.render(controlTask);
    },
  });
  const controlRail = createTaskRail(Object.fromEntries(
    ["onCreate", "onSelect", "onClose", "onRetryUpdates", "onHistory", "onSettings", "onPauseAll", "onResumeAll", "onStopAll", "onCloseFinished"].map(name => [name, () => {}])));
  recentSection.append(controlRail.element);
  const actionGeometry = { plan: {}, inventory: {} };
  function actionSnapshot(action) {
    controlRail.render([controlTask], controlTask.id, null);
    const railCard = controlRail.element.querySelector('.nami-task-rail__row .nami-task-card');
    const button = controlPanel.element.querySelector(`[data-action="${action}"]`);
    const icon = [...button.querySelectorAll(".nami-icon")].find((glyph) => !glyph.hidden);
    const bounds = button.getBoundingClientRect();
    actionGeometry.plan[action] = [bounds.width, bounds.height];
    const titleBounds = controlPanel.element.querySelector(".nami-plan-review__status-title").getBoundingClientRect();
    return { label: button.ariaLabel, text: button.textContent,
      headline_color: getComputedStyle(railCard.querySelector('.nami-task-card__title')).color,
      main_color: getComputedStyle(controlPanel.element.querySelector('.nami-plan-review__status-title')).color,
      card_color: getComputedStyle(railCard).color,
      title_alignment: (bounds.top + bounds.bottom - titleBounds.top - titleBounds.bottom) / 2,
      plan_again_hidden: !controlPanel.element.querySelector('[data-action="plan-again"]').checkVisibility(),
      primary: button.classList.contains("nami-button--primary"), disabled: button.disabled, mask: getComputedStyle(icon).maskImage };
  }
  const pauseStates = [actionSnapshot("pause")];
  controlPanel.element.querySelector('[data-action="pause"]').click();
  pauseStates.push(actionSnapshot("resume"));
  controlPanel.element.querySelector('[data-action="resume"]').click();
  withControlState(controlTask, "pausing");
  controlPanel.render(controlTask);
  pauseStates.push(actionSnapshot("pause"));
  withControlState(controlTask, "running");
  controlPanel.render(controlTask);
  const cancelStates = [actionSnapshot("cancel")];
  const cancelButton = controlPanel.element.querySelector('[data-action="cancel"]');
  cancelButton.click();
  cancelStates.push(actionSnapshot("cancel"));
  const commandsAfterArm = localCommands.length;
  cancelButton.click();
  cancelStates.push(actionSnapshot("cancel"));
  cancelButton.click();
  await new Promise((resolve) => setTimeout(resolve, 5050));
  cancelStates.push(actionSnapshot("cancel"));
  const recentUiEvidence = {
    refusals: refusalEvidence, move: moveEvidence, pause: pauseStates,
    cancel: cancelStates, commands_after_arm: commandsAfterArm,
    commands: [...localCommands], retained_panels: recentSection.querySelectorAll(".nami-plan-review").length,
  };
  controlRail.element.remove();
  localCommands.length = 0;
  renderText(controlPanel.note, "Gallery preview only: Pause switches to Resume. Click Cancel twice within five seconds to preview cancellation.");
  controlPanel.render(controlTask);
  await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  function rectangle(element) {
    const bounds = element.getBoundingClientRect();
    return [bounds.left, bounds.top, bounds.right, bounds.bottom].map((value) => Number(value.toFixed(3)));
  }
  recentUiEvidence.layout = recentPanels.map((panel) => ({
    panel: rectangle(panel), status: rectangle(panel.querySelector(".nami-plan-review__status")),
    viewport: rectangle(panel.querySelector(".nami-plan-review__list")),
    horizontal_scroll: getComputedStyle(panel.querySelector(".nami-plan-review__list")).overflowX,
    controls: [...panel.querySelectorAll('[data-action="execute"], [data-action="plan-again"], [data-action="retry"], [data-action="edit-setup"], [data-action="pause"], [data-action="resume"], [data-action="cancel"]')]
      .filter((control) => control.closest("[hidden]") === null).map(rectangle),
    rows: [...panel.querySelectorAll("[data-node-id]")].map(rectangle),
  }));
  const recallEvidence = {};
  const reviewControls = { insets: {}, actions: actionGeometry, states: Object.values(navigationStates).map((states) => states.map(({control, surface, ordinary}) => [
    getComputedStyle(surface).backgroundColor, getComputedStyle(surface).backdropFilter,
    ["backgroundColor", "color", "borderColor"].every((property) => getComputedStyle(control)[property] === getComputedStyle(ordinary)[property]),
  ])) };
  for (const kind of ["plan", "inventory"]) {
    const fixture = globalThis.__namiGalleryRecall[kind];
    const review = { ...fixture.default, pending: null, message: null, detail: null, queuedSearchQuery: null,
      follow: {hasTarget: true, eligible: true, enabled: false}, action: slot("review-action") };
    if (kind === "plan") review.window = { ...review.window,
      execution: planReviewTask.review.review.window.execution,
      rows: review.window.rows.map((row) => ({ ...row, execution: row.operation_id === null
        ? null : { operation: null, automatic_verification: null, evidence: null } })),
    };
    const task = taskWith(planReviewTask, { taskId: fixture.default.summary.task_id,
      taskKind: kind === "plan" ? "sync-plan" : "inventory", sessionReleased: true,
      requestId: fixture.default.summary.request_id,
      ...(kind === "plan" ? {review} : {inventoryReview: review}) });
    const requests = [];
    let panel;
    const callbacks = { ...planReviewCallbacks, onDetail() {}, onReload() {}, onCheckOutcome() {},
      onRefresh() {}, onVisibility() {}, onStart() {},
      onViewChange(owner, patch) {
        requests.push([...patch.filters]);
        const execution = owner.window.execution;
        Object.assign(owner, fixture.filtered);
        if (kind === "plan") owner.window = { ...owner.window, execution,
          rows: owner.window.rows.map((row) => ({ ...row, execution: row.operation_id === null
            ? null : { operation: null, automatic_verification: null, evidence: null } })),
        };
        panel.render(task);
      },
    };
    panel = kind === "plan" ? createPlanReviewPanel(callbacks) : createInventoryReviewPanel(callbacks);
    panel.element.dataset.gallerySection = `recall_${kind}`;
    panel.element.style.gridColumn = "1 / -1";
    panel.element.style.blockSize = "480px";
    app.append(panel.element);
    panel.render(task);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const before = [...panel.element.querySelectorAll("[data-node-id]")].map((row) => row.dataset.nodeId);
    panel.element.querySelector('[data-action="filter-menu"]').click();
    panel.element.querySelector('[data-filter="recall"]').click();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const indicator = panel.element.querySelector(".nami-file-row__availability");
    const icon = indicator.querySelector(".nami-icon");
    const after = [...panel.element.querySelectorAll("[data-node-id]")].map((row) => row.dataset.nodeId);
    const note = panel.element.querySelector(".nami-plan-review__cloud-advisory");
    recallEvidence[kind] = {
      before_count: before.length, after_count: after.length,
      requested_filter: requests[0]?.join(",") ?? "", matching_row: after[0] === fixture.filtered.window.rows[0].node_id,
      label: indicator.ariaLabel, title: indicator.title, role: indicator.getAttribute("role"),
      decorative_child: icon.ariaHidden, mask: getComputedStyle(icon).maskImage,
      width: icon.getBoundingClientRect().width,
      height: icon.getBoundingClientRect().height,
      gap: indicator.getBoundingClientRect().left - indicator.previousElementSibling.getBoundingClientRect().right,
      no_summary_counter: !panel.element.querySelector(".nami-plan-review__summary").textContent.includes("Not fully"),
      cloud_note: note?.textContent ?? "",
    };
    const floatingStyle = getComputedStyle(panel.element.querySelector(".nami-plan-review__floating-controls"));
    reviewControls.insets[kind] = [parseFloat(floatingStyle.insetBlockEnd), parseFloat(floatingStyle.insetInlineEnd)];
    reviewControls[kind] = [...panel.element.querySelectorAll(".nami-plan-review__floating-control > button")].map((control) => {
      const glyph = control.querySelector(".nami-icon");
      const mask = /^url\(["']?([^"')]+)["']?\)$/.exec(getComputedStyle(glyph).maskImage);
      return [mask === null ? "" : new URL(mask[1], document.baseURI).pathname.split("/").at(-1),
        control.getBoundingClientRect().width, control.getBoundingClientRect().height,
        control.classList.contains("nami-button--primary")];
    });
    if (kind === "inventory") {
      const capture = (action) => {
        const bounds = panel.element.querySelector(`[data-action="inventory-${action}"]`).getBoundingClientRect();
        actionGeometry.inventory[action] = [bounds.width, bounds.height];
      };
      capture("refresh");
      capture("baseline-menu");
      const baselineGroup = panel.element.querySelector(".nami-inventory-review__baseline");
      baselineGroup.scrollIntoView({block: "center"});
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const baselineTrigger = panel.element.querySelector('[data-action="inventory-baseline-menu"]');
      if (baselineTrigger.disabled) throw new Error("Rebaseline specimen requires selected files");
      baselineTrigger.click();
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const baselinePopup = panel.element.querySelector('[role="menu"][aria-label="Baseline actions"]');
      const groupBounds = baselineGroup.getBoundingClientRect();
      const menuBounds = baselinePopup.getBoundingClientRect();
      if (baselinePopup.hidden || Math.abs(groupBounds.width - menuBounds.width) > 1
          || Math.abs(groupBounds.left - menuBounds.left) > 1) {
        throw new Error("Rebaseline menu must match the full split button width and leading edge");
      }
      baselinePopup.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
      panel.render(withControlState(taskWith(task, {sessionState: "active", sessionKind: "verify", sessionReleased: false}), "running"));
      capture("pause");
      capture("cancel");
      panel.render(withControlState(taskWith(task, {sessionState: "active", sessionKind: "verify", sessionReleased: false}), "paused"));
      capture("resume");
      panel.render(task);
    }
  }
  iconEvidence.review_controls = reviewControls;
  galleryMeasurementStep = "calendar_specimens";
  galleryFailureReason = "layout_invariant";
  const { createCalendar } = await import("/calendar.js");
  const calendars = document.createElement("section");
  calendars.dataset.gallerySection = "calendar";
  calendars.style.gridColumn = "1 / -1";
  const calendarHeading = document.createElement("h2");
  renderText(calendarHeading, "Calendar");
  const fields = document.createElement("div");
  fields.style.display = "flex";
  fields.style.flexWrap = "wrap";
  fields.style.gap = "var(--space-3)";
  calendars.append(calendarHeading, fields);
  app.querySelector('[data-gallery-section="calendar"]')?.remove();
  const selectorSection = document.createElement("section");
  selectorSection.dataset.gallerySection = "selector";
  selectorSection.style.gridColumn = "1 / -1";
  const selectorHeading = document.createElement("h2");
  renderText(selectorHeading, "Selector bar");
  const selector = createViewSelector("Gallery view", selectView);
  function selectView(current) {
    selector.render(["History", "Locations", "Database"].map((label) => ({
      id: label.toLowerCase(), label, available: true, current: label.toLowerCase() === current,
    })));
  }
  selectView("history");
  selectorSection.append(selectorHeading, selector.element);
  controlsSection.after(selectorSection, calendars);
  {
    const scroll = document.scrollingElement.scrollTop;
    const applied = [];
    const sample = createCalendar({ range: true, onApply: (...dates) => applied.push(dates.join("/")) });
    fields.append(sample);
    const [trigger, popup] = sample.children;
    const [header, grid, message, footer] = popup.children;
    const [title, previous, next] = header.children;
    const [apply, cancel] = footer.children;
    const cells = () => [...grid.querySelectorAll("button")].filter((cell) => {
      const rect = cell.getBoundingClientRect();
      const bounds = viewport.getBoundingClientRect();
      return rect.top >= bounds.top - 1 && rect.bottom <= bounds.bottom + 1;
    });
    const pick = (text) => cells().find((cell) => cell.textContent === text && !cell.classList.contains("is-outside"));
    trigger.click();
    const box = popup.getBoundingClientRect();
    if (!grid.querySelector('[aria-current="date"]') || !apply.disabled
        || box.left < 0 || box.right > innerWidth || box.top < 0 || box.bottom > innerHeight
        || popup.scrollWidth > popup.clientWidth) throw new Error("calendar opening");
    const viewport = grid.querySelector(".nami-calendar__viewport");
    function scrollToPosition(top) {
      viewport.scrollTop = top;
      viewport.dispatchEvent(new Event("scroll"));
    }
    function scrollBothWays() {
      const original = title.textContent;
      const start = viewport.scrollTop;
      const cell = cells()[4];
      const y = cell.getBoundingClientRect().top;
      scrollToPosition(start + 3);
      if (title.textContent !== original || Math.abs(y - cell.getBoundingClientRect().top - 3) > 1)
        throw new Error("calendar small scroll");
      scrollToPosition(start + viewport.clientHeight * 8);
      if (title.textContent === original || grid.querySelectorAll("button").length > 140
          || !grid.contains(document.activeElement)) throw new Error("calendar scroll forward");
      scrollToPosition(start);
      if (title.textContent !== original) throw new Error("calendar scroll reverse");
    }
    function circle(cell) {
      const face = cell.firstElementChild;
      const rect = face.getBoundingClientRect();
      return getComputedStyle(face).borderRadius === "50%" && rect.width > 0 && Math.abs(rect.width - rect.height) < 1;
    }
    function attached(cell, edge) {
      const strip = getComputedStyle(cell, "::before");
      return circle(cell) && parseFloat(strip[edge]) === 0
        && Math.abs(parseFloat(strip.width) * 2 - cell.getBoundingClientRect().width) < 1;
    }
    if (!circle(grid.querySelector('[aria-current="date"]'))) throw new Error("calendar today");
    scrollBothWays();
    const originalMonth = title.textContent;
    next.click();
    const firstJump = title.textContent;
    next.click();
    if (firstJump === originalMonth || title.textContent === firstJump) throw new Error("calendar double jump");
    previous.click();
    previous.click();
    if (title.textContent !== originalMonth) throw new Error("calendar repeated jumps");
    title.click();
    scrollBothWays();
    const originalYear = title.textContent;
    scrollToPosition(viewport.scrollTop - viewport.clientHeight / 3);
    next.click();
    if (title.textContent === originalYear || viewport.firstElementChild.getAnimations().length)
      throw new Error("calendar jump beyond buffered rows");
    previous.click();
    title.click();
    scrollBothWays();
    const leap = cells().filter((cell) => !cell.classList.contains("is-outside")).map((cell) => Number(cell.textContent))
      .find((year) => new Date(year, 1, 29).getDate() === 29);
    pick(String(leap)).click();
    pick("Feb").click();
    if (cells().length !== 42 || cells().indexOf(pick("1")) !== new Date(leap, 1, 1).getDay())
      throw new Error("calendar weekday");
    const firstDay = pick("1").firstElementChild;
    if (getComputedStyle(firstDay, "::before").content !== '"Feb"'
        || !circle(pick("1")) || firstDay.scrollHeight > firstDay.clientHeight
        || pick("2").firstElementChild.hasAttribute("data-month"))
      throw new Error("calendar month marker");
    pick("29").click();
    pick("26").dispatchEvent(new PointerEvent("pointerenter"));
    if (!apply.disabled || grid.querySelectorAll(".is-preview").length !== 4
        || !attached(pick("26"), "right") || !attached(pick("29"), "left")
        || !message.textContent.includes("end date")) throw new Error("calendar preview");
    next.click();
    const slides = viewport.firstElementChild.getAnimations();
    if (slides.length !== (matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1))
      throw new Error("calendar jump motion");
    await Promise.all(slides.map((animation) => animation.finished));
    pick("2").click();
    if (applied.length || apply.disabled) throw new Error("calendar draft");
    apply.click();
    if (document.activeElement !== trigger || applied[0] !== leap + "-02-29/" + leap + "-03-02")
      throw new Error("calendar commit");
    const saved = trigger.textContent;
    trigger.click();
    previous.click();
    await Promise.all(viewport.firstElementChild.getAnimations().map((animation) => animation.finished));
    pick("4").click();
    popup.dispatchEvent(new Event("cancel", { cancelable: true }));
    if (popup.open || document.activeElement !== trigger || trigger.textContent !== saved || applied.length !== 1)
      throw new Error("calendar dismissal");
    trigger.click();
    pick("23").click();
    pick("21").click();
    if (!attached(pick("21"), "right") || !attached(pick("23"), "left"))
      throw new Error("calendar range endpoints");
    apply.click();
    trigger.click();
    pick("9").click();
    pick("9").click();
    if (grid.querySelector(".is-start, .is-between, .is-end")) throw new Error("single day strip");
    apply.click();
    if (applied[1] !== leap + "-02-21/" + leap + "-02-23" || applied[2] !== leap + "-02-09/" + leap + "-02-09")
      throw new Error("calendar range order");
    trigger.click();
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    if (document.activeElement !== pick("10")) throw new Error("calendar keyboard");
    cancel.click();
    sample.remove();
    const single = createCalendar({ onApply: (...dates) => applied.push(dates.join("/")) });
    fields.append(single);
    single.firstElementChild.click();
    single.querySelector('[aria-current="date"]').click();
    const ring = getComputedStyle(single.querySelector('[aria-current="date"] > span')).boxShadow;
    if (!matchMedia("(forced-colors: active)").matches && (!ring.includes("2px") || !ring.includes("3px")))
      throw new Error("calendar selected today");
    single.querySelector(".nami-button--primary").click();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(applied[3])) throw new Error("single date");
    single.remove();
    fields.append(createCalendar(), createCalendar({ range: true }));
    const bounded = createCalendar({ range: true, min: "2024-02-12", max: "2024-03-06" });
    const example = document.createElement("div");
    renderText(example, "2024-02-12 – 2024-03-06");
    example.append(bounded);
    fields.append(example);
    const [field, dialog] = bounded.children;
    const [label, back, forward] = dialog.firstElementChild.children;
    const enabled = () => dialog.querySelectorAll(".nami-calendar__cell:enabled");
    field.click();
    if (!forward.disabled || back.disabled || enabled().length !== 24) throw new Error("calendar maximum");
    back.click();
    if (!back.disabled || forward.disabled || enabled()[0].textContent !== "12") throw new Error("calendar minimum");
    enabled()[0].click();
    enabled()[3].dispatchEvent(new PointerEvent("pointerenter"));
    if (!dialog.querySelector(".is-preview")) throw new Error("bounded preview");
    const unavailable = dialog.querySelector(".nami-calendar__cell:disabled");
    if (getComputedStyle(unavailable).pointerEvents === "none") throw new Error("disabled hover target");
    unavailable.dispatchEvent(new PointerEvent("pointerenter"));
    if (dialog.querySelector(".is-preview")) throw new Error("preview outside bounds");
    label.click();
    if (enabled().length !== 2) throw new Error("calendar bounded months");
    label.click();
    if (enabled().length !== 1 || enabled()[0].textContent !== "2024") throw new Error("calendar bounded years");
    dialog.lastElementChild.lastElementChild.click();
    const crossing = createCalendar({ min: "2029-12-01", max: "2030-01-31" });
    fields.append(crossing);
    crossing.firstElementChild.click();
    const [crossTitle, crossBack] = crossing.querySelector("dialog").firstElementChild.children;
    crossBack.click();
    crossing.querySelector(".nami-calendar__cell:enabled").click();
    const crossViewport = crossing.querySelector(".nami-calendar__viewport");
    crossViewport.scrollTop = crossViewport.scrollHeight;
    crossViewport.dispatchEvent(new Event("scroll"));
    if (crossTitle.textContent !== "January 2030") throw new Error("scroll to January");
    crossTitle.click();
    if (crossTitle.textContent !== "2030") throw new Error("zoom after scrolling");
    crossTitle.click();
    crossViewport.scrollTop -= 0.75;
    crossViewport.dispatchEvent(new Event("scroll"));
    if (crossTitle.textContent !== "2030 – 2039") throw new Error("fractional decade row");
    crossing.querySelector("dialog").lastElementChild.lastElementChild.click();
    crossing.remove();
    document.scrollingElement.scrollTop = scroll;
  }

  const presetsEvidence = await presetsSpecimens();
  const controlContract = {
    recall_advisory: recallEvidence,
    recent_ui: recentUiEvidence,
    presets: presetsEvidence,
    accent: accentTokens,
    tri_state: {
      aria_checked: mixedCheckbox.getAttribute("aria-checked"),
      indeterminate: mixedCheckbox.indeterminate,
      cue_content: mixedStyle.content,
      unchecked_border: uncheckedCheckboxStyle.borderColor,
      unchecked_border_width: uncheckedCheckboxStyle.borderWidth,
      mixed_background: mixedCheckboxStyle.backgroundColor,
      mixed_foreground: mixedCheckboxStyle.color,
      mixed_border: mixedCheckboxStyle.borderColor,
      mixed_border_width: mixedCheckboxStyle.borderWidth,
      mixed_mask: mixedStyle.maskImage,
      mixed_size: `${mixedStyle.width} ${mixedStyle.height}`,
      checked_mask: getComputedStyle(checkedCheckbox, "::after").maskImage,
      checked_size: `${getComputedStyle(checkedCheckbox, "::after").width} ${getComputedStyle(checkedCheckbox, "::after").height}`,
    },
    dialog_exit: dialogExit,
    confirmation_preview: confirmationPreviewEvidence,
    about_notices: aboutNoticesEvidence,
    diagnostic_layout: diagnosticLayoutEvidence,
    inventory_panel: inventoryPanelEvidence,
    minimum_window: minimumWindowEvidence,
    segmented: (() => {
      galleryMeasurementStep = "segmented_state";
      galleryFailureReason = "segmented_state_invariant";
      const selected = document.querySelector(
        "#gallery-control-segmented_control-rest",
      );
      const group = selected?.parentElement;
      const unselected = group?.querySelector(
        '.nami-segmented__item[aria-checked="false"]',
      );
      if (
        !(selected instanceof HTMLButtonElement)
        || !(group instanceof HTMLElement)
        || !(unselected instanceof HTMLButtonElement)
      ) {
        throw new TypeError("segmented state specimen is unavailable");
      }
      return {
        group_role: group.getAttribute("role"),
        selected_role: selected.getAttribute("role"),
        selected_checked: selected.getAttribute("aria-checked"),
        unselected_role: unselected.getAttribute("role"),
        unselected_checked: unselected.getAttribute("aria-checked"),
      };
    })(),
    combobox: comboboxEvidence,
    task_rail: {
      samples: taskSamples,
      headline_layout: headlineLayout,
      card_count: taskCards.length,
      outside_content_card: taskCards.every(
        (task) => task.closest(".nami-card") === null,
      ),
      left_of_work: taskRailBounds.right <= planBounds.left + 0.5,
      selected_count: galleryRail.element.querySelectorAll(
        '.nami-task-card[aria-selected="true"]',
      ).length,
      current_count: galleryRail.element.querySelectorAll(
        '.nami-task-card[aria-current="page"]',
      ).length,
      selected_current_same_card: selectedTaskCard === currentTaskCard,
      transparent_boundaries: taskCards.every((task) => {
        const style = getComputedStyle(task);
        return style.borderStyle === "none" || parseFloat(style.borderWidth) === 0;
      }),
      selected_marker_width: parseFloat(
        getComputedStyle(selectedTaskCard, "::before").width,
      ),
      selected_marker_height: parseFloat(
        getComputedStyle(selectedTaskCard, "::before").height,
      ),
      current_marker_width: parseFloat(
        getComputedStyle(currentTaskCard, "::before").width,
      ),
      current_marker_height: parseFloat(
        getComputedStyle(currentTaskCard, "::before").height,
      ),
      rest_marker_content: getComputedStyle(taskCards[1], "::before").content,
      selected_marker_background: getComputedStyle(
        selectedTaskCard,
        "::before",
      ).backgroundColor,
    },
    file_list: planEvidence,
    integrity_list: integrityEvidence,
  };

  optionStatePopup.remove();

  galleryStage = "report";
  galleryMeasurementStep = "report_assembly";
  galleryFailureReason = "report_invariant";
  // The preview must still show the states measured before the minimum-window test.
  for (const sample of controls) {
    if (!sample.control.startsWith("button")) continue;
    const button = document.getElementById(`gallery-control-${sample.control}-${sample.state}`);
    const style = getComputedStyle(button);
    if (style.backgroundColor !== sample.background || style.outlineStyle !== sample.outline_style
        || style.color !== sample.foreground || style.borderColor !== sample.border) {
      throw new Error("gallery button state lost after measuring the shell");
    }
  }
  for (const section of [controlsSection, inventory]) {
    if (section.scrollWidth > section.clientWidth + 1) throw new Error("gallery samples overflow");
  }
  const sectionBounds = [...app.querySelectorAll(":scope > [data-gallery-section]")]
    .map((section) => section.getBoundingClientRect());
  for (const [index, bounds] of sectionBounds.entries()) {
    if (sectionBounds.slice(index + 1).some((other) =>
      Math.min(bounds.right, other.right) - Math.max(bounds.left, other.left) > 1
      && Math.min(bounds.bottom, other.bottom) - Math.max(bounds.top, other.top) > 1)) {
      throw new Error("gallery specimen sections overlap");
    }
  }
  const reportParts = [
    { name: "lifecycles", value: lifecycles },
    { name: "intents", value: intents },
  ];
  for (let offset = 0; offset < controls.length; offset += CONTROL_REPORT_CHUNK_ROWS) {
    reportParts.push({
      name: "controls",
      value: controls.slice(offset, offset + CONTROL_REPORT_CHUNK_ROWS),
    });
  }
  reportParts.push(
    { name: "lifecycle_progress", value: lifecycleProgress },
    { name: "diagnostic_layout", value: controlContract.diagnostic_layout },
    { name: "inventory_panel", value: controlContract.inventory_panel },
    { name: "about_notices", value: controlContract.about_notices },
    { name: "integrity_list", value: controlContract.integrity_list },
    { name: "control_contract", value: Object.fromEntries(Object.entries(controlContract)
      .filter(([name]) => !["diagnostic_layout", "inventory_panel", "about_notices", "integrity_list"].includes(name))) },
    {
      name: "motion",
      value: Object.freeze({
        nonessential_max_ms: nonessentialMax,
        indeterminate_iteration_count: indeterminateIterationCount,
      }),
    },
    { name: "icons", value: iconEvidence },
  );
  for (const [sequence, part] of reportParts.entries()) {
    await dispatchInteractive(
      "test_report",
      Object.freeze({
        phase: "part",
        sequence,
        name: part.name,
        value: part.value,
      }),
      validAccepted,
    );
  }
  await dispatchInteractive(
    "test_report",
    Object.freeze({
      phase: "complete",
      mode,
      media: Object.freeze({
        dark,
        forced,
        reduced,
        hdr: matchMedia("(dynamic-range: high)").matches,
        advanced_color: document.documentElement.dataset.advancedColor === "true",
      }),
      cosmetic: cosmeticEvidence,
      part_count: reportParts.length,
    }),
    validAccepted,
  );
  gallerySettled = true;
  for (const control of feedbackButtons) control.disabled = false;
  if (galleryWatchdog !== null) clearTimeout(galleryWatchdog);
  renderText(status, `Gallery ${mode} complete`);

  async function dialogExitEvidence() {
    const dialog = document.createElement("dialog");
    dialog.className = "nami-dialog";
    renderText(dialog, "Dialog exit evidence");
    app.append(dialog);
    dialog.showModal();
    await new Promise((resolve) =>
      requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const duration = durationMilliseconds(
      getComputedStyle(dialog).transitionDuration,
    );
    await new Promise((resolve) => setTimeout(resolve, duration + 50));
    const openOpacity = parseFloat(getComputedStyle(dialog).opacity);
    dialog.dataset.closing = "true";
    await new Promise((resolve) => setTimeout(resolve, duration + 50));
    const closingOpacity = parseFloat(getComputedStyle(dialog).opacity);
    const retainedWhileClosing = dialog.open;
    dialog.close();
    const closed = !dialog.open;
    dialog.remove();
    return {
      opened: openOpacity > 0.99,
      retained_while_closing: retainedWhileClosing,
      faded: closingOpacity < 0.01,
      closed,
    };
  }

  async function measureConfirmationPreview() {
    const dialog = confirmationPreview.element;
    const initiallyClosed = !dialog.open;
    async function waitForClose() {
      for (let frame = 0; frame < 120; frame += 1) {
        if (!dialog.open) return;
        await new Promise((resolve) => requestAnimationFrame(resolve));
      }
      throw new Error("gallery confirmation preview did not close");
    }
    previewButton.focus();
    previewButton.click();
    const openedFromButton = dialog.open && dialog.matches(":modal");
    const backgroundInert = app.inert && document.querySelector("#theme-options").inert;
    const scrollRoot = document.scrollingElement;
    const scrollableGallery = scrollRoot.scrollHeight > innerHeight + 100;
    const beforeWheel = scrollRoot.scrollTop;
    for (const target of ["content", "backdrop"]) {
      galleryFailureReason = "native_wheel_pending";
      globalThis.__namiGalleryWheelTarget = null;
      await dispatchInteractive(
        "test_report", Object.freeze({ phase: "preview_wheel", target }), validAccepted,
      );
      for (let frame = 0; globalThis.__namiGalleryWheelTarget !== target; frame += 1) {
        if (frame === 300) throw new Error("native gallery wheel input did not complete");
        await new Promise((resolve) => requestAnimationFrame(resolve));
      }
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    }
    galleryFailureReason = "dialog_invariant";
    const wheelBlocked = scrollableGallery && scrollRoot.scrollTop === beforeWheel;
    dialog.querySelector("[data-cancel-execution]").click();
    await waitForClose();
    const cancelClosed = !app.inert && !document.querySelector("#theme-options").inert
      && previewResult.textContent === "Preview canceled. No files were changed.";
    const cancelFocus = document.activeElement === previewButton;
    previewButton.click();
    dialog.querySelector("[data-confirm-execution]").click();
    await waitForClose();
    return {
      initially_closed: initiallyClosed,
      opened_from_button: openedFromButton,
      background_inert: backgroundInert,
      cancel_closed: cancelClosed,
      confirm_closed: !app.inert && !document.querySelector("#theme-options").inert
        && previewResult.textContent === "Preview confirmed. No files were changed.",
      focus_restored: cancelFocus && document.activeElement === previewButton,
      wheel_blocked: wheelBlocked,
    };
  }

  async function measureAboutNotices() {
    const dialog = aboutPreview.element;
    const page = document.scrollingElement;
    let escapeKeydowns = 0;
    let cancelEvents = 0;
    const observeEscape = (event) => {
      if (event.key === "Escape") escapeKeydowns += 1;
    };
    const observeCancel = () => { cancelEvents += 1; };
    dialog.addEventListener("keydown", observeEscape);
    dialog.addEventListener("cancel", observeCancel);
    async function nativeInput(target) {
      globalThis.__namiGalleryWheelTarget = null;
      galleryFailureReason = "native_wheel_pending";
      await dispatchInteractive("test_report", Object.freeze({phase: "preview_wheel", target}), validAccepted);
      for (let frame = 0; globalThis.__namiGalleryWheelTarget !== target; frame += 1) {
        if (frame === 300) throw new Error("native About input did not complete");
        await new Promise((resolve) => requestAnimationFrame(resolve));
      }
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      galleryFailureReason = "dialog_invariant";
    }
    async function closed() {
      for (let frame = 0; frame < 120; frame += 1) {
        if (!dialog.open) return;
        await new Promise((resolve) => requestAnimationFrame(resolve));
      }
      if (escapeKeydowns === 0) {
        throw new Error("Native Escape keydown did not reach the About dialog");
      }
      if (cancelEvents === 0) {
        throw new Error("Native Escape did not request About cancellation");
      }
      throw new Error("About notice did not close");
    }
    const result = {};
    for (const [index, name] of ["license", "acknowledgements"].entries()) {
      const button = aboutButtons[index];
      button.focus();
      button.click();
      await Promise.allSettled(dialog.getAnimations()
        .filter((animation) => Number.isFinite(animation.effect?.getComputedTiming().endTime))
        .map((animation) => animation.finished));
      await new Promise((resolve) => requestAnimationFrame(resolve));
      const body = dialog.querySelector(".nami-about-dialog__body");
      const close = dialog.querySelector("button");
      const footerBefore = close.getBoundingClientRect();
      const texts = [...body.querySelectorAll("pre")];
      const expected = index === 0 ? [legalContent.NAMI_LICENSE]
        : legalContent.OPEN_SOURCE_ACKNOWLEDGEMENTS.notices;
      const opened = dialog.open && dialog.matches(":modal") && document.activeElement === close;
      const textExact = texts.length === expected.length && texts.every((value, position) =>
        value.textContent === expected[position].text);
      const selection = getSelection();
      const range = document.createRange();
      const sample = /\S[^\r\n]{19,39}/.exec(expected[0].text);
      if (sample === null) throw new Error("Notice specimen requires a visible selection sample");
      const textNode = texts[0].firstChild;
      range.setStart(textNode, sample.index);
      range.setEnd(textNode, sample.index + sample[0].length);
      selection.removeAllRanges();
      selection.addRange(range);
      const selectable = selection.toString() === sample[0] && selection.anchorNode === textNode
        && getComputedStyle(body).userSelect === "text";
      selection.removeAllRanges();
      const pageBefore = page.scrollTop;
      const backgroundInert = app.inert && document.querySelector("#theme-options").inert;
      if (index === 0) {
        await nativeInput("about-tab");
        result.focus_contained = document.activeElement === body && dialog.contains(document.activeElement);
        await nativeInput("about-scroll");
        result.internal_wheel = body.scrollTop > 0;
        await nativeInput("about-backdrop");
      }
      body.scrollTop = body.scrollHeight;
      const footerAfter = close.getBoundingClientRect();
      result[name] = {
        opened, text_exact: textExact, selectable,
        internally_scrollable: body.scrollTop > 0 && body.scrollTop + body.clientHeight >= body.scrollHeight - 1,
        close_fixed: Math.abs(footerAfter.top - footerBefore.top) < 1 && footerAfter.bottom <= innerHeight,
        background_blocked: backgroundInert && page.scrollTop === pageBefore,
        no_underline: getComputedStyle(button).textDecorationLine === "none",
      };
      if (index === 0) await nativeInput("about-escape");
      else {
        close.focus();
        await nativeInput("about-enter");
      }
      await closed();
      if (index === 0 && (escapeKeydowns !== 1 || cancelEvents !== 1)) {
        throw new Error("About keyboard close requires one native Escape keydown and cancel event");
      }
      result[name].closed = !app.inert && !document.querySelector("#theme-options").inert;
      result[name].focus_restored = document.activeElement === button;
    }
    dialog.removeEventListener("keydown", observeEscape);
    dialog.removeEventListener("cancel", observeCancel);
    return result;
  }

  // Presets (M2-B13b): the real Setup card in its states and edit mode, each
  // on its own gallery store, so no command reaches the host and no presets
  // file is read or written. A change in the manual gallery changes only that
  // store's listing. Building the section again disposes the previous cards.
  async function presetsSpecimens() {
    galleryMeasurementStep = "presets_specimens";
    galleryFailureReason = "layout_invariant";
    const { createPresetsCard } = await import("/presets.js");
    const previous = app.querySelector(':scope > [data-gallery-section="presets"]');
    previous?.galleryDispose();
    previous?.remove();
    const scrollRoot = document.scrollingElement;
    const scrollTop = scrollRoot.scrollTop;
    const LOCATIONS = { sync: ["source", "target"], inventory: ["root"] };
    const plain = { deletion_policy: "trash", trash_on_update: false, preserve_created: false, preserve_acl: false,
      propagate_source_casing: false, verify_after_execute: false, filter_count: 0 };
    const preset = (name, kind, ...paths) => kind === "sync"
      ? { name, kind, source: paths[0], target: paths[1], root: null, flags: plain }
      : { name, kind, source: null, target: null, root: paths[0], flags: null };
    const online = ["online", "resolved"];
    function galleryStore(listing, presets = [], shown = {}) {
      const listeners = new Set();
      const notify = () => listeners.forEach((listener) => listener());
      const reply = (disposition, name = null, setAside = null) =>
        ({ disposition, reason: null, name, set_aside: setAside });
      const refused = (reason) => ({ disposition: "refused", reason, name: null, set_aside: null });
      const taken = (name) => presets.some((item) => item.name === name);
      async function change(next, result) {
        presets = next;
        listing = "ready";
        notify();
        return result;
      }
      const save = async (made) => taken(made.name) ? refused("name-taken")
        : change([...presets, made], reply("saved", made.name));
      return Object.freeze({
        subscribe(listener) {
          listeners.add(listener);
          return () => listeners.delete(listener);
        },
        get listing() { return listing; },
        get presets() { return presets; },
        read: () => notify(),
        locationsOf: (item) => LOCATIONS[item.kind].map((location) => {
          const [availability, state] = shown[item.name]?.[location] ?? online;
          return { location, availability, state,
            volume_serial: location === "target" ? "901ACDF0" : "5E36F328",
            volume_label: state === "resolved" && location !== "target" ? "Windows" : null };
        }),
        refresh: () => notify(),
        apply: async (name) => {
          const found = presets.find((item) => item.name === name);
          return { disposition: "applied", reason: null, preset: found,
            source: null, target: null, root: null, options: found.kind === "sync" ? {} : null,
            ...Object.fromEntries(LOCATIONS[found.kind].map((location) => [location, { state: "resolved" }])) };
        },
        saveSync: (name) => save(preset(name, "sync", "Documents", "Backup\\Documents")),
        saveInventory: (name) => save(preset(name, "inventory", "Pictures")),
        rename: async (name, newName) => taken(newName) ? refused("name-taken")
          : change(presets.map((item) => item.name === name ? { ...item, name: newName } : item),
            reply("renamed", newName)),
        remove: async (name) => change(presets.filter((item) => item.name !== name), reply("deleted")),
        recover: async () => change([], reply("set-aside", null, "presets.json.damaged-20261215T093000Z")),
      });
    }

    const section = document.createElement("section");
    section.dataset.gallerySection = "presets";
    section.style.gridColumn = "1 / -1";
    const heading = document.createElement("h2");
    renderText(heading, "Presets");
    const disposers = [];
    section.galleryDispose = () => disposers.splice(0).forEach((dispose) => dispose());
    // Setup's [hidden] rule belongs to its page, so its specimens sit in one.
    const setupRow = document.createElement("div");
    setupRow.className = "nami-setup";
    setupRow.style.display = "flex";
    setupRow.style.flexWrap = "wrap";
    setupRow.style.alignItems = "flex-start";
    setupRow.style.gap = "var(--space-4)";
    section.append(heading, setupRow);
    app.append(section);
    function specimen(row, label, width, element) {
      const figure = document.createElement("div");
      const caption = document.createElement("h3");
      figure.dataset.galleryPreset = label;
      figure.style.inlineSize = `min(100%, ${width})`;
      renderText(caption, label);
      figure.append(caption, element);
      row.append(figure);
    }
    const context = (kind) => ({
      visible: true, editable: true, kind,
      model: { revision: 0, source: { text: "C:\\Documents" }, target: { text: "D:\\Backup\\Documents" } },
      source: { state: "resolved", purpose: kind === "sync" ? "source" : "inventory", choice_id: "gallery-source" },
      target: kind === "sync" ? { state: "resolved", purpose: "target", choice_id: "gallery-target" } : null,
      options: kind === "sync" ? {} : null,
    });
    function setupCard(label, store, kind = "sync") {
      const card = createPresetsCard({ onApplyPreset: () => true, onApplied: () => {}, store });
      disposers.push(card.dispose);
      specimen(setupRow, label, "36rem", card.element);
      card.element.before(card.saveAs);
      card.render(context(kind));
      return card.element;
    }
    // Edit mode, with a row's rename or delete open.
    function editingCard(label, presets, open = null) {
      const element = setupCard(label, galleryStore("ready", presets));
      element.querySelector(".nami-presets__edit").click();
      if (open === "rename") element.querySelector(".nami-presets__rename").click();
      if (open === "delete") element.querySelectorAll(".nami-presets__delete")[1].click();
      return element;
    }
    const settle = () => new Promise((resolve) => setTimeout(resolve, 0));
    const daily = { ...preset("Daily backup for family photos", "sync", "Documents", "Backup\\Documents"),
      flags: { ...plain, verify_after_execute: true, preserve_created: true, filter_count: 2 } };
    // Every option on, including a two-digit count.
    const offsite = { ...preset("Offsite copy", "sync", "Projects", "Offsite\\Projects"), flags: {
      deletion_policy: "additive", trash_on_update: true, preserve_created: true, preserve_acl: true,
      propagate_source_casing: true, verify_after_execute: true, filter_count: 64 } };
    const specimens = { setup: [] };

    setupCard("Setup: empty (Sync)", galleryStore("ready"));
    setupCard("Setup: empty (Integrity)", galleryStore("ready"), "inventory");
    setupCard("Setup: listed availability", galleryStore("ready", [
      daily, offsite,
      preset("Laptop sync", "sync", "Users\\Public\\Desktop\\Photos\\Family archive\\2026", "Laptop\\Desktop"),
      { ...preset("Shared drive", "sync", "Team", "Shared\\Team"), flags: { ...plain, filter_count: 1 } },
      preset("Old archive", "sync", "Archive", "Cold\\Archive"),
    ], {
      "Offsite copy": { source: online, target: ["offline", "missing"] },
      "Laptop sync": { source: ["checking", null], target: ["checking", null] },
      "Shared drive": { source: ["unavailable", "ambiguous"], target: online },
      "Old archive": { source: ["unknown", null], target: ["unknown", null] },
    }));
    setupCard("Setup: marked name, volume root", galleryStore("ready", [
      preset("Report‮txt.exe", "inventory", ""),
    ]), "inventory");
    const naming = setupCard("Setup: Save preset refused", galleryStore("ready", [daily]));
    naming.parentElement.querySelector(".nami-presets__save-as").click();
    naming.querySelector(".nami-presets__name").value = daily.name;
    naming.querySelector(".nami-presets__name-save").click();
    setupCard("Setup: damaged", galleryStore("damaged"));
    const recovered = setupCard("Setup: after recovery", galleryStore("damaged"));
    recovered.querySelector(".nami-presets__recover").click();
    setupCard("Setup: newer version", galleryStore("newer-version"));
    setupCard("Setup: unavailable", galleryStore("unavailable"));

    editingCard("Setup: edit mode", [daily, offsite]);
    editingCard("Setup: edit mode, rename open", [daily, offsite], "rename");
    editingCard("Setup: edit mode, delete confirmation", [daily, offsite], "delete");
    await settle();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    document.activeElement?.blur();
    scrollRoot.scrollTop = scrollTop;

    const shownText = (element) => element.checkVisibility() ? element.textContent : "";
    const joined = (elements) => [...elements].map((element) => element.textContent).join(" | ");
    const folderLines = (row) => {
      const paths = joined(row.querySelectorAll(".nami-presets__path"));
      for (const part of row.querySelectorAll(".nami-presets__volume > span")) {
        if (getComputedStyle(part).whiteSpace !== "pre") throw new Error("Preset volume spacing collapsed");
      }
      for (const badge of row.querySelectorAll(".nami-presets__volume")) {
        const style = getComputedStyle(badge);
        const label = badge.firstElementChild;
        const serial = getComputedStyle(badge.lastElementChild);
        if (style.backgroundColor === "rgba(0, 0, 0, 0)" || parseFloat(style.borderRadius) === 0
            || badge.lastElementChild.scrollWidth > badge.lastElementChild.clientWidth + 1
            || !serial.fontFamily.includes("monospace") || getComputedStyle(label).fontFamily !== serial.fontFamily
            || parseFloat(style.marginInlineEnd) !== 2
            || parseFloat(getComputedStyle(label).marginInlineEnd) !== (label.textContent ? 2 : 0)) {
          throw new Error("Expected a spaced monospace volume badge");
        }
      }
      if (paths.includes("Family archive")) {
        const start = row.querySelector(".nami-presets__path-start");
        const end = row.querySelector(".nami-presets__path-end");
        if (start.scrollWidth <= start.clientWidth || getComputedStyle(start).textOverflow !== "ellipsis"
            || Math.abs(end.lastElementChild.getBoundingClientRect().right - end.getBoundingClientRect().right) > 1) {
          throw new Error("Expected middle clipping with the final folder visible");
        }
      }
      const flags = row.querySelector(".nami-presets__flags");
      if (!flags) return paths;
      const [source, target] = row.querySelectorAll(".nami-presets__volume");
      if (source.getBoundingClientRect().bottom >= target.getBoundingClientRect().top) {
        throw new Error("Preset volume badges touch");
      }
      const bounds = flags.getBoundingClientRect();
      const cell = flags.parentElement.getBoundingClientRect();
      const icons = [...flags.querySelectorAll(".nami-icon")].map(icon => icon.getBoundingClientRect());
      if (icons.length !== 4 || icons.some((icon, i) => Math.abs(icon.width - 16) > 1
          || (i && Math.abs(icon.left - icons[i - 1].right - 6) > 1))
          || Math.abs(bounds.top + bounds.bottom - cell.top - cell.bottom) > 2
          || Math.abs(cell.right - bounds.right - 8) > 1) throw new Error("Preset indicator alignment");
      return paths + " | " + flags.title;
    };
    function rowEvidence(row) {
      const name = row.querySelector(".nami-presets__name-value");
      if (Math.abs(row.firstElementChild.getBoundingClientRect().width - 160) > 1) {
        throw new Error("Preset name column width");
      }
      if (name.checkVisibility() && name.textContent === daily.name
          && Math.abs(name.getBoundingClientRect().height - 2 * parseFloat(getComputedStyle(name).lineHeight)) > 1) {
        throw new Error("Long preset name should wrap to two lines");
      }
      if (row.classList.contains("nami-presets__row")) {
        return [
          row.querySelector(".nami-presets__name-value").textContent,
          folderLines(row),
          joined(row.querySelectorAll(".nami-setup__availability")),
          row.title,
        ];
      }
      // An edit row: its name, new name or delete question; its folders; its
      // shown actions, an icon button by its accessible name; its tooltip.
      const input = row.querySelector(".nami-presets__new-name");
      const question = row.querySelector(".nami-presets__question");
      return [
        input.checkVisibility() ? input.value
          : question.checkVisibility() ? question.textContent : row.querySelector(".nami-presets__name-value").textContent,
        folderLines(row),
        [...row.querySelector(".nami-presets__edit-actions").children].filter((control) => control.checkVisibility())
          .map((control) => control.textContent || control.getAttribute("aria-label")).join(" | "),
        row.title,
      ];
    }
    // Edit presets: whether it is pressed, and whether it is painted with the
    // accent fill (forced colors included), as a pressed chip is.
    const accent = document.createElement("span");
    accent.style.cssText = "background: var(--color-accent-fill); forced-color-adjust: none;";
    setupRow.append(accent);
    const accentFill = getComputedStyle(accent).backgroundColor;
    accent.remove();
    const editToggle = (figure) => {
      const toggle = figure.querySelector(".nami-presets__edit");
      // Its pressed fill fades in; read where the fade ends.
      for (const animation of toggle.getAnimations()) animation.finish();
      // The forced-colors mode here emulates the media query only, so the
      // fill's exemption from forcing is read as declared.
      const style = getComputedStyle(toggle);
      const kept = !matchMedia("(forced-colors: active)").matches || style.forcedColorAdjust === "none";
      return [toggle.getAttribute("aria-pressed") === "true", style.backgroundColor === accentFill && kept];
    };
    for (const [group, row] of [["setup", setupRow]]) {
      for (const figure of row.children) {
        if (figure.dataset.galleryPreset.startsWith("Setup: empty")) {
          const table = figure.querySelector(".nami-presets__table");
          if (!table.checkVisibility() || table.querySelectorAll(".nami-data-table__row--filler").length !== 5) {
            throw new Error("Expected a visible empty preset table");
          }
        }
        if (matchMedia("(forced-colors: none)").matches) {
          const stripes = [...figure.querySelectorAll(".nami-data-table__row")]
            .filter((item) => item.checkVisibility()).map((item) => getComputedStyle(item).backgroundColor);
          if (stripes.some((fill, index) => index > 0 && fill === stripes[index - 1])) {
            throw new Error(`Repeated preset stripe in ${figure.dataset.galleryPreset}`);
          }
        }
        specimens[group].push({
          label: figure.dataset.galleryPreset,
          state: shownText(figure.querySelector(".nami-presets__state")),
          status: shownText(figure.querySelector(".nami-presets__status")),
          recover: figure.querySelector(".nami-presets__recover").checkVisibility(),
          naming: figure.querySelector(".nami-presets__name-row").checkVisibility(),
          edit: editToggle(figure),
          rows: [...figure.querySelectorAll(".nami-presets__row, .nami-presets__edit-row")]
            .filter((element) => element.checkVisibility()).map(rowEvidence),
        });
      }
    }
    return specimens;
  }
})().catch(reportFailure);
