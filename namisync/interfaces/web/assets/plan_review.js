import { focusedIndex, focusedNode, highlightedRow, stagedRow } from "./row_highlight.js";
import * as record from "./task_record.js";
import { createTableHeader, createTree, selectPaintedRow } from "./data_table.js";
import { decoratePlanRow, updatePlanRowExecution } from "./plan.js";
import { createIcon } from "./icons.js";
import {
  cellText, createReviewSurface, controlNotice, recoveryNotice, stopNotice, lifecycleAdvice, lifecycleGuidance, lifecycleTitle, loadingFacts,
  NO_MATCH_MESSAGE, sessionSubject,
} from "./review_surface.js";
import { formatByteCount, formatLocalDateTime } from "./format.js";
import { formatFilesystemPath, joinDistinctText, renderFilesystemText, renderText, updateText, visibleFilesystemText } from "./render.js";
import {
  canceledUnrun,
  changeSetupAdvice,
  endedRunStatement,
  executionHeadline,
  executionLabel,
  isCapacityOnlyExecution,
  isTerminalState,
  planningEnded,
  planReviewRefusal,
  progressFacts,
  projectActiveOperationProgress,
  recordingAxes,
  recordingIssues,
  restartAdvice,
  restartOffers,
  selectTaskExecution,
  snapshotProgress,
  startAgainNotice,
  stopTarget,
  taskControls,
  taskStatusDigest,
  taskWording,
  terminalStatusLine,
  completionText,
  endedOutcome,
  linkedVerifyOutcome,
  progressLifecycle,
} from "./task_status.js";
import { cause, wording } from "./causes.js";

const planStartRecovery = (task) => record.planCommandRecovery(task) ?? record.startRecovery(task);
const FILTERS = Object.freeze([
  "copy", "mkdir", "move", "rename", "update", "move_update", "trash", "delete",
  "error", "unsupported", "blocked", "noop", "notice", "recall",
]);
const ROW_HEIGHT = 24;
const DISPLAY_LABELS = Object.freeze({
  all: "All", copy: "Copy", move: "Move", update: "Update", remove: "Remove",
  error: "Error", noop: "No change", notice: "Notice", mkdir: "Create folder",
  recase: "Recase", rename: "Rename", move_update: "Move + update", trash: "Move to trash",
  delete: "Delete", unsupported: "Unsupported", blocked: "Blocked",
  recall: "Remote files",
});
const REASON_LABELS = Object.freeze({
  source_only: "Only in source", metadata_match: "Metadata matches",
  metadata_changed: "File metadata changed", identity_rename: "Moved file",
  identity_rename_changed: "Moved file with changed metadata",
  required_directory: "Required folder",
  target_only: "Only in target", directory_cleanup: "Remove unneeded folder",
  unsupported: "Unsupported item", case_mismatch: "Name casing differs",
  unicode_normalization_mismatch: "Unicode name normalization differs",
  case_collision: "Conflicting name casing", type_collision: "File/folder conflict",
  policy_collision: "Naming policy conflict", destination_collision: "Destination conflict",
  blocked_dependency: "Required operation is blocked",
  "blocked-dependency": "Required operation is blocked",
  "blocked-correspondence": "File matching is blocked",
  "incomplete-scan": "Scan incomplete", "user-deselected": "Deselected",
});
// Only redundant low-risk operation reasons are hidden; new values stay visible.
const HIDDEN_REASONS = new Set([
  "source_only", "metadata_match", "identity_rename", "required_directory",
]);
const displayLabel = (value) => Object.prototype.hasOwnProperty.call(DISPLAY_LABELS, value) ? DISPLAY_LABELS[value] : value;
const reasonLabel = (value) => Object.prototype.hasOwnProperty.call(REASON_LABELS, value) ? REASON_LABELS[value] : value;

function modifiedText(mtime) {
  if (mtime === null) return null;
  return formatLocalDateTime(Number(BigInt(mtime) / 1000000n)) ?? null;
}

const isNoChange = (operation) => operation?.result === "skipped" && operation.reason === "noop";

function sameRowStructure(first, second, ignored = null) {
  const keys = Object.keys(first);
  return keys.length === Object.keys(second).length && keys.every((key) => key === "execution" || key === ignored
    || first[key] === second[key] || (first[key] !== null && typeof first[key] === "object"
      && JSON.stringify(first[key]) === JSON.stringify(second[key])));
}

function operationLifecycle(operation) {
  if (operation === null) return null;
  if (operation.result === "succeeded"
    || (operation.result === "skipped" && operation.reason === "noop")) return "completed";
  if (operation.result === "skipped") return "skipped";
  if (operation.result === "canceled") return "canceled";
  if (operation.result === "deferred") return "incomplete";
  if (operation.result === "failed" && operation.reason === "disk-capacity") return "capacity";
  if (operation.result === "failed" || operation.result === "blocked") return "failed";
  return null;
}

export function projectExecutionRow(execution) {
  if (execution === null) return { lifecycle: null, intent: null, checksum: null, notes: [] };
  const operation = execution.operation;
  const automatic = execution.automatic_verification;
  const evidence = execution.evidence;
  const lifecycle = operationLifecycle(operation);
  const notes = [];
  if (operation !== null) {
    notes.push(isNoChange(operation) ? "Operation: No change"
      : `Operation: ${executionLabel(operation.result)}${operation.reason === null ? "" : ` (${executionLabel(operation.reason)})`}`);
    if (operation.recording !== "ok") {
      notes.push(`Recording: ${executionLabel(operation.recording)}${operation.recording_reason === null ? "" : ` (${executionLabel(operation.recording_reason)})`}`);
    }
    if (operation.detail_omitted_count > 0) notes.push(`${operation.detail_omitted_count} operation details omitted`);
  }
  if (automatic !== null) {
    notes.push(`Automatic verification: ${executionLabel(automatic.result)}${automatic.reason === null ? "" : ` (${executionLabel(automatic.reason)})`}`);
    if (automatic.recording !== "ok") notes.push(`Verification recording: ${executionLabel(automatic.recording)}`);
    if (automatic.detail_omitted_count > 0) notes.push(`${automatic.detail_omitted_count} verification details omitted`);
  }
  if (evidence !== null) notes.push(`Stored evidence: ${executionLabel(evidence.state)}`);
  return {
    lifecycle,
    intent: operation === null ? null : isNoChange(operation) ? "No change"
      : lifecycle === "completed" ? "Completed" : executionLabel(operation.result),
    checksum: evidence?.content?.digest?.slice(0, 8) ?? null,
    notes,
  };
}

export function projectExecutionSummary(execution) {
  const result = execution.result;
  if (result === null) {
    return execution.session_id === null
      ? { title: null, status: null }
      : { title: "Execution in progress", status: "executing" };
  }
  if (result.disposition === "unrun" && !canceledUnrun(result)) return { title: executionHeadline(result), status: "error" };
  const capacityOnly = isCapacityOnlyExecution(execution);
  if (capacityOnly) return { title: executionHeadline(result, capacityOnly), status: "attention" };
  const labels = {
    failed: "error", partial: "error", refused: "error", mismatch: "error",
    canceled: "canceled", "verification-incomplete": "attention", degraded: "attention",
    "all-noop": "completed", success: "completed",
  };
  return { title: executionHeadline(result), status: labels[result.headline] ?? "error" };
}

function button(label, className = "nami-button") {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  renderText(element, label);
  return element;
}

function rowView(row, busy, committed, progressPresentation = null, verificationView = false) {
  const hideReason = row.risk === "none" && row.blocked_reason === null
    && row.selection_exclusion_reason === null && HIDDEN_REASONS.has(row.reason);
  const reason = hideReason ? null : reasonLabel(row.reason);
  const execution = projectExecutionRow(row.execution);
  const notes = [...new Set([
    row.notice, reasonLabel(row.blocked_reason), reasonLabel(row.selection_exclusion_reason),
    row.move_peer_id === null || row.row_kind === "prior-group" ? null : row.row_kind.startsWith("prior-") ? "Previous location" : "Paired move",
    reason, ...execution.notes,
  ].filter((value) => typeof value === "string" && value !== ""))].join(" · ");
  const risk = row.risk === "none" ? "" : `Risk: ${row.risk}`;
  const intent = row.presentation_kind ?? (row.row_kind === "notice" ? "notice" : "");
  const modified = modifiedText(row.mtime_ns);
  // A notice or a move group label is not an item, so its item cells stay empty.
  const item = row.row_kind !== "notice" && row.row_kind !== "prior-group";
  const itemCell = (value) => item ? cellText(value) : "";
  const activeProgress = projectActiveOperationProgress(progressPresentation, row.operation_id);
  const lifecycle = activeProgress?.lifecycleKey ?? execution.lifecycle;
  const view = {
    checked: row.selection === "selected",
    mixed: row.selection === "mixed",
    selectionDisabled: busy || committed || row.selection === "disabled",
    selectionLabel: `Select ${row.display}`,
    depth: row.depth,
    folder: row.row_kind === "folder" || row.row_kind === "prior-folder",
    expanded: row.expanded ?? false,
    nameText: row.display,
    sizeText: itemCell(row.size === null ? null : formatByteCount(row.size)),
    intentText: execution.intent ?? displayLabel(intent),
    intentKey: lifecycle !== null ? "" : row.blocked_reason !== null
      ? "blocked"
      : row.row_kind === "notice" ? "" : intent,
    ...(lifecycle === null ? {} : { lifecycleKey: lifecycle }),
    ...(activeProgress ?? {}),
    checksumText: itemCell(execution.checksum),
    modifiedText: itemCell(modified),
    modifiedKnown: item && modified !== null,
    notesText: notes === "" ? risk : risk === "" ? notes : `${risk} · ${notes}`,
  };
  if (verificationView) {
    const automatic = row.execution?.automatic_verification;
    const pending = row.execution?.operation?.result === "succeeded"
      && ["copy", "update", "move_update"].includes(row.operation_kind);
    view.intentText = cellText(automatic != null ? executionLabel(automatic.result)
      : activeProgress?.verification ? "" : pending ? "Pending" : null);
    view.intentKey = "";
    delete view.lifecycleKey;
    delete view.progressPercent;
    if (automatic != null) view.lifecycleKey = ["verified", "baselined"].includes(automatic.result)
      ? "completed" : automatic.result === "canceled" ? "canceled" : "failed";
    view.notesText = automatic == null ? "" : [automatic.reason == null ? null : executionLabel(automatic.reason),
      automatic.recording === "ok" ? null : `Recording: ${executionLabel(automatic.recording)}`].filter(Boolean).join(" · ");
  }
  return view;
}

function rowProgress(task) {
  return record.workPane(task) !== "verify" && record.executionPresentation(task)?.phase === "verify"
    ? null : record.executionPresentation(task);
}

export function createPlanReviewPanel(callbacks, detailsState = { expanded: false }) {
  const required = [
    "onViewChange", "onWindow", "onSelect", "onScopeSelect", "onExecute", "onControl", "onPlanAgain",
    "onHighlight", "onHighlightedSelect", "onExecutionDetail", "onFollowOverride", "onNavigateCurrent", "onRevealMove",
  ];
  if (callbacks === null || typeof callbacks !== "object"
      || !required.every((name) => typeof callbacks[name] === "function")) {
    throw new TypeError("plan review callbacks are incomplete");
  }

  const paths = document.createElement("div");
  paths.className = "nami-plan-review__paths";
  const sourcePath = document.createElement("p");
  sourcePath.className = "nami-plan-review__path nami-plan-review__path--source";
  const targetPath = document.createElement("p");
  targetPath.className = "nami-plan-review__path nami-plan-review__path--target";
  const sourceValue = document.createElement("span");
  const targetValue = document.createElement("span");
  for (const [row, value, label] of [[sourcePath, sourceValue, "Source:"], [targetPath, targetValue, "Target:"]]) {
    const caption = document.createElement("span");
    renderText(caption, label);
    row.classList.add("nami-labeled-path");
    value.className = "nami-labeled-path__value";
    row.append(caption, value);
  }
  paths.append(sourcePath, targetPath);
  const settings = document.createElement("div");
  settings.className = "nami-shell__guidance nami-plan-review__settings";
  const verifySetting = document.createElement("span");
  const deletionSetting = document.createElement("span");
  const verifyIcon = createIcon(document, "arrow-sync", "sm");
  const deletionIcon = createIcon(document, "delete", "sm");
  const verifyLabel = document.createElement("span");
  const deletionLabel = document.createElement("span");
  verifyIcon.ariaHidden = "true";
  deletionIcon.ariaHidden = "true";
  verifySetting.append(verifyIcon, verifyLabel);
  deletionSetting.append(deletionIcon, deletionLabel);
  settings.append(verifySetting, deletionSetting);
  const executionReview = document.createElement("div");
  executionReview.className = "nami-plan-review__execution";
  const executionAxes = document.createElement("p");
  executionAxes.className = "nami-plan-review__execution-axes";
  const executionIssues = document.createElement("p");
  executionIssues.className = "nami-plan-review__execution-issues";
  executionIssues.hidden = true;
  executionIssues.tabIndex = 0;
  executionIssues.ariaLabel = "Execution issues";
  // The issues line as last rendered; the linked Verify status repeats it.
  let executionIssuesText = "";
  const executionTrash = document.createElement("p");
  executionTrash.className = "nami-plan-review__execution-trash";
  executionTrash.hidden = true;
  executionTrash.tabIndex = 0;
  executionTrash.ariaLabel = "Trash location";
  executionReview.append(executionAxes);

  const list = document.createElement("div");
  list.className = "nami-file-list nami-table-scroll nami-table-scroll--single nami-plan-review__list";
  const grid = document.createElement("div");
  grid.className = "nami-file-list__grid nami-file-list__grid--plan nami-table-layout";
  const columnHeader = document.createElement("div");
  const scopeCheckbox = document.createElement("input");
  scopeCheckbox.className = "nami-checkbox nami-plan-review__scope-checkbox";
  scopeCheckbox.type = "checkbox";
  scopeCheckbox.ariaLabel = "Select all operations in the current view";
  scopeCheckbox.addEventListener("change", () => {
    if (current !== null) callbacks.onScopeSelect(current, scopeCheckbox.checked);
  });
  const headerColumns = [
    { name: "selection", label: "Select", minimum: 2, control: scopeCheckbox },
    { name: "name", label: "Name", minimum: 12, sort: "filename", flexible: true },
    { name: "primary", label: "Action", minimum: 6 },
    { name: "secondary", label: "Checksum", minimum: 7 },
    { name: "size", label: "Size", minimum: 5, sort: "size" },
    { name: "modified", label: "Modified", minimum: 7, sort: "mtime" },
    { name: "notes", label: "Notes", minimum: 14 },
  ];
  const body = document.createElement("div");
  body.className = "nami-table__body nami-plan-review__rows";
  grid.append(columnHeader, body);
  list.append(grid);

  const execute = button("Execute", "nami-button nami-button--primary");
  execute.dataset.action = "execute";
  const planAgain = button("", "nami-button nami-button--secondary nami-button--icon");
  planAgain.append(createIcon(document, "arrow-reset", "sm"));
  planAgain.ariaLabel = "Plan again";
  planAgain.title = "Plan again";
  planAgain.dataset.action = "plan-again";
  const editSetup = button("", "nami-button nami-button--secondary nami-button--icon");
  editSetup.append(createIcon(document, "edit", "sm"));
  editSetup.ariaLabel = editSetup.title = "Edit setup";
  editSetup.dataset.action = "edit-setup";
  const retry = button("Retry", "nami-button nami-button--secondary");
  retry.dataset.action = "retry";
  const planDiagnostics = document.createElement("p");
  planDiagnostics.className = "nami-plan-review__plan-diagnostics";
  const planBreakdown = document.createElement("p");
  planBreakdown.className = "nami-plan-review__plan-breakdown";
  const globalStatus = document.createElement("p");
  globalStatus.className = "nami-plan-review__global-status";
  const surface = createReviewSurface({
    pageClass: "nami-plan-review",
    header: [paths, settings],
    status: {
      actions: { pause: "pause", resume: "resume", cancel: "cancel", check: "retry-outcome", reload: "plan-reload" },
      trailing: [retry, planAgain, editSetup, execute],
      onControl: (action) => {
        if (stopTarget(currentTask) !== null) callbacks.onStop?.(currentTask);
        else callbacks.onControl(current, action);
      },
      onOutcome: (mode, control) => {
        if (control.disabled) return;
        if (mode === "reload" && current?.reload == null) callbacks.onReloadPlan?.(currentTask);
        else if (mode === "check" && record.replacement(currentTask) !== null) callbacks.onCheckRetry?.(currentTask);
        else if (current !== null) callbacks.onRetryOutcome?.(current);
        else if (record.checksStop(currentTask, planStartRecovery(currentTask))) callbacks.onCheckStop?.(currentTask);
        else if (record.planCommand(currentTask)) callbacks.onCheckPlan?.(currentTask);
        else callbacks.onCheckStart?.();
      },
    },
    onPreviousRun: (runToken) => callbacks.onPreviousRun?.(runToken),
    detailsAction: "toggle-execution-details",
    toolbar: {
      filters: FILTERS.map((key) => [key, displayLabel(key)]), action: "plan", subject: "operation",
      searchLabel: "Search this plan",
      onSearch: (query) => viewChange({ searchQuery: query }),
      onFilters: (selected) => viewChange({ filters: selected }),
      onNavigateCurrent: (follow) => callbacks.onNavigateCurrent(current, follow),
      onDisableFollow: () => callbacks.onFollowOverride(current),
      fallbackFocus: body,
    },
    contentClass: "nami-plan-review__content",
    table: [list],
    details: { task: [globalStatus, planDiagnostics, planBreakdown, executionReview, executionIssues, executionTrash] },
  }, detailsState);
  const { element, status: reviewStatus, toolbar: reviewToolbar, details, rowMenu } = surface;
  const targetSpace = button("See what’s using target space", "nami-button nami-hyperlink-button");
  targetSpace.dataset.action = "target-space";
  reviewStatus.element.append(targetSpace);
  const diagnostics = details.element;

  let current = null;
  let currentTask = null;
  let focusedPlanRow = null;
  let focusedPlanRequestId = null;
  // The data table owns the rows for one review: it is created for a review,
  // and disposed when the review is replaced or goes. painted is the cell
  // state its rows last showed; admitted is the panel read whose window the
  // app accepted and is about to publish; reuse is how this paint may keep a
  // retained row ("same" window, an execution "projection", a
  // "keyboard-step", or "none").
  let header = null;
  let tree = null;
  let treeOwner = null;
  let committedWindow = null;
  let admitted = null;
  let disposing = false;
  let painted = null;
  let reuse = "none";
  let rowState = null;
  const rowControls = new WeakMap();
  let retainedFocus = null;
  document.addEventListener("focusin", (event) => {
    if (event.target !== body) retainedFocus = null;
  }, true);
  let controlTaskId = null;
  let controlSessionId = null;
  function disableActions() {
    execute.disabled = true;
    planAgain.disabled = true;
    targetSpace.hidden = true;
  }
  disableActions();
  const viewChange = (patch) => {
    if (current !== null) callbacks.onViewChange(current, patch);
  };
  function updateSetting(node, icon, label, glyph, value, tone) {
    node.dataset.tone = tone;
    node.ariaLabel = value;
    icon.className = `nami-icon nami-icon--sm nami-icon--${glyph}`;
    updateText(label, value);
  }
  function ensureHeader() {
    if (header !== null) return;
    header = createTableHeader(columnHeader, grid, headerColumns, viewChange,
      () => body.focus({preventScroll: true}));
  }

  function setRowHighlight(rowElement, row, review) {
    const highlighted = highlightedRow(review, row);
    rowElement.dataset.highlighted = String(highlighted);
    rowElement.ariaSelected = String(highlighted);
    const checkbox = rowControls.get(rowElement).checkbox;
    if (checkbox !== null) checkbox.ariaLabel = stagedRow(review, row) && review.summary.highlighted_count > 1
      ? "Select highlighted operations only" : `Select ${row.display}`;
  }

  function planRowView(row) {
    return rowView(row, rowState.disabled, rowState.committed, rowState.progress, rowState.verificationView);
  }

  // Fills the table's row frame with Plan's cells and in-row controls. The
  // checkbox and move pill are native controls, Tab stops only on the active
  // row; the binding keeps their events on the row the element shows now.
  function decorateRow(review, rowElement, row) {
    decoratePlanRow(rowElement, { ...planRowView(row), recall: row.recall === true });
    const [selection, name] = rowElement.children;
    const binding = { row };
    const control = { binding, checkbox: selection.children[0], pill: null };
    rowControls.set(rowElement, control);
    setRowHighlight(rowElement, row, review);
    control.checkbox.hidden = rowState.verificationView;
    control.checkbox.addEventListener("change", (event) => {
      if (!event.currentTarget.disabled && rowElement.parentElement !== null) {
        selectPaintedRow(callbacks, review, committedWindow, binding.row.node_id, event.currentTarget.checked);
      }
    });
    if (row.prior_name !== null || (row.operation_id !== null
        && ["move", "move_update"].includes(row.presentation_kind))) {
      const previous = document.createElement("span");
      previous.className = "nami-plan-row__previous";
      const renamed = row.presentation_kind === "rename";
      const previousText = renamed ? `renamed from ${row.prior_name}`
        : row.presentation_kind === "move" ? "moved from another folder"
          : "previous location available in details";
      renderFilesystemText(previous, previousText);
      previous.title = visibleFilesystemText(previousText);
      name.append(previous);
    }
    if (row.row_kind === "prior-group" && row.move_peer_id !== null) {
      const pill = button("", "nami-plan-move-pill");
      const badge = document.createElement("span");
      badge.className = "nami-badge";
      badge.dataset.form = "fill";
      const count = document.createElement("span");
      count.className = "nami-plan-move-pill__count";
      renderText(count, `${row.move_group.count} ${row.move_group.count === 1 ? "item" : "items"} moved to`);
      const destination = document.createElement("span");
      destination.className = "nami-plan-move-pill__destination";
      renderFilesystemText(destination, row.move_group.destination_display || "root");
      badge.append(count, destination);
      pill.append(badge);
      pill.title = row.display;
      pill.ariaLabel = row.display;
      pill.disabled = rowState.disabled;
      pill.addEventListener("click", () => callbacks.onRevealMove(review, binding.row.node_id));
      name.children[1].replaceWith(pill);
      selection.replaceChildren();
      control.checkbox = null;
      control.pill = pill;
    }
  }

  // Keeps a retained row's element when the paint allows it: the same window
  // repainted, an execution projection whose row differs only in execution,
  // or a keyboard step whose row differs only in highlight and execution.
  function reuseRow(review, rowElement, row, previous) {
    if (reuse === "none" || (reuse === "projection" && !sameRowStructure(previous, row))
        || (reuse === "keyboard-step" && !sameRowStructure(previous, row, "highlighted"))) return false;
    const control = rowControls.get(rowElement);
    control.binding.row = row;
    if (painted.verificationView !== rowState.verificationView
        || (previous.execution !== row.execution && JSON.stringify(previous.execution) !== JSON.stringify(row.execution))
        || (painted.progress !== rowState.progress
          && row.operation_id !== null && [painted.activeOperationId, rowState.activeOperationId].includes(row.operation_id))) {
      updatePlanRowExecution(rowElement, planRowView(row));
    }
    if (control.checkbox !== null) {
      control.checkbox.disabled = rowState.disabled || rowState.committed || row.selection === "disabled";
      control.checkbox.hidden = rowState.verificationView;
    }
    if (control.pill !== null) control.pill.disabled = rowState.disabled;
    setRowHighlight(rowElement, row, review);
    return true;
  }

  // The reopened active row's place: the window's anchor or row for it, else
  // the place the table last held, while the view is the one it held it in.
  function activeIndexIn(review) {
    const window = review.window;
    if (window.anchor_node_id === review.activeNodeId) return window.anchor_visible_index ?? null;
    const row = window.rows.find((value) => value.node_id === review.activeNodeId);
    if (row !== undefined) return row.visible_index;
    const place = review.activePlace;
    return place?.nodeId === review.activeNodeId && place.viewRevision === window.view_revision
      ? place.visibleIndex : null;
  }

  function ensureTree(review) {
    if (tree !== null) return;
    treeOwner = review;
    tree = createTree(body, {
      emptyText: NO_MATCH_MESSAGE,
      viewportRecord: () => review,
      // A reopened review keeps its active row, as Inventory's does, even when
      // that row lies outside the window read at the left position. With its
      // place unknown to the window, the row is kept without one.
      initialActive: Number.isFinite(review.scrollTop) && review.activeNodeId != null
        ? {nodeId: review.activeNodeId, visibleIndex: activeIndexIn(review)}
        : undefined,
      resized: () => { if (current === review) header?.refresh(); },
      // The app asks a new view where the active node is (app.js anchorPlanActive).
      activeChanged: (nodeId) => { review.activeNodeId = nodeId; },
      interrupt: () => {
        retainedFocus = null;
        if (current === review) callbacks.onNavigationInterrupt?.(review);
      },
      manualScroll: (first, last) => {
        if (current === review) callbacks.onFollowOverride(review, first, last);
      },
      decorateRow: (rowElement, row) => decorateRow(review, rowElement, row),
      reuseRow: (rowElement, row, previous) => reuseRow(review, rowElement, row, previous),
      toggle: (nodeId, expanded) => {
        if (current === review) callbacks.onViewChange(review, { collapseNodeId: nodeId, collapsed: !expanded });
      },
      // Forwards gesture, node and, from keyboard travel, its keyboard mark,
      // row index and origin.
      highlight: (...gesture) => {
        if (current === review) callbacks.onHighlight(review, ...gesture);
      },
      selectionConflict: () => callbacks.onSelectionConflict(review),
      pendingTravelTarget: () => current === review ? callbacks.onTravelTarget?.(review) ?? null : null,
      // Enter reveals a move group's destination, as its pill does; a click
      // on the row (with its event) only highlights it.
      activate: (nodeId, event) => {
        if (event !== undefined || current !== review) return;
        const rowElement = [...body.children].find((child) => child.dataset?.nodeId === nodeId);
        const pill = rowElement === undefined ? null : rowControls.get(rowElement)?.pill ?? null;
        if (pill !== null && !pill.disabled) callbacks.onRevealMove(review, nodeId);
      },
      context: (nodeId, event, rowElement) => {
        const row = review.window.rows.find((value) => value.node_id === nodeId);
        if (current === review && row !== undefined) openRowMenu(event, rowElement, review, row);
      },
      // The app reads the window; the table admits it while its request is
      // current, and the publication's render commits it.
      requestIndex: (_index, generation, offset) => {
        const controller = tree;
        callbacks.onWindow(review, offset, (window) => {
          const accepted = tree === controller && controller.acceptsWindow(generation, window);
          if (accepted) admitted = { generation, window };
          return accepted;
        }, (outcome) => controller.finishWindowRequest(generation, outcome));
      },
      // Teardown retires the panel's demand silently; the app keeps its reads.
      requestCancelled: () => {
        if (!disposing && current === review) callbacks.onWindow(review, null);
      },
    }, ROW_HEIGHT, list, ROW_HEIGHT);
  }

  function disposeTree() {
    if (tree === null) return;
    if (committedWindow !== null) treeOwner.activePlace = {...tree.activePlace(), viewRevision: committedWindow.view_revision};
    disposing = true;
    try {
      tree.dispose();
    } finally {
      disposing = false;
    }
    tree = null;
    treeOwner = null;
    committedWindow = null;
    admitted = null;
    retainedFocus = null;
    painted = null;
  }

  execute.addEventListener("click", () => {
    if (current !== null) callbacks.onExecute(current, execute);
  });
  planAgain.addEventListener("click", () => {
    if (current !== null && !planAgain.hidden && !planAgain.disabled) callbacks.onPlanAgain(current);
  });
  targetSpace.addEventListener("click", () => {
    if (current !== null && !targetSpace.hidden && !targetSpace.disabled) callbacks.onTargetSpace(current);
  });
  retry.addEventListener("click", () => {
    if (!retry.hidden && !retry.disabled && retry.ariaDisabled !== "true") callbacks.onRetry?.(currentTask, retry);
  });
  editSetup.addEventListener("click", () => {
    if (!editSetup.hidden && !editSetup.disabled) callbacks.onEditSetup?.(currentTask, editSetup);
  });
  function updateDiagnostics() {
    surface.syncDetails(current !== null);
  }

  function openRowMenu(event, rowElement, review, row) {
    const { node_id: nodeId, selection, expanded, row_kind: rowKind } = row;
    const owner = currentTask;
    const actionToken = review.action.token;
    const viewRevision = review.summary.view_revision;
    const selectionCommitted = record.selectionCommitted(owner);
    const sessionId = record.sessionId(owner);
    // An execution tick replaces the window object; the menu outlives it while the row,
    // its selection, expansion and kind hold.
    const rowStillHolds = () => {
      const now = review.window?.rows.find((value) => value.node_id === nodeId);
      return now !== undefined && now.selection === selection && now.expanded === expanded && now.row_kind === rowKind;
    };
    const isCurrent = () => current === review && currentTask === owner
      && rowStillHolds() && review.action.token === actionToken
      && review.summary.view_revision === viewRevision && record.selectionCommitted(owner) === selectionCommitted
      && record.sessionId(owner) === sessionId
      && record.planScopeReady(owner) && review.pending === null && !record.executeAttemptOpen(owner)
      && !record.closePending(owner) && record.closeRecovery(owner) == null
      && element.contains(rowElement);
    const actions = [{ id: "row-details", label: "Show details", run: () => {
      detailsState.expanded = true;
      updateDiagnostics();
      callbacks.onHighlight(review, "replace", row.node_id);
    } }];
    if (row.selection !== "disabled" && !selectionCommitted
        && !row.row_kind.startsWith("prior-")) {
      const selected = row.selection !== "selected";
      actions.push({ id: "row-selection", label: selected ? "Select" : "Deselect",
        run: () => callbacks.onSelect(review, row, selected) });
    }
    if (row.is_container && row.expanded !== null) {
      actions.push({ id: "row-collapse", label: row.expanded ? "Collapse" : "Expand",
        run: () => callbacks.onViewChange(review, {
          collapseNodeId: row.node_id, collapsed: row.expanded,
        }) });
    }
    rowMenu.open(event, rowElement, body, actions, isCurrent, {
      view:"plan", task_id:owner.id, request_id:review.summary.request_id,
      expected_revision:viewRevision, node_id:nodeId,
    });
  }

  function renderExecution(execution, terminalState, snapshot = null) {
    const presentation = projectExecutionSummary(execution);
    const gap = execution.gap ?? (snapshot?.gap_first_missed_seq == null ? null : {
      minimum_first_missed_seq: snapshot.gap_first_missed_seq,
      maximum_first_missed_seq: snapshot.gap_first_missed_seq,
    });
    executionReview.hidden = !terminalState && execution.session_id === null && gap === null;
    executionReview.dataset.status = presentation.status ?? "none";
    diagnostics.dataset.status = presentation.status ?? "none";
    const result = execution.result;
    const axes = [];
    const issues = [];
    if (result === null) {
      if (terminalState) axes.push("No retained execution result is available.");
      else if (execution.session_id !== null) axes.push("Live execution facts will appear in this bounded window.");
    } else {
      axes.push(`Filesystem: ${executionLabel(result.filesystem)}`);
      axes.push(`Automatic verification: ${executionLabel(result.integrity)}`);
      axes.push(...recordingAxes(result));
      axes.push(`Disposition: ${executionLabel(result.disposition)}`);
      for (const phase of result.phases) {
        axes.push(`${executionLabel(phase.phase)} phase: ${executionLabel(phase.status)}`);
        if (phase.error !== null) issues.push(`${executionLabel(phase.phase)}: ${phase.error}`);
      }
      if (result.error !== null) issues.push(result.error);
      issues.push(...recordingIssues(result));
      if (result.omitted_detail_count > 0) issues.push(`${result.omitted_detail_count} producer details omitted`);
      if (result.presentation_omitted_detail_count > 0) issues.push(`${result.presentation_omitted_detail_count} presentation details omitted`);
      if (execution.failed_operation_count > 0) issues.push(`${execution.failed_operation_count} operations failed`);
      if (execution.disk_capacity_failure_count > 0) issues.push(`${execution.disk_capacity_failure_count} failures need more target space`);
    }
    if (gap !== null) {
      issues.push(gap.minimum_first_missed_seq === gap.maximum_first_missed_seq
        ? `Gap observed at event ${gap.minimum_first_missed_seq}`
        : `Gaps observed from event ${gap.minimum_first_missed_seq} through ${gap.maximum_first_missed_seq}`);
    }
    updateText(executionAxes, axes.join(" · "));
    executionIssuesText = issues.join(" · ");
    updateText(executionIssues, executionIssuesText);
    executionIssues.hidden = issues.length === 0;
    const trashText = execution.trash_location === null ? "" : `Trash location: ${execution.trash_location}`;
    updateText(executionTrash, trashText, execution.trash_location !== null);
    executionTrash.hidden = execution.trash_location === null;
    updateDiagnostics();
    return { ...presentation, advisory: gap === null ? "" : "Execution event history has gaps." };
  }

  function renderDetail(detail, row) {
    details.paint(() => paintDetail(detail, row));
  }
  function paintDetail(detail, row) {
    const retired = record.closeRetired(currentTask);
    if (row === null) {
      details.placeholder(!retired);
      updateDiagnostics();
      return;
    }
    details.setTitle(row.display);
    if (current.window.execution.session_id !== null && current.window.execution.result === null
        && row.execution?.evidence?.content != null) {
      details.fact("Evidence digest", row.execution.evidence.content.digest,
        { fullWidth: true, className: "nami-checksum" });
    }
    if (record.workPane(currentTask) === "verify") {
      const automatic = row.execution?.automatic_verification;
      details.fact("Verification", automatic == null ? "Awaiting verification result" : executionLabel(automatic.result));
      details.fact("Target", current.summary.target_path, { filesystem: true });
      const selected = detail?.state === "current" ? detail.response.automatic_verification : null;
      if (selected?.path != null) details.fact("Verification path", formatFilesystemPath(current.summary.target_path, selected.path), { filesystem: true });
      if (automatic?.reason != null) details.fact("Reason", executionLabel(automatic.reason));
      if (automatic != null) details.fact("Verification recording", executionLabel(automatic.recording));
      details.setStatus("Automatic post-copy verification uses the original execution's copied files.");
      updateDiagnostics();
      return;
    }
    const response = detail?.operationId === row.operation_id && detail.state === "current" ? detail.response : null;
    const operation = response?.operation ?? row.execution?.operation ?? null;
    const action = rowView({ ...row, execution: response ?? row.execution }, false, false, rowProgress(currentTask));
    const actionFact = details.factSlot(operation === null ? "Planned action" : "Operation",
      { className: "nami-plan-row__intent" });
    if (action.lifecycleKey !== undefined) actionFact.dataset.lifecycle = action.lifecycleKey;
    else if (action.intentKey !== "") actionFact.dataset.intent = action.intentKey;
    let actionLabel = actionFact.children[0];
    if (actionLabel?.tagName !== "SPAN") {
      actionLabel = document.createElement("span");
      actionLabel.className = "nami-file-state-label";
      actionFact.replaceChildren(actionLabel);
    }
    updateText(actionLabel, operation === null ? action.intentText
      : isNoChange(operation) ? "No change"
        : `${executionLabel(operation.result)} · ${displayLabel(operation.kind ?? row.operation_kind)}`);
    if (row.reason !== null) details.fact("Reason", reasonLabel(row.reason));
    if (row.blocked_reason !== null) details.fact("Blocked", reasonLabel(row.blocked_reason));
    if (row.selection_exclusion_reason !== null) details.fact("Excluded", reasonLabel(row.selection_exclusion_reason));
    if (operation?.reason != null && !isNoChange(operation)) details.fact("Result reason", executionLabel(operation.reason));
    if (operation !== null) details.fact("Operation recording", `${executionLabel(operation.recording)}${operation.recording_reason == null ? "" : ` · ${executionLabel(operation.recording_reason)}`}${operation.recording_detail == null ? "" : ` · ${operation.recording_detail}`}`);
    const planned = current.planDetail;
    let plannedStatus = "Planned details are unavailable.";
    if (planned?.nodeId === row.node_id) {
      plannedStatus = retired ? "" : planned.state === "loading" ? "Loading planned details…"
        : planned.state === "error" ? wording(planned.message) : "";
      if (planned.state === "current") {
        const paths = planned.response.detail;
        const root = paths.path_origin === "source" ? current.summary.source_path : current.summary.target_path;
        if (paths.source_path !== null) details.fact("Source path", formatFilesystemPath(current.summary.source_path, paths.source_path), { filesystem: true, block: true });
        if (paths.path !== null) details.fact(paths.path_origin === "source" ? "Source path" : "Target path", formatFilesystemPath(root, paths.path), { filesystem: true, block: paths.source_path === null });
        if (paths.prior_path !== null) details.fact("Previous path", formatFilesystemPath(current.summary.target_path, paths.prior_path), { filesystem: true });
        if (paths.move_destination_path !== null) details.fact("Move destination", formatFilesystemPath(current.summary.target_path, paths.move_destination_path), { filesystem: true });
        if (paths.notice !== null) details.fact("Notice", paths.notice);
      }
    }
    if (row.notice !== null && !(planned?.nodeId === row.node_id && planned.state === "current")) {
      details.fact("Notice", row.notice);
    }
    if (row.size !== null) details.fact("Size", formatByteCount(row.size), { block: true });
    if (row.mtime_ns !== null) details.fact("Modified", modifiedText(row.mtime_ns), { block: row.size === null });
    if (row.dependency_count > 0) details.fact("Dependencies", String(row.dependency_count), { block: row.size === null && row.mtime_ns === null });
    if (row.is_container) {
      details.fact("Operations", String(row.operation_count), { block: row.size === null && row.mtime_ns === null && row.dependency_count === 0 });
      details.fact("Selection", `${row.selected_operation_count} of ${row.selectable_operation_count} selected`);
    } else if (row.selection === "selected" || row.selection === "unselected") {
      details.fact("Selection", row.selection === "selected" ? "Selected" : "Not selected", { block: row.size === null && row.mtime_ns === null && row.dependency_count === 0 });
    }
    if (row.risk !== "none") details.fact("Risk", executionLabel(row.risk));
    if (row.operation_id === null || current.window.execution.session_id === null) {
      details.setStatus(plannedStatus);
      updateDiagnostics();
      return;
    }
    if (detail === null || detail.operationId !== row.operation_id) {
      details.setStatus([plannedStatus, "Operation detail is unavailable."].filter(Boolean).join(" "));
      updateDiagnostics();
      return;
    }
    const executionStatus = retired ? "" : detail.state === "loading" ? "Loading operation detail…"
      : detail.state === "not-retained" ? "Detail will be available after terminal release."
        : detail.state === "error" ? wording(detail.message) : "";
    details.setStatus([plannedStatus, executionStatus].filter(Boolean).join(" "));
    if (detail.state !== "current") {
      updateDiagnostics();
      return;
    }
    if (operation !== null) {
      for (const [key, value] of Object.entries(operation.detail)) {
        const text = Array.isArray(value) ? value.join(", ") : String(value);
        const filesystem = key.endsWith("_path") || key === "mutation_destination";
        const targetPath = ["backup_path", "mutation_destination", "prior_path", "published_path", "trash_path"].includes(key);
        details.fact(executionLabel(key), targetPath ? formatFilesystemPath(current.summary.target_path, text) : text, { filesystem });
      }
      if (operation.detail_omitted_count > 0) details.fact("Operation details omitted", String(operation.detail_omitted_count));
    }
    const automatic = response.automatic_verification;
    if (automatic !== null) {
      details.fact("Auto verification", `${executionLabel(automatic.result)}${automatic.reason === null ? "" : ` · ${executionLabel(automatic.reason)}`}`);
      details.fact("Verification path", formatFilesystemPath(current.summary.target_path, automatic.path), { filesystem: true });
      if (automatic.detail !== null) details.fact("Verification detail", automatic.detail);
      details.fact("Verification recording", executionLabel(automatic.recording));
      if (automatic.detail_omitted_count > 0) details.fact("Verification details omitted", String(automatic.detail_omitted_count));
    } else details.fact("Auto verification", "Unknown");
    const evidence = response.evidence;
    details.fact("Stored evidence", evidence === null ? "Unknown" : executionLabel(evidence.state));
    if (evidence?.content !== null && evidence?.content !== undefined) {
      details.fact("Evidence digest", evidence.content.digest, { fullWidth: true, className: "nami-checksum" });
      details.fact("Evidence size", formatByteCount(evidence.content.size));
      details.fact("Evidence provenance", executionLabel(evidence.content.provenance));
    }
    updateDiagnostics();
  }

  // The in-row control that holds focus, so a repaint that replaces its row
  // can return focus to the same control on the new row.
  function focusedControl() {
    const focused = document.activeElement;
    for (let node = focused; node !== null && node !== undefined && node !== body; node = node.parentElement) {
      const control = rowControls.get(node);
      if (control === undefined) continue;
      const kind = focused === control.checkbox ? "checkbox" : focused === control.pill ? "pill" : null;
      return kind === null ? null : { element: focused, nodeId: node.dataset.nodeId, kind };
    }
    return null;
  }

  function rowControl({ nodeId, kind }) {
    const rowElement = [...body.children].find((child) => child.dataset?.nodeId === nodeId);
    return { rowElement, control: rowElement === undefined ? null : rowControls.get(rowElement)?.[kind] ?? null };
  }

  // A control that a pending request disables hands focus to the tree root;
  // once it is usable again, focus returns to it, as on Inventory, unless the
  // user has interacted or moved focus meanwhile. A row control returns only
  // while its row is still the active one. nodeId null is the header's
  // select-all checkbox.
  function restoreControlFocus(focused) {
    if (focused === null) {
      const retained = retainedFocus;
      if (retained === null) return;
      const { rowElement, control } = retained.nodeId === null
        ? { rowElement: null, control: scopeCheckbox } : rowControl(retained);
      if (document.activeElement !== body || control === null || control.hidden
          || (rowElement !== null && rowElement.dataset.active !== "true")) retainedFocus = null;
      else if (!control.disabled) {
        retainedFocus = null;
        control.focus({ preventScroll: true });
      }
      return;
    }
    retainedFocus = null;
    if (body.contains(focused.element) && !focused.element.disabled && !focused.element.hidden) return;
    const { control } = rowControl(focused);
    if (control !== null && !control.disabled && !control.hidden) control.focus({ preventScroll: true });
    else {
      if (control !== null && !control.hidden) retainedFocus = { nodeId: focused.nodeId, kind: focused.kind };
      body.focus({ preventScroll: true });
    }
  }

  // Commits the review's window to the table, in this order: a keyboard
  // reveal with the highlight focus; the window the panel's own read
  // admitted; the same rows with newer cells, repainted in place with pending
  // reads kept; any other window, at the current scroll position.
  function renderRows(review, task) {
    const disabled = !record.planScopeReady(task) || review.pending !== null || record.executeAttemptOpen(task);
    const committed = record.selectionCommitted(task);
    const highlightRevision = review.summary.highlight_revision ?? review.window.highlight_revision ?? 0;
    const progress = rowProgress(task);
    rowState = {
      disabled, committed, highlightRevision, localNodeId: review.localNodeId, stagedRevision: review.stagedRevision, progress, verificationView: record.workPane(task) === "verify",
      activeOperationId: progress?.activeItem?.item_id ?? null,
    };
    tree.setEmptyText(review.summary.filter_counts?.all === 0 ? "Plan is empty" : NO_MATCH_MESSAGE);
    const window = review.window;
    const keyboard = review.keyboardRevealWindow === window;
    const previous = committedWindow;
    const focused = focusedControl();
    if (previous !== window || keyboard) {
      const compatibleProjection = previous !== null && !keyboard
        && record.executionExists(task) && record.sessionState(task) === "active"
        && committed && painted.committed && painted.highlightRevision === highlightRevision
        && previous.view_revision === window.view_revision && previous.total === window.total
        && previous.execution.session_id === window.execution.session_id
        && window.execution.session_id !== null
        && window.execution.session_id === record.executionSessionId(task);
      // A keyboard step in the same view repaints highlight in place instead
      // of rebuilding every row.
      const highlightStep = keyboard && previous !== null
        && previous.view_revision === window.view_revision && previous.total === window.total
        && painted.disabled === disabled && painted.committed === committed
        && painted.verificationView === rowState.verificationView;
      reuse = compatibleProjection ? "projection" : highlightStep ? "keyboard-step" : "none";
      if (keyboard) {
        tree.commitWindow(tree.beginWindowRequest(), window, review.summary.highlight_focus_node_id, true);
      } else if (!(admitted?.window === window && tree.commitWindow(admitted.generation, window))
          && !(previous?.view_revision === window.view_revision && tree.refreshWindow(window))) {
        // A new review opens at its window's offset; set again once rows give it height.
        // A review left and shown again reopens at its left viewport with its
        // active row (data_table.js restoreViewport).
        // A window the app publishes in the same view, such as follow or a move
        // reveal, is passive: the active row stays the user's.
        const reopening = previous === null && Number.isFinite(review.scrollTop);
        if (previous === null && !reopening) tree.setScrollTop(window.offset * ROW_HEIGHT);
        const generation = tree.beginWindowRequest();
        if (previous?.view_revision === window.view_revision || Number.isSafeInteger(review.moveScrollOffset)) {
          tree.commitPassiveWindow(generation, window);
        }
        else tree.commitWindow(generation, window, null, false);
        if (reopening) tree.restoreViewport(review.scrollTop, focusedIndex(review));
        else if (previous === null) tree.setScrollTop(window.offset * ROW_HEIGHT);
      }
      committedWindow = window;
      admitted = null;
    } else if (painted.localNodeId !== review.localNodeId || painted.stagedRevision !== review.stagedRevision
        || painted.highlightRevision !== highlightRevision || painted.disabled !== disabled
        || painted.committed !== committed || painted.progress !== progress
        || painted.verificationView !== rowState.verificationView) {
      reuse = "same";
      tree.refreshWindow(window);
    }
    reuse = "none";
    painted = rowState;
    review.keyboardRevealWindow = null;
    restoreControlFocus(focused);
  }

  function render(task, view) {
    ensureHeader();
    currentTask = task;
    planAgain.hidden = (record.sessionState(task) === "active" && (record.executionExists(task) || record.planReview(task) === null))
      || record.executeAttemptOpen(task);
    const offers = restartOffers(task, view?.replaced === true);
    const replacement = record.replacement(task);
    editSetup.hidden = !offers.editSetup;
    editSetup.disabled = view?.canEditSetup !== true || (record.planReview(task)?.pending ?? null) !== null;
    // Starting the task again keeps the focus on Retry until its answer.
    retry.hidden = !offers.retry;
    retry.disabled = replacement === null && view?.canRetry !== true;
    retry.ariaDisabled = replacement === null ? null : "true";
    surface.syncPreviousRun(record.predecessor(task)?.run_token ?? null);
    const unsaved = record.snapshot(task)?.unsaved === true;
    const kept = unsaved ? wording(cause("unsaved_plan")) : wording(view?.keptNotice);
    const unclosed = wording(view?.unclosedNotice);
    const linkedVerify = record.shownFunction(task) === "verify" && record.linkedRun(task);
    if (linkedVerify && element.dataset.view !== "linked-verify") reviewToolbar.closeFilters();
    element.dataset.view = linkedVerify ? "linked-verify" : "plan";
    body.ariaLabel = linkedVerify ? "Automatic verification" : "Reviewed plan";
    sourcePath.hidden = settings.hidden = linkedVerify;
    const labels = {
      primary: linkedVerify ? "Verification" : "Action",
      notes: linkedVerify ? "Verification detail" : "Notes",
    };
    scopeCheckbox.hidden = linkedVerify;
    if (controlTaskId !== record.taskId(task) || controlSessionId !== record.sessionId(task)) {
      reviewToolbar.closeFilters();
      controlTaskId = record.taskId(task);
      controlSessionId = record.sessionId(task);
    }
    const focusInDetails = surface.detailsHasFocus();
    if (current !== record.planReview(task)) {
      focusedPlanRow = null;
      focusedPlanRequestId = null;
    }
    if (treeOwner !== record.planReview(task)) disposeTree();
    current = record.planReview(task);
    rowMenu.reconcile();
    surface.restoreDetailsFocus(focusInDetails, current !== null);
    if (current === null) {
      reviewToolbar.render({ scope: record.taskId(task) });
      disableActions();
      delete element.dataset.pending;
      const refused = planReviewRefusal(task) !== null;
      updateText(sourceValue, record.form(task)?.source?.text ?? (refused ? "" : "Loading reviewed plan…"), true);
      updateText(targetValue, record.form(task)?.target?.text ?? "", true);
      sourcePath.title = record.form(task)?.source?.text ?? "";
      targetPath.title = record.form(task)?.target?.text ?? "";
      updateSetting(verifySetting, verifyIcon, verifyLabel, "arrow-sync", "", "muted");
      updateSetting(deletionSetting, deletionIcon, deletionLabel, "delete", "", "muted");
      const digest = taskStatusDigest(task, false, view);
      const command = record.planCommand(task);
      const stopAttempt = record.stopAttempt(task);
      const stopCheck = record.checksStop(task, planStartRecovery(task));
      const recovery = stopCheck ? null : planStartRecovery(task);
      const checked = stopCheck ? stopAttempt.recovery : recovery;
      const check = checked?.canCheck === true;
      const checkEnabled = check && !checked.checking
        && (stopCheck || command !== null || record.form(task)?.attempt?.running === true);
      const control = taskControls(task);
      const stop = stopTarget(task);
      const controls = record.sessionKind(task) === "sync-execution" && record.sessionState(task) === "active";
      const pauseBlocked = command !== null || record.closeHoldsReview(task) || record.drainUnavailable(task);
      const cancelBlocked = stop === null && pauseBlocked && !view?.canCancelAfterFixedReviewOutcome;
      const page = controls ? { controls, control, pauseBlocked, cancelBlocked } : { bulkResume: view?.bulkResumeAvailable === true };
      const lifecycle = record.error(task) == null && !refused && !recovery?.message && record.sessionState(task) === "active";
      // A failed first read offers Reload view; its direction prints only while Reload is usable.
      const reloadPlan = record.error(task)?.code === "plan_unavailable";
      const reloadUsable = reloadPlan && record.reviewLoading(task) !== true && record.closePending(task) !== true;
      reviewStatus.render({
        owner: record.controlOwner(task), sessionKind: record.sessionKind(task),
        subject: stop?.subject ?? (linkedVerify ? undefined : sessionSubject(record.sessionKind(task))),
        controls: controls || stop !== null, control: stop === null ? control : { ...control, canStop: stop.canStop },
        pauseBlocked, cancelBlocked,
        check: check ? { disabled: !checkEnabled } : null,
        reload: reloadPlan && unclosed === null ? { disabled: !reloadUsable } : null,
        title: record.drainUnavailable(task) ? digest.title : record.error(task) ? "Plan unavailable" : digest.title,
        facts: lifecycle ? loadingFacts(task, digest.progress) : reloadPlan ? null
          : wording(record.error(task)) ?? (recovery?.message && !command ? "Waiting for the original start outcome." : digest.detail),
        // A live execution's audit warning leads here too while its review loads (liveWarnings).
        status: record.drainUnavailable(task) ? joinDistinctText([digest.detail, ...(unclosed !== null ? [] : [
          checkEnabled ? recoveryNotice(checked, true) : null,
          // A read starts once the plan's session is released or while it is active.
          reloadUsable && (record.sessionReleased(task) || record.sessionState(task) === "active") ? wording(record.error(task)) : null,
        ])]) : unclosed ?? joinDistinctText([...digest.liveWarnings.full, kept, joinDistinctText([
          recoveryNotice(command?.recovery ?? recovery, checkEnabled) ?? wording(startAgainNotice(task)),
          controlNotice(record.executionControlAttempt(task), checkEnabled) ?? stopNotice(stopAttempt, stopCheck, checkEnabled),
          reloadPlan ? wording(record.error(task), reloadUsable ? null : "reload-busy") : null,
        ]) || (record.error(task) ? "Check the task settings and try again."
          : refused ? offers.editSetup ? "Select Edit setup to choose a smaller folder pair." : ""
          : planningEnded(task) !== null ? restartAdvice(task, offers)
            : lifecycle ? joinDistinctText([lifecycleGuidance(control.state, sessionSubject(record.sessionKind(task)) ?? "Planning", page),
              controls && !linkedVerify ? changeSetupAdvice(page) : ""])
              : "Wait for the plan before reviewing changes.")]),
        tone: record.drainUnavailable(task) ? digest.state : record.error(task) ? "attention" : digest.state,
        progress: digest.progress,
      });
      body.replaceChildren();
      scopeCheckbox.disabled = true;
      scopeCheckbox.checked = false;
      scopeCheckbox.indeterminate = false;
      header.render({ disabled: true, labels });
      executionReview.hidden = true;
      executionReview.dataset.status = "none";
      diagnostics.dataset.status = "none";
      executionIssuesText = "";
      updateText(executionIssues, executionIssuesText);
      executionIssues.hidden = true;
      updateText(executionTrash, "");
      executionTrash.hidden = true;
      planDiagnostics.hidden = true;
      planBreakdown.hidden = true;
      updateText(globalStatus, "");
      renderDetail(null, null);
      return;
    }
    const review = current;
    ensureTree(review);
    // An open Execute attempt holds the review like a pending action, also on
    // a review read again while it is open (app.js readPlanReview).
    const attemptOpen = record.executeAttemptOpen(task);
    reviewToolbar.render({
      scope: record.taskId(task), owner: review, query: review.summary.search_query, queued: review.queuedSearchQuery,
      viewPending: review.pending === "view",
      // app.js: changePlanView refuses while a review request holds the slot (a view
      // read queues search); queueReviewFollow also refuses while closing or loading.
      // Linked Verify keeps the Plan's filters fixed.
      admits: {
        search: (review.pending === null || review.pending === "view") && !attemptOpen,
        filters: !record.reviewLoading(task) && review.pending === null && !attemptOpen && !linkedVerify,
        navigation: !record.closePending(task) && !record.reviewLoading(task) && review.pending === null && !attemptOpen,
      },
      selected: review.summary.filters, counts: review.summary.filter_counts,
      matched: review.summary.matched_item_count, follow: review.follow,
      searchLabel: linkedVerify ? "Search verification files" : "Search this plan",
    });
    element.dataset.pending = review.pending ?? "";
    updateText(sourceValue, review.summary.source_path, true);
    updateText(targetValue, review.summary.target_path, true);
    sourcePath.title = review.summary.source_path;
    targetPath.title = review.summary.target_path;
    const options = record.form(task)?.options;
    const verifying = options?.verify_after_execute === true;
    updateSetting(
      verifySetting, verifyIcon, verifyLabel,
      verifying ? "arrow-sync-checkmark-filled" : "arrow-sync",
      options == null ? "-" : verifying ? "Verify on" : "Verify off",
      verifying ? "accent" : "muted",
    );
    const additive = options?.deletion_policy === "additive";
    updateSetting(
      deletionSetting, deletionIcon, deletionLabel,
      additive ? "document-add-filled" : "delete",
      options == null ? "-" : additive ? "Additive" : "Trash",
      additive ? "accent" : "muted",
    );
    const planningIssues = review.summary.preflight_refusal_count + review.summary.warning_count;
    const planFacts = `${review.summary.selected_operation_count} of ${review.summary.selectable_operation_count} selected · ${formatByteCount(review.summary.required_bytes)} required · ${planningIssues} planning issues`;
    updateText(planDiagnostics, `Plan: ${review.summary.preflight_refusal_count} refusals · ${review.summary.warning_count} warnings · ${review.summary.destructive_operation_count} destructive operations`);
    planDiagnostics.hidden = record.executionExists(task);
    const breakdown = FILTERS.filter((key) => key !== "recall" && review.summary.filter_counts?.[key] > 0)
      .map((key) => `${displayLabel(key)} ${review.summary.filter_counts[key]}`);
    updateText(planBreakdown, `Plan actions: ${breakdown.join(" · ")}`);
    planBreakdown.hidden = linkedVerify || breakdown.length === 0;
    const { snapshot, sessionState, execution } = selectTaskExecution(task);
    const refusal = record.executionExists(task) ? execution.refusal
      : review.message?.code === "execution_refused" ? review.message.params : null;
    targetSpace.hidden = linkedVerify || !(review.summary.insufficient_space
      || refusal?.codes.includes("insufficient_space") || execution.disk_capacity_failure_count > 0);
    targetSpace.disabled = record.closePending(task) || Boolean(view?.creatingTask || view?.setup?.batchRunning);
    const executionState = record.executionExists(task) ? sessionState : null;
    const missingResult = record.sessionKind(task) === "verify" && record.executionExists(task)
      && execution.result == null;
    const canExecuteSelection = !unsaved && record.planScopeReady(task) && review.summary.preflight_ready
      && review.summary.selected_operation_count > 0
      && !record.selectionCommitted(task);
    const digest = taskStatusDigest(task, false, view);
    const displayExecution = execution;
    const terminalState = record.executionExists(task)
      && isTerminalState(executionState);
    const settledExecute = record.linkedVerificationStarted(task) && !linkedVerify;
    const executePhase = displayExecution.result?.phases?.find(phase => phase.phase === "execute");
    const linkedOutcome = linkedVerifyOutcome(displayExecution.result);
    const verifyPhase = linkedOutcome?.phase;
    const verifyOutcome = linkedOutcome?.outcome ?? "incomplete";
    const verifyTitle = linkedOutcome?.title ?? "Verification incomplete";
    // The run's time line closes the settled phase views, as it does the
    // execution's own terminal line.
    // A phase's counters, then its status unless the time line already says it.
    const phaseFacts = (phase, noun, ended) => {
      const outcome = endedOutcome(displayExecution.result, executionState, phase);
      const completion = ended ? completionText(displayExecution.started_at, displayExecution.ended_at, outcome) : null;
      return [
        `${phase.items_done}${phase.items_total == null ? "" : ` of ${phase.items_total}`} ${noun} items`,
        completion !== null && outcome !== null ? null : executionLabel(phase.status),
        completion,
      ].filter(Boolean).join(" · ");
    };
    const displaySnapshot = settledExecute ? null : snapshot;
    const executionPresentation = renderExecution(displayExecution, terminalState,
      record.executionExists(task) ? snapshot : null);
    // The ended execution's statement (endedRunStatement) states its recording
    // and audit warnings in every view: linked Verify, the settled Execute view
    // and the execution's own.
    const runWarnings = endedRunStatement(displayExecution.result, "sync-execution", executionState)?.warnings.full ?? [];
    const linkedWarnings = linkedVerify
      ? [...runWarnings, executionIssuesText].filter(Boolean).join(" · ") : "";
    const control = taskControls(task);
    const subject = linkedVerify ? "Verification" : "Execution";
    // The page's live session words its lifecycle; settled results keep their headlines.
    const lifecycleActive = record.executionExists(task) && executionState === "active" && !settledExecute;
    const executeTitle = executePhase == null ? "Execution phase finished"
      : ({completed: "Execution completed", failed: "Execution failed", canceled: "Execution canceled",
        incomplete: "Execution needs review"})[executePhase.status] ?? "Execution needs review";
    const statusTitle = missingResult ? "Execution result unavailable"
      : record.drainUnavailable(task) ? digest.title : settledExecute ? executeTitle : lifecycleActive ? lifecycleTitle(control.state, subject)
      : linkedVerify ? terminalState ? verifyTitle : "Verifying"
      : terminalState && displayExecution.result === null
      ? digest.title : executionPresentation.title ?? (record.executionExists(task) ? "Execution" : digest.title);
    const executionProgress = displaySnapshot?.presentation ?? null;
    const executionFacts = record.executionExists(task) && displaySnapshot?.phase != null
      // A paused run's title already names it, and the run is not doing it.
      ? progressFacts(snapshotProgress(displaySnapshot), control.state === "paused" ? null
        : displaySnapshot.phase === "verify" ? "Verifying" : "Executing")
      : null;
    const statusFacts = settledExecute ? executePhase == null ? "Execution phase finished. Final counts follow verification."
      : phaseFacts(executePhase, "execution", terminalState)
      : terminalState && linkedVerify ? verifyPhase == null ? "Verification results are unavailable."
        : phaseFacts(verifyPhase, "verification", true)
      : terminalState ? terminalStatusLine(displayExecution, executionState)
      : executionPresentation.title === null ? planFacts
        : executionFacts ?? (lifecycleActive ? planFacts : digest.detail);
    const factsText = snapshot?.progress_inconsistent === true
      ? [statusFacts, "Some progress updates were inconsistent."].filter(Boolean).join(" · ")
      : statusFacts;
    const headlineTone = missingResult ? "attention" : settledExecute ? executePhase == null ? "completed"
      : ({completed: "completed", canceled: "canceled"})[executePhase.status] ?? "error"
      : linkedVerify ? terminalState ? ({completed: linkedWarnings === "" ? "completed" : "attention", canceled: "canceled", incomplete: "attention"})[verifyOutcome] ?? "error"
        : control.state === "paused" ? "paused" : "verifying"
      : terminalState && displayExecution.result === null
      ? "error" : record.executionExists(task) && !terminalState && ["paused", "held"].includes(control.state)
        ? "paused" : executionPresentation.status ?? (record.executionExists(task) ? "executing" : digest.state);
    // A run with a warning never reads completed, nor plainly canceled.
    const tone = ["completed", "canceled"].includes(headlineTone) && runWarnings.length > 0 ? "attention" : headlineTone;
    const progressBar = { value: executionProgress?.value ?? 0, hidden: settledExecute,
      lifecycle: progressLifecycle(control.state, executionState), indeterminate: !record.drainUnavailable(task) && !settledExecute && !isTerminalState(control.state) && executionProgress?.indeterminate === true };
    header.render({ sortColumn: review.summary.sort_column, sortDirection: review.summary.sort_direction,
      disabled: record.reviewLoading(task) || review.pending !== null || attemptOpen, labels });
    const scopeSelectable = review.summary.scope_selectable_operation_count;
    const scopeSelected = review.summary.scope_selected_operation_count;
    const scopeAvailable = Number.isSafeInteger(scopeSelectable)
      && Number.isSafeInteger(scopeSelected)
      && scopeSelectable > 0;
    const scopeFocused = document.activeElement === scopeCheckbox;
    scopeCheckbox.disabled = !record.planScopeReady(task) || review.pending !== null || attemptOpen
      || record.selectionCommitted(task)
      || !scopeAvailable;
    if (scopeFocused && scopeCheckbox.disabled) {
      retainedFocus = { nodeId: null, kind: "scope" };
      body.focus({ preventScroll: true });
    }
    scopeCheckbox.checked = scopeAvailable && scopeSelected === scopeSelectable;
    scopeCheckbox.indeterminate = scopeAvailable
      && scopeSelected > 0 && scopeSelected < scopeSelectable;
    const activeExecution = record.executionExists(task) && record.sessionKind(task) === "sync-execution" && record.sessionState(task) === "active";
    const controlUnavailable = !record.executionControlsCurrent(task);
    // This page's unresolved Execute admission, while its outcome can be checked.
    const checkExecution = record.admissionUnresolved(task)
      && record.executionAttempt(task).recovery?.canCheck === true
      && !record.executionAttempt(task).recovery.checking;
    // A committed selection ends Execute for this Plan, even while a failed
    // refresh still shows the pre-execution summary; an unresolved admission
    // keeps its Check outcome whatever the execution facts say.
    execute.hidden = linkedVerify || (record.selectionCommitted(task) && !checkExecution);
    updateText(execute, checkExecution ? "Check outcome" : "Execute");
    execute.disabled = (review.pending !== null && !checkExecution)
      || (record.executeAttemptOpen(task) && !checkExecution)
      || (!checkExecution && !canExecuteSelection);
    const checkPlanAgain = review.pending === "plan-again"
      && record.form(task)?.attempt?.recovery?.canCheck && !record.form(task).attempt.recovery.checking;
    const planAgainLabel = checkPlanAgain ? "Check outcome" : "Plan again";
    planAgain.ariaLabel = planAgainLabel;
    planAgain.title = planAgainLabel;
    planAgain.disabled = (review.pending !== null && !checkPlanAgain) || view?.canPlanAgain !== true;
    const controlAttempt = record.executionControlAttempt(task)?.sessionId === record.sessionId(task)
      ? record.executionControlAttempt(task) : null;
    const checkRetry = replacement?.recovery?.canCheck === true;
    const checkOutcome = checkRetry || review.recovery?.canCheck || controlAttempt?.recovery?.canCheck;
    // One app.js handler (retryReviewOutcome) serves both controls, so Plan
    // offers one, named by what that handler does first: a checkable control
    // outcome, then a reload, then the review's own outcome, then an
    // independent Cancel's.
    const controlCheckFirst = checkRetry || (controlAttempt?.recovery?.canCheck === true
      && (!controlAttempt.independent || review.recovery?.state === "fixed-unknown"));
    const reloadOutcome = !controlCheckFirst && unclosed === null && (review.reload != null || missingResult);
    // The status line names only that step: under Reload, a checkable outcome's
    // Check guidance waits, and the message that directs to Reload shows, also
    // beside a fixed outcome's warning.
    const primaryRecovery = record.admissionUnresolved(task)
      ? record.executionAttempt(task)?.recovery
      : ["plan-again", "replace"].includes(review.pending) ? record.form(task)?.attempt?.recovery : review.recovery;
    // The card's control model; the lifecycle wording names Resume and Cancel only while they are usable.
    const controlModel = { controls: activeExecution, control, pauseBlocked: review.pending !== null || controlUnavailable,
      cancelBlocked: (review.pending !== null && !view?.canCancelAfterFixedReviewOutcome) || controlUnavailable };
    const page = activeExecution ? { ...controlModel, details: true } : { bulkResume: view?.bulkResumeAvailable === true, details: true };
    const advice = joinDistinctText([lifecycleAdvice(control.state, subject, page), linkedVerify ? "" : changeSetupAdvice(controlModel, controlAttempt)]);
    const guidance = advice
      || `${lifecycleGuidance(control.state, subject, page)}${linkedVerify ? " The Plan's tree and filters apply." : ""}`;
    const outcomeDisabled = review.recovery?.checking === true || controlAttempt?.recovery?.checking === true
      || replacement?.recovery?.checking === true;
    // While the review is read again (its own retry, U10), Reload view waits and its message hides, as Inventory's.
    const reviewReading = record.reviewLoading(task) === true;
    const checkEnabled = Boolean((checkOutcome && !reloadOutcome && !outcomeDisabled)
      || checkExecution || (checkPlanAgain && !planAgain.disabled));
    const starting = record.admissionUnresolved(task)
      || review.pending === "plan-again";
    // A refused start that directs to Edit setup takes the place of the refused run's advice to Retry.
    const refusedRunSettled = review.message?.code === "execution_refused"
      && ["replace_folders", "replace_ledger_restored", "replace_draft_refused"].includes(record.startMessage(task)?.code);
    const controlMessages = [
      reviewReading ? "Refreshing the plan…" : null,
      recoveryNotice(primaryRecovery, checkEnabled) ?? wording(startAgainNotice(task)),
      record.executionSaveUncertain(task) ? wording(cause("save_uncertain"))
        : (starting && primaryRecovery?.message) || replacement !== null || refusedRunSettled ? null : taskWording(task, review.message, view?.replaced === true),
      reloadOutcome && !outcomeDisabled && !reviewReading ? wording(review.reload?.message) : null,
      controlNotice(controlAttempt, checkEnabled),
    ];
    // A live run's audit warning leads, beside the lifecycle wording, until the
    // run's terminal state; its result's warnings then take over (liveWarnings).
    // While updates are lost, a usable Check outcome or Reload view still works and says so.
    const actionMessage = record.drainUnavailable(task) ? joinDistinctText([digest.detail, ...(unclosed !== null ? [] : [
      ...[primaryRecovery, replacement?.recovery, controlAttempt?.recovery].map((value) => (
        checkEnabled && value?.canCheck === true ? recoveryNotice(value, true) : null)),
      reloadOutcome && !outcomeDisabled && !reviewReading && !record.closePending(task)
        ? wording(review.reload?.message) ?? "Reload view to read the execution result." : null])])
      : unclosed !== null ? joinDistinctText([unclosed, ...runWarnings]) : joinDistinctText([
      ...digest.liveWarnings.full, kept, joinDistinctText([...controlMessages,
      linkedVerify ? linkedWarnings : runWarnings.join(" "),
      linkedVerify ? verifyPhase?.error : null,
      linkedVerify ? displayExecution.result?.error : null,
      executionPresentation.advisory,
      lifecycleActive ? advice : "",
      isCapacityOnlyExecution(displayExecution)
        ? offers.retry ? "Free target space, then select Retry." : "Free target space, then restart task with Plan Again." : ""])
      || (missingResult ? reviewReading ? "Reading the execution result…" : "Reload view to read the execution result."
        // An execution that never ran is reviewed in Details only for its error.
        : record.executionExists(task) ? terminalState ? executionState === "refused" || displayExecution.result?.disposition === "unrun"
          ? joinDistinctText([displayExecution.result?.error ? lifecycleGuidance(control.state, subject, page, true) : "", restartAdvice(task, offers)])
          : lifecycleGuidance(control.state, subject, page, true)
        : settledExecute ? "Automatic verification is running. Select Integrity for its live progress." : guidance
          : review.summary.selection_state === "committed" ? "This selection was committed outside this task."
          : "Review the selected changes before executing.")]);
    updateText(globalStatus, [factsText, actionMessage].filter(Boolean).join(" · "));
    // The server's capabilities decide which control is offered; the
    // dispatcher still decides each request.
    reviewStatus.render({
      owner: record.controlOwner(task), sessionKind: record.sessionKind(task), subject,
      ...controlModel,
      check: checkOutcome && !reloadOutcome ? { disabled: outcomeDisabled } : null,
      reload: reloadOutcome ? { disabled: outcomeDisabled || reviewReading } : null,
      title: statusTitle, facts: factsText, status: actionMessage, tone: record.drainUnavailable(task) ? digest.state : tone, progress: progressBar,
    });
    reviewStatus.status.title = actionMessage;
    renderRows(review, task);
    if (Number.isSafeInteger(review.follow?.scrollOffset)) {
      tree.setPassiveScrollOffset(review.follow.scrollOffset, review.follow.scrollExplicit === true);
      review.follow.scrollOffset = null;
    }
    if (Number.isSafeInteger(review.moveScrollOffset)) {
      // Query removal can grow the spacers; scroll only after their new height exists.
      tree.setPassiveScrollOffset(review.moveScrollOffset, true);
      review.moveScrollOffset = null;
    }
    if (focusedPlanRequestId !== review.summary.request_id) focusedPlanRow = null;
    focusedPlanRequestId = review.summary.request_id;
    const focusNodeId = focusedNode(review);
    if (focusNodeId === null) focusedPlanRow = null;
    else {
      const visibleFocus = review.window.rows.find((row) => row.node_id === focusNodeId);
      if (visibleFocus !== undefined) {
        focusedPlanRow = visibleFocus;
        if (review.planDetail) review.planDetail.liveRow = null;
      } else if (review.planDetail?.liveRow?.node_id === focusNodeId && focusNodeId != null
          && review.window.execution.result === null) focusedPlanRow = review.planDetail.liveRow;
      else if (focusedPlanRow?.node_id !== focusNodeId) focusedPlanRow = null;
    }
    renderDetail(review.executionDetail ?? null, focusedPlanRow);
    if (linkedVerify) {
      executionReview.hidden = true;
      executionIssues.hidden = true;
      executionTrash.hidden = true;
    }
    rowMenu.reconcile();
    header.refresh();
    tree.schedule();
  }

  function dispose() {
    surface.dispose();
    currentTask = null;
    controlTaskId = null;
    controlSessionId = null;
    header?.dispose();
    header = null;
    // The app keeps read custody across reuse; teardown silently retires panel demand.
    disposeTree();
    current = null;
  }

  ensureHeader();
  return Object.freeze({ element, render, suspend: surface.suspend, dispose, focusPreviousRun: surface.focusPreviousRun, userGesture: () => tree?.userGesture() });
}
