import { focusedIndex, highlightedRow, stagedRow } from "./row_highlight.js";
import * as record from "./task_record.js";
import {
  activityLabel as sessionActivity, completionText, endedOutcome, endedRunStatement, lastRunLabel, linkedVerifyOutcome, NOT_RECORDED,
  progressFacts, recordingAxes, recordingIssues, restartAdvice, restartOffers, selectTaskExecution, startAgainNotice,
  stopTarget, taskControls, taskStatusDigest, taskWording,
} from "./task_status.js";
import { createIcon } from "./icons.js";
import { createTableHeader, createTree, selectPaintedRow } from "./data_table.js";
import { createAvailabilityGlyph, createIntegrityCell } from "./integrity.js";
import {
  cellText, controlNotice, recoveryNotice, stopNotice, createReviewSurface, detailText, lifecycleAdvice, lifecycleGuidance, lifecycleTitle,
  loadingFacts, NO_MATCH_MESSAGE, sessionSubject,
} from "./review_surface.js";
import { formatByteCount, formatLocalDateTime } from "./format.js";
import { formatFilesystemPath, joinDistinctText, renderFilesystemText, renderText, updateText } from "./render.js";
import { cause, wording } from "./causes.js";

const FACETS = Object.freeze([
  ["present", "Present"], ["unverified", "Unverified"], ["verified", "Verified"],
  ["modified", "Modified"], ["reappeared", "Reappeared"], ["unsupported", "Unsupported"],
  ["missing", "Missing"], ["mismatched", "Mismatch"], ["acknowledged", "Acknowledged"],
  ["notice", "Notice"], ["recall", "Remote files"],
]);
const label = (value) => FACETS.find(([key]) => key === value)?.[1] ?? value;
const integrityLabel = (value) => ({baselined: "Baselined", canceled: "Canceled",
  error: "Error"})[value] ?? label(value);
const byteCount = (value) => value === null ? null : formatByteCount(value);
const localTime = (value) => value === null ? null : formatLocalDateTime(Number(BigInt(value) / 1000000n)) ?? null;
const bytes = (value) => detailText(byteCount(value));
const modifiedTime = (value) => detailText(localTime(value));
const ROW_HEIGHT = 24;

function sameRow(first, second, ignored = null) {
  const keys = Object.keys(first);
  return keys.length === Object.keys(second).length && keys.every((key) => key === ignored
    || key === "recorded_checksum" || key === "checksum_provenance" || key === "has_baseline"
    || Object.prototype.hasOwnProperty.call(second, key) && (first[key] === second[key]
      || (typeof first[key] === "object" && typeof second[key] === "object"
        && JSON.stringify(first[key]) === JSON.stringify(second[key]))));
}

function element(tag, className = "", text = "") {
  const value = document.createElement(tag);
  value.className = className;
  renderText(value, text);
  return value;
}

function button(text, action) {
  const value = element("button", "nami-button", text);
  value.type = "button";
  value.dataset.action = action;
  return value;
}

function rollupText(rollup, includeFileCount = true) {
  return `${rollup.domain_count} items · ${includeFileCount ? `${rollup.file_count} files · ` : ""}${bytes(rollup.size)}`
    + (rollup.size_overflow ? " (size overflow)" : rollup.size_partial ? " (partial size)" : "");
}

const inventoryStart = (task) => record.form(task)?.attempt?.kind === "inventory" ? record.form(task).attempt : null;

export function createInventoryReviewPanel(callbacks, detailsState = { expanded: false }) {
  const paths = element("div", "nami-plan-review__paths");
  const rootLine = element("p", "nami-plan-review__path nami-labeled-path");
  const rootPath = element("span", "nami-labeled-path__value");
  rootLine.append(element("span", "", "Root:"), rootPath);
  paths.append(rootLine);
  const refresh = button("", "inventory-refresh");
  refresh.classList.add("nami-button--icon");
  refresh.append(createIcon(document, "arrow-clockwise", "sm"));
  refresh.ariaLabel = refresh.title = "Refresh inventory";
  const editSetup = button("", "edit-setup");
  editSetup.classList.add("nami-button--icon");
  editSetup.append(createIcon(document, "edit", "sm"));
  editSetup.ariaLabel = editSetup.title = "Edit setup";
  const retry = button("Retry", "retry");
  const baseline = button("Baseline", "inventory-baseline");
  const baselineMenuTrigger = button("", "inventory-baseline-menu");
  baselineMenuTrigger.classList.add("nami-button--icon");
  baselineMenuTrigger.append(createIcon(document, "chevron-down", "sm"));
  baselineMenuTrigger.ariaLabel = baselineMenuTrigger.title = "More baseline actions";
  const baselineGroup = element("div", "nami-inventory-review__baseline");
  baselineGroup.append(baseline, baselineMenuTrigger);
  const verify = button("Verify", "inventory-verify");
  const copiedVerify = button("Verify copied", "verify-copied-files");
  copiedVerify.classList.add("nami-button--primary");
  verify.classList.add("nami-button--primary");

  const list = element("div", "nami-file-list nami-table-scroll nami-table-scroll--single nami-inventory-review__list");
  const grid = element("div", "nami-file-list__grid nami-table-layout nami-inventory-review__grid");
  const columnHeader = element("div", "nami-inventory-review__columns");
  const headerSelection = element("input", "nami-checkbox");
  headerSelection.type = "checkbox";
  headerSelection.checked = false;
  headerSelection.indeterminate = false;
  headerSelection.dataset.action = "inventory-select-location";
  headerSelection.ariaLabel = "Select all matching files in this location, including collapsed and off-window files";
  for (const eventName of ["pointerdown", "click", "change"]) {
    headerSelection.addEventListener(eventName, (event) => event.stopPropagation());
  }
  headerSelection.addEventListener("change", () => {
    if (current !== null && !headerSelection.disabled) callbacks.onSelect?.(current, null, headerSelection.checked);
  });
  const headerColumns = [
    { name: "selection", label: "Selection", minimum: 2, control: headerSelection },
    { name: "name", label: "Filename", minimum: 12, sort: "filename", flexible: true },
    { name: "primary", label: "Presence", minimum: 8 },
    { name: "secondary", label: "Checksum", minimum: 7 },
    { name: "size", label: "Size", minimum: 5, sort: "size" },
    { name: "modified", label: "Modified", minimum: 7, sort: "mtime" },
    { name: "notes", label: "Notes", minimum: 14 },
  ];
  const rows = element("div", "nami-table__body nami-inventory-review__rows");
  rows.ariaLabel = "Inventory items";
  grid.append(columnHeader, rows);
  list.append(grid);

  const detailActions = element("div", "nami-inventory-review__actions");
  const acknowledge = button("Acknowledge", "inventory-acknowledge");
  const restore = button("Restore", "inventory-restore");
  detailActions.append(acknowledge, restore);
  const scopeHint = element("p", "nami-shell__guidance");
  const globalFacts = element("p", "nami-shell__guidance");
  globalFacts.dataset.inventoryTaskFacts = "";
  const globalScanFacts = element("p", "nami-shell__guidance");
  globalScanFacts.dataset.inventoryScanFacts = "";
  // The ended run's recording and audit axes and issues, as Plan's execution Details word them.
  const globalRunAxes = element("p", "nami-shell__guidance");
  globalRunAxes.dataset.inventoryRunAxes = "";
  globalRunAxes.hidden = true;
  const globalRunIssues = element("p", "nami-shell__guidance");
  globalRunIssues.dataset.inventoryRunIssues = "";
  globalRunIssues.hidden = true;
  globalRunIssues.tabIndex = 0;
  globalRunIssues.ariaLabel = "Run issues";
  const surface = createReviewSurface({
    pageClass: "nami-inventory-review", label: "Inventory review",
    headerClass: "nami-inventory-review__header", header: [paths],
    status: {
      actions: { pause: "inventory-pause", resume: "inventory-resume", cancel: "inventory-cancel",
        check: "inventory-check-outcome", reload: "inventory-reload" },
      leading: [refresh, retry, editSetup, baselineGroup, verify, copiedVerify],
      clusterClass: "nami-inventory-review__actions", filesystemStatus: true,
      onControl: (action) => {
        if (stopTarget(task) !== null) callbacks.onStop?.(task);
        else callbacks.onControl?.(current, action);
      },
      onOutcome: (mode, control) => {
        if (task === null) return;
        if (mode === "reload") callbacks.onReload(task);
        else if (control.disabled) return;
        else if (record.replacement(task) !== null) callbacks.onCheckRetry?.(task);
        else if (record.checksStop(task, inventoryStart(task)?.recovery)) callbacks.onCheckStop?.(task);
        else if (inventoryStart(task) !== null) callbacks.onCheckStart?.();
        else callbacks.onCheckOutcome(task);
      },
    },
    onPreviousRun: (runToken) => callbacks.onPreviousRun?.(runToken),
    detailsAction: "inventory-details",
    toolbar: {
      filters: FACETS, action: "inventory", subject: "item", searchLabel: "Search inventory",
      onSearch: (query) => callbacks.onViewChange(current, { searchQuery: query }),
      onFilters: (selected) => callbacks.onViewChange(current, { filters: [...selected] }),
      onNavigateCurrent: (follow) => callbacks.onNavigateCurrent?.(current, follow),
      onDisableFollow: () => callbacks.onFollowOverride?.(current),
      fallbackFocus: rows,
    },
    contentClass: "nami-inventory-review__content", tableClass: "nami-inventory-review__table",
    table: [list],
    details: { paneClass: "nami-inventory-review__diagnostics", itemClass: "nami-inventory-review__detail",
      statusClass: "nami-integrity-row__presence",
      task: [globalScanFacts, globalFacts, globalRunAxes, globalRunIssues], item: [detailActions, scopeHint] },
  }, detailsState);
  const { element: pane, status: reviewStatus, toolbar: reviewToolbar, details, rowMenu } = surface;
  document.addEventListener("focusin", (event) => {
    if (selectionFocus !== null && event.target !== selectionFocus.control) selectionFocus = null;
  }, true);
  let current = null;
  let task = null;
  let replaced = false;
  let header = null;
  let tree = null;
  let committedWindow = null;
  let committedReview = null;
  let committedSessionId = null;
  let committedPublication = null;
  let reuseRows = false;
  let reuseHighlight = false;
  let highlightedCount = 0;
  let paintedNode = null;
  let paintedRange = null;
  let activeNodeId = null;
  let activeRefreshTarget = null;
  let rowOrdinaryItems = new Map();
  let rowOrdinaryMode = null;
  let rowOrdinarySessionId = null;
  let rowOrdinaryOutcome = null;
  let rowOrdinarySuperseded = false;
  let renderedProgress = null;
  const renderedPresence = new WeakMap();
  const selectionControls = new Map();
  let selectionFocus = null;
  const baselineMenu = surface.createMenu({trigger: baselineMenuTrigger, label: "Baseline actions",
    onTrigger: openBaselineMenu});
  // The anchor a review read again restores (app.js readInventoryReview); the
  // table keeps the review's scrollTop beside it.
  function saveViewport() {
    if (current === null) return;
    const height = Math.max(0, list.clientHeight - ROW_HEIGHT);
    const row = current.window.rows.find(value => value.warning === null
      && (value.visible_index + 1) * ROW_HEIGHT > list.scrollTop
      && value.visible_index * ROW_HEIGHT < list.scrollTop + height);
    current.viewport = {nodeId: row?.node_id ?? null,
      delta: row === undefined ? 0 : list.scrollTop - row.visible_index * ROW_HEIGHT,
      height, rowHeight:ROW_HEIGHT};
  }
  list.addEventListener("scroll", saveViewport, {passive: true});

  function blocked() { return record.closePending(task) || record.inventoryLoading(task) || current?.pending
    || record.inventoryAction(task)?.pending || record.inventoryAction(task)?.accepted; }
  function canFollowUp() { return record.inventoryFollowUp(task) === "available" && !blocked(); }
  function matchingIntegrity(candidate) {
    const result = candidate ?? null;
    return result !== null && current !== null
      && result.location_id === current.summary.location_id
      ? result : null;
  }
  function currentIntegrity() { return matchingIntegrity(current?.window?.integrity); }
  function selectionBlocked() {
    return Boolean(blocked() || !record.sessionReleased(task) || record.sessionState(task) === "active"
      || current?.summary.request_id !== record.requestId(task) || record.inventoryViewUnconfirmed(task));
  }
  function refreshTarget(row) {
    return {node_id:row.node_id, warning:row.warning === null ? null : true,
      viewRevision:current.summary.view_revision, publication:current.summary.request_id};
  }
  function updateSelectionControls() {
    if (headerSelection !== null) {
      headerSelection.checked = current?.summary.selection === "all";
      headerSelection.indeterminate = current?.summary.selection === "partial";
      headerSelection.disabled = current === null || current.summary.scope_selectable_file_count === 0
        || selectionBlocked();
    }
    for (const row of current?.window.rows ?? []) {
      const checkbox = selectionControls.get(row.node_id);
      if (checkbox === undefined) continue;
      checkbox.checked = row.selection === "all";
      checkbox.indeterminate = row.selection === "partial";
      checkbox.disabled = !row.selectable || selectionBlocked();
    }
  }
  function ensureHeader() {
    if (header !== null) return;
    header = createTableHeader(columnHeader, grid, headerColumns, (patch) => {
      if (current !== null && !blocked()) callbacks.onViewChange(current, patch);
    }, () => rows.focus({preventScroll: true}));
  }
  retry.addEventListener("click", () => {
    if (!retry.hidden && !retry.disabled && retry.ariaDisabled !== "true") callbacks.onRetry?.(task, retry);
  });
  editSetup.addEventListener("click", () => {
    if (!editSetup.hidden && !editSetup.disabled) callbacks.onEditSetup?.(task, editSetup);
  });
  refresh.addEventListener("click", () => {
    if (current !== null && canFollowUp()) callbacks.onRefresh(current, null, refresh);
  });
  function openBaselineMenu(event) {
    if (baselineMenuTrigger.disabled || baselineGroup.hidden || current === null) return;
    if (baselineMenuTrigger.ariaExpanded === "true") { baselineMenu.close(true); return; }
    const review = current;
    const owner = task;
    const publication = review.summary.request_id;
    const revision = review.summary.view_revision;
    const actionToken = review.action.token;
    const sessionId = record.sessionId(owner);
    const isCurrent = () => current === review && task === owner && !baselineGroup.hidden
      && !baselineMenuTrigger.disabled && canFollowUp()
      && review.summary.request_id === publication && review.summary.view_revision === revision
      && review.action.token === actionToken && record.sessionId(owner) === sessionId;
    baselineMenu.open(event, baselineGroup, baselineMenuTrigger,
      [{id: "inventory-rebaseline", label: "Rebaseline", run: () => callbacks.onStart?.(review, "rebaseline", baselineMenuTrigger)}], isCurrent);
  }
  for (const [control, mode] of [[baseline, "baseline"], [verify, "verify"]]) {
    control.addEventListener("click", () => {
      if (current !== null && !control.disabled && canFollowUp()) callbacks.onStart?.(current, mode, control);
    });
  }
  copiedVerify.addEventListener("click", () => {
    if (current !== null && !copiedVerify.disabled && canFollowUp()) callbacks.onCopiedStart?.(current);
  });
  acknowledge.addEventListener("click", () => {
    const row = current?.detail?.row;
    if (row !== undefined && row.warning === null && canFollowUp()) callbacks.onVisibility(current, "acknowledge", row.node_id);
  });
  restore.addEventListener("click", () => {
    const row = current?.detail?.row;
    if (row !== undefined && row.warning === null && canFollowUp()) callbacks.onVisibility(current, "restore", row.node_id);
  });

  function renderPresence(state, row, ordinary = {
    item: row.is_container ? null : rowOrdinaryItems.get(row.row_id) ?? null,
    mode: rowOrdinaryMode, sessionId: rowOrdinarySessionId, outcome: rowOrdinaryOutcome,
    superseded: rowOrdinarySuperseded,
  }, reuse = false) {
    // A run that did not complete (for example a resume refused because the
    // ledger was replaced) reports what it did, not what the ledger now attests:
    // only its error/canceled items stay on the row; Details keep the rest. A
    // result the run could not record never reached the ledger, so a finished
    // run's row shows it as the run's result, marked not recorded, until the
    // run is retired (a new integrity run or Close). A later scan's publication
    // supersedes everything else the run said. It is still the run's dated
    // view: a replaced ledger can make it stale (M2-B3b).
    const result = ordinary.item?.result;
    const accounts = ordinary.item !== null && !["error", "canceled"].includes(result);
    const unrecorded = accounts && ordinary.item.recording !== "ok"
      && runOutcome(ordinary.sessionId, ordinary.outcome) !== null;
    // The run's finding describes the file as the run saw it. After a later
    // scan, a row no longer present, or one whose ledger state reads Modified
    // where the run's verified or mismatched result required the file's
    // metadata to match its baseline, has changed since: it shows its current
    // state, and Details keep the run's finding as previous.
    const changedSince = row.presence !== "present"
      || (row.verification_state === "modified" && ["verified", "mismatched"].includes(result));
    const ordinaryItem = (ordinary.superseded === true ? !unrecorded || changedSince
      : accounts && !unrecorded && runEnded(ordinary.sessionId, ordinary.outcome)) ? null : ordinary.item;
    const presentation = record.progressPresentation(task);
    const active = presentation?.activeItem;
    const live = !row.is_container && row.warning === null && row.row_id !== null
      && record.sessionState(task) === "active" && record.currentSnapshot(task)?.session_state === "active"
      && ["baseline", "verify", "rebaseline"].includes(record.sessionKind(task))
      && active?.item_type === "integrity"
      && active.item_id === `${current.summary.location_id}:${row.row_id}`
      && !(ordinary.sessionId === record.sessionId(task) && ordinaryItem !== null);
    const stateKey = row.warning !== null || row.row_id === null ? ""
      : row.presence !== "present" ? row.presence
      : row.is_container ? row.reappeared ? "reappeared"
        : ["error", "unsupported"].includes(row.verification_state) ? row.verification_state : "present"
      : row.verification_state === "mismatched" ? "mismatched"
      : row.reappeared ? "reappeared" : row.verification_state;
    const owner = ({baseline: "Baseline", verify: "Verification", rebaseline: "Rebaseline"})[ordinary.mode] ?? "Integrity";
    // live holds only for baseline, verify and rebaseline sessions, so this is never an inventory scan's "Scanning".
    const liveLabel = sessionActivity(record.sessionKind(task));
    const percent = live && Number.isFinite(presentation.itemPercent) ? presentation.itemPercent : undefined;
    const stateText = live ? liveLabel : ordinaryItem !== null
      ? `${integrityLabel(ordinaryItem.result)}${unrecorded ? ` · ${NOT_RECORDED}` : ""}`
      : row.warning !== null ? "Notice" : integrityLabel(stateKey);
    const title = live ? stateText : ordinaryItem !== null
      ? [owner, integrityLabel(ordinaryItem.result), ordinaryItem.reason, ordinaryItem.recording,
        ordinaryItem.record_disposition, ordinaryItem.detail_omitted_count > 0
          ? `${ordinaryItem.detail_omitted_count} details omitted` : null].filter(Boolean).join(" · ")
      : row.is_container || row.row_id === null ? stateText
        : `${label(row.presence)} · ${label(row.verification_state)}${row.reappeared ? " · Reappeared" : ""}`;
    // Details shares one status slot across items, even within a single run.
    const progressKey = live ? `${record.sessionId(task)}:${active.item_id}` : null;
    const key = JSON.stringify([progressKey, percent, ordinaryItem?.result, stateKey, stateText, title]);
    if (reuse && renderedPresence.get(state) === key) return;
    delete state.dataset.integrityState;
    createIntegrityCell(document, "", "primary",
      live ? "" : ordinaryItem?.result ?? stateKey, live && percent !== undefined ? "verifying" : undefined,
      stateText, percent, state, progressKey);
    if (!live && ordinaryItem !== null) state.dataset.integrityState = ordinaryItem.result;
    state.title = title;
    renderedPresence.set(state, key);
    return stateText;
  }

  function paintHighlight(rowElement, checkbox, row) {
    rowElement.dataset.highlighted = rowElement.ariaSelected = String(highlightedRow(current, row));
    checkbox.ariaLabel = stagedRow(current, row) && highlightedCount > 1
      ? "Select highlighted files only"
      : row.is_container
      ? `Select matching files in folder ${row.display}, including collapsed and off-window files`
      : `Select file ${row.display}`;
  }

  function decorateRow(rowElement, row) {
    rowElement.classList.add("nami-file-row", "nami-inventory-row");
    rowElement.dataset.folder = String(row.is_container);
    rowElement.style.setProperty("--nami-file-depth", String(row.depth));
    const name = element("div", "nami-file-row__cell nami-file-row__name nami-inventory-row__name");
    const disclosure = rowElement.children[0];
    disclosure.classList.add("nami-file-row__disclosure");
    const chevron = element("span", "nami-file-row__chevron");
    chevron.ariaHidden = "true";
    disclosure.append(chevron);
    rowElement.children[1].classList.add("nami-file-row__name-text");
    name.append(...Array.from(rowElement.children));
    if (row.recall) name.append(createAvailabilityGlyph(document));
    const selection = element("div", "nami-file-row__cell nami-file-row__selection");
    const checkbox = element("input", "nami-checkbox");
    checkbox.type = "checkbox";
    checkbox.dataset.action = "inventory-select-row";
    checkbox.checked = row.selection === "all";
    checkbox.indeterminate = row.selection === "partial";
    checkbox.disabled = !row.selectable || selectionBlocked();
    for (const eventName of ["pointerdown", "click", "change"]) {
      checkbox.addEventListener(eventName, (event) => event.stopPropagation());
    }
    // A keyboard step may repaint this row's highlight in place.
    checkbox.addEventListener("change", () => {
      if (current !== null && !checkbox.disabled && selectionControls.get(row.node_id) === checkbox) {
        selectPaintedRow(callbacks, current, committedWindow, row.node_id, checkbox.checked);
      }
    });
    selectionControls.set(row.node_id, checkbox);
    selection.append(checkbox);
    rowElement.replaceChildren(selection, name);
    const state = element("div", "nami-file-row__cell nami-inventory-row__state nami-integrity-row__presence");
    renderPresence(state, row);
    // A scan notice is not an item, so its item cells stay empty.
    const itemCell = (value) => row.warning !== null ? "" : cellText(value);
    const checksum = element("div", "nami-file-row__cell nami-inventory-row__checksum nami-integrity-row__checksum");
    const sizeValue = row.is_container ? row.rollup.size : row.size;
    const size = element("div", "nami-file-row__cell nami-file-row__size nami-inventory-row__size",
      itemCell(byteCount(sizeValue)));
    size.title = row.warning !== null ? "" : row.is_container
      ? `Complete folder files: ${bytes(sizeValue)}${row.rollup.size_overflow ? " (overflow)" : row.rollup.size_partial ? " (partial)" : ""}. Own object size: ${bytes(row.size)}.`
      : `Own file size: ${bytes(sizeValue)}.`;
    const modified = element("div", "nami-file-row__cell nami-plan-row__modified nami-inventory-row__modified",
      itemCell(localTime(row.mtime_ns)));
    modified.title = row.mtime_ns === null ? "" : `Own modified time: ${modifiedTime(row.mtime_ns)}`;
    const notes = element("div", "nami-file-row__cell nami-file-row__notes");
    paintChecksum(row, checksum, notes);
    paintHighlight(rowElement, checkbox, row);
    rowElement.append(state, checksum, size, modified, notes);
  }

  function paintChecksum(row, checksum, notes) {
    const adopted = row.checksum_provenance === "adopted";
    renderText(checksum, row.warning !== null ? "" : cellText(row.recorded_checksum?.slice(0, 8)));
    checksum.title = row.warning !== null ? "" : row.recorded_checksum === null ? "No stored baseline evidence"
      : `${adopted ? "Adopted" : "Stored baseline"} checksum: ${row.recorded_checksum}`;
    const notesText = [row.warning?.detail, adopted ? "Adopted" : null, row.acknowledged ? "Acknowledged" : null,
      row.warning === null && row.is_container && row.rollup.size_overflow ? "Size overflow" : null,
      row.warning === null && row.is_container && row.rollup.size_partial ? "Partial size" : null]
      .filter(Boolean).join(" · ");
    renderText(notes, notesText);
    notes.title = notesText;
  }

  function ensureTree() {
    if (tree !== null) return;
    tree = createTree(rows, {
      emptyText: NO_MATCH_MESSAGE,
      viewportRecord: () => current,
      resized: () => { if (current !== null) header.refresh(); },
      initialActive: activeNodeId === null ? null : {
        nodeId:activeNodeId, visibleIndex:current.window.anchor_visible_index,
      },
      interactionAllowed: () => !blocked(),
      interrupt: () => {
        selectionFocus = null;
        if (current !== null) callbacks.onInterrupt?.(current);
      },
      manualScroll: (first, last) => {
        if (current !== null) callbacks.onFollowOverride?.(current, first, last);
      },
      decorateRow,
      reuseRow: (rowElement, row, previous) => {
        if (!(reuseRows || reuseHighlight) || !sameRow(previous, row, reuseHighlight ? "highlighted" : null)) {
          return false;
        }
        renderPresence(rowElement.children[2], row, undefined, true);
        if (previous.recorded_checksum !== row.recorded_checksum || previous.checksum_provenance !== row.checksum_provenance) {
          paintChecksum(row, rowElement.children[3], rowElement.children[6]);
        }
        if (reuseHighlight) paintHighlight(rowElement, selectionControls.get(row.node_id), row);
        return true;
      },
      requestCancelled: (generation) => {
        if (current !== null) callbacks.onWindowCancelled?.(current, generation);
      },
      activeChanged: (nodeId) => {
        activeNodeId = nodeId;
        const row = current?.window.rows.find(value => value.node_id === nodeId);
        activeRefreshTarget = row === undefined ? null : refreshTarget(row);
        if (current !== null) {
          current.activeNodeId = nodeId;
          current.activeRefreshTarget = activeRefreshTarget;
        }
      },
      context: (nodeId, event, rowElement) => {
        event.preventDefault();
        event.stopPropagation();
        const review = current;
        const owner = task;
        const window = review?.window;
        const row = window?.rows.find((value) => value.node_id === nodeId);
        if (row === undefined) return;
        const actionToken = review.action.token;
        const viewRevision = review.summary.view_revision;
        const publication = review.summary.request_id;
        const sessionId = record.sessionId(owner);
        const followUp = record.inventoryFollowUp(owner);
        const isCurrent = () => current === review && task === owner
          && review.activeNodeId === nodeId && review.action.token === actionToken
          && review.summary.view_revision === viewRevision && review.summary.request_id === publication
          && record.sessionId(owner) === sessionId && record.inventoryFollowUp(owner) === followUp
          && !blocked() && record.closeRecovery(owner) == null;
        const actions = [{ id: "row-details", label: "Show details", run: () => {
          surface.showDetails();
          callbacks.onDetail(review, nodeId);
        } }];
        if (row.is_container && row.expanded !== null) {
          actions.push({ id: "row-collapse", label: row.expanded ? "Collapse" : "Expand",
            run: () => callbacks.onViewChange(review, { collapseNodeId: nodeId, collapsed: row.expanded }) });
        }
        if (row.warning === null && followUp === "available") {
          actions.push({ id: "row-refresh", label: "Refresh selected",
            run: () => callbacks.onRefresh(review, nodeId,
              [...rows.children].find(value => value.dataset.nodeId === nodeId) ?? rows) });
          if (row.presence === "missing" && !row.acknowledged
              && review.summary.request_id === record.requestId(owner) && !record.inventoryViewUnconfirmed(owner)) {
            actions.push({ id: "row-acknowledge", label: "Acknowledge missing",
              run: () => callbacks.onVisibility(review, "acknowledge", nodeId) });
          }
          if (row.presence === "missing" && row.acknowledged
              && review.summary.request_id === record.requestId(owner) && !record.inventoryViewUnconfirmed(owner)) {
            actions.push({ id: "row-restore", label: "Restore missing",
              run: () => callbacks.onVisibility(review, "restore", nodeId) });
          }
        }
        rowMenu.open(event, rowElement, rows, actions, isCurrent, {
          view:"inventory", task_id:owner.id, request_id:publication, expected_revision:viewRevision, node_id:nodeId,
        });
      },
      toggle: (nodeId, expanded) => {
        if (current !== null && !blocked()) callbacks.onViewChange(current, {
          collapseNodeId: nodeId, collapsed: !expanded,
        });
      },
      // Forwards gesture, node and, from keyboard travel, its keyboard mark,
      // row index and origin.
      highlight: typeof callbacks.onHighlight !== "function" ? undefined : (...gesture) => {
        if (current !== null && !blocked()) callbacks.onHighlight(current, ...gesture);
      },
      selectionConflict: () => callbacks.onSelectionConflict(current),
      pendingTravelTarget: () => current === null ? null : callbacks.onTravelTarget?.(current) ?? null,
      activate: (nodeId, event) => {
        if (current === null || blocked() || event !== undefined) return;
        callbacks.onDetail(current, nodeId);
      },
      requestIndex: async (index, generation, offset) => {
        const owner = current;
        const controller = tree;
        if (owner === null || blocked()) {
          controller.finishWindowRequest(generation);
          return;
        }
        const page = await callbacks.onWindow(owner, offset);
        if (current !== owner || tree !== controller) return;
        if (page === null) {
          controller.finishWindowRequest(generation);
          return;
        }
        const {window, summary} = page;
        const focusedCheckbox = [...selectionControls.values()].includes(document.activeElement);
        if (commitTreeWindow(controller, generation, window, {summary})) {
          owner.window = window;
          owner.summary = summary;
          // A focused checkbox whose row left the window returns focus to the list.
          if (focusedCheckbox && !rows.contains(document.activeElement)) rows.focus({preventScroll: true});
        }
      },
    }, ROW_HEIGHT, list, ROW_HEIGHT);
  }

  function commitTreeWindow(controller, generation, window, {
    preferredNodeId = null, reveal = true, passive = false, summary = current.summary,
  } = {}) {
    highlightedCount = summary.highlighted_count;
    reuseRows = committedReview === current && committedPublication === current.summary.request_id
      && committedSessionId === record.sessionId(task) && record.sessionId(task) != null && record.sessionState(task) === "active"
      && ["baseline", "verify", "rebaseline"].includes(record.sessionKind(task))
      && committedWindow?.view_revision === window.view_revision
      && window.view_revision === current.summary.view_revision
      && committedWindow.highlight_revision === window.highlight_revision
      && window.highlight_revision === current.summary.highlight_revision
      && committedWindow.total === window.total;
    // A keyboard step in the same view repaints highlight in place instead of
    // rebuilding every row.
    reuseHighlight = preferredNodeId !== null && committedReview === current
      && committedPublication === current.summary.request_id && committedSessionId === record.sessionId(task)
      && committedWindow?.view_revision === window.view_revision
      && window.view_revision === current.summary.view_revision && committedWindow.total === window.total;
    const ordinary = runAccount(matchingIntegrity(window.integrity));
    const previousItems = rowOrdinaryItems;
    const previousMode = rowOrdinaryMode;
    const previousSessionId = rowOrdinarySessionId;
    const previousOutcome = rowOrdinaryOutcome;
    const previousSuperseded = rowOrdinarySuperseded;
    rowOrdinaryItems = new Map((ordinary?.items ?? []).map((item) => [item.row_id, item]));
    rowOrdinaryMode = ordinary?.mode ?? null;
    rowOrdinarySessionId = ordinary?.session_id ?? null;
    rowOrdinaryOutcome = ordinary?.outcome ?? null;
    rowOrdinarySuperseded = ordinary !== null && supersededRun(ordinary);
    const accepted = passive ? controller.commitPassiveWindow(generation, window)
      : controller.commitWindow(generation, window, preferredNodeId, reveal);
    if (accepted) {
      committedWindow = window;
      committedReview = current;
      committedSessionId = record.sessionId(task);
      committedPublication = current.summary.request_id;
      const retainedIds = new Set(window.rows.map(row => row.node_id));
      for (const nodeId of selectionControls.keys()) {
        if (!retainedIds.has(nodeId)) selectionControls.delete(nodeId);
      }
      const row = window.rows.find(value => value.node_id === activeNodeId);
      if (row !== undefined) activeRefreshTarget = refreshTarget(row);
      else if (activeRefreshTarget !== null && window.anchor_node_id === activeNodeId
          && window.anchor_visible_index !== null) {
        activeRefreshTarget = {...activeRefreshTarget,
          viewRevision:current.summary.view_revision, publication:current.summary.request_id};
      }
      if (current !== null) current.activeRefreshTarget = activeRefreshTarget;
    } else {
      rowOrdinaryItems = previousItems;
      rowOrdinaryMode = previousMode;
      rowOrdinarySessionId = previousSessionId;
      rowOrdinaryOutcome = previousOutcome;
      rowOrdinarySuperseded = previousSuperseded;
    }
    return accepted;
  }

  // The released payload's outcome is authoritative. Before release (outcome
  // null) only the run's own terminal session state is known; both come from
  // the same terminal record, so the fallback cannot contradict the payload.
  function runOutcome(sessionId, outcome) {
    return outcome ?? (sessionId != null && sessionId === record.sessionId(task)
      && record.sessionState(task) !== "active" ? record.sessionState(task) : null);
  }
  function runEnded(sessionId, outcome) {
    return ["failed", "canceled", "refused"].includes(runOutcome(sessionId, outcome));
  }

  // The integrity context is one run's own account, named by its request and
  // session: a dated observation, never current evidence. It feeds no
  // selection, action or count, only what rows and Details say about that run.
  // While an integrity session is the task's current run, only its own
  // account stands: an earlier run's late response does not replace it. An
  // older revision of the same run never replaces a newer one.
  function runAccount(value) {
    const latest = currentIntegrity();
    const runningId = ["baseline", "verify", "rebaseline"].includes(record.sessionKind(task)) ? record.sessionId(task) : null;
    return value !== null && (runningId == null || value.session_id === runningId)
      && !(latest !== null && latest.session_id === value.session_id
        && latest.request_id === value.request_id && latest.revision > value.revision) ? value : null;
  }
  // A later session's scan publication supersedes the run's account.
  function supersededRun(value) {
    return value.session_id !== record.sessionId(task) && value.request_id !== current.summary.scan_request_id;
  }

  function subjectDetails(prefix, subject, folder = false) {
    if (!folder) details.fact(`${prefix} size`, subject === null ? null : `${bytes(subject.size)} (${subject.size} bytes)`, { block: true });
    details.fact(`${prefix} modified`, subject === null ? null : modifiedTime(subject.mtime_ns), { block: folder });
    details.fact(`${prefix} identity`, subject?.file_identity === null || subject === null ? null
      : `${subject.file_identity.volume_serial}:${subject.file_identity.file_index}`);
  }
  function appendFolderScope(row) {
    details.fact("Folder scope", rollupText(row.rollup)
      + (row.rollup.missing > 0 ? ` · ${row.rollup.missing} missing` : "")
      + (row.rollup.acknowledged > 0 ? ` · ${row.rollup.acknowledged} acknowledged` : ""), { block: true });
  }
  function renderDetails() {
    details.paint(paintDetails);
  }
  function paintDetails() {
    const selected = current?.detail ?? null;
    if (selected === null) {
      details.placeholder(!record.closeRetired(task));
      return;
    }
    details.setTitle(selected.row.display);
    // An item's own integrity state replaces the empty status below.
    details.setStatus(selected.state === "loading" ? "Loading current evidence…"
      : selected.state === "unavailable" ? "This item has no current ledger row. Select another item."
      : selected.state === "error" ? taskWording(task, selected.message ?? cause("details_unavailable"), replaced, false)
      : selected.row.warning !== null ? "Scan notice" : selected.row.row_id === null ? "Folder summary" : "");
    const row = selected.row;
    if (row.warning !== null) {
      details.fact("Notice", row.warning.code);
      if (selected.state === "current") {
        details.fact("Path at scan time", formatFilesystemPath(current.summary.root_path, selected.response.snapshot.path), { filesystem: true });
        details.fact("Details", selected.response.snapshot.warning.detail);
      }
      return;
    }
    if (row.row_id === null) {
      if (row.is_container && selected.state === "current") {
        details.fact("Path at scan time", formatFilesystemPath(current.summary.root_path, selected.response.snapshot.path), { filesystem: true });
      }
      if (row.is_container) appendFolderScope(row);
      return;
    }
    if (selected.state !== "current") return;
    const value = selected.response.detail;
    const ordinary = matchingIntegrity(selected.response.integrity) ?? currentIntegrity();
    const ordinaryItem = ordinary?.items.find((item) => item.row_id === row.row_id) ?? null;
    const superseded = ordinary !== null && supersededRun(ordinary);
    // A run older than the window's own leaves the row's status to the window.
    const fresh = runAccount(ordinary) !== null;
    const detailStatus = details.statusSlot();
    const detailStateText = renderPresence(detailStatus, { ...row, presence: value.row.presence,
      verification_state: value.row.verification_state, reappeared: value.row.reappeared_at !== null },
    !row.is_container && fresh
      ? {item:ordinaryItem, mode:ordinary.mode, sessionId:ordinary.session_id, outcome:ordinary.outcome ?? null, superseded}
      : undefined);
    const stateLabel = detailStatus.querySelector(".nami-file-state-label");
    if (!row.is_container && value.row.presence === "present" && stateLabel !== null) {
      renderText(stateLabel, `Present · ${detailStateText}`);
    }
    details.fact("Path", formatFilesystemPath(current.summary.root_path, value.row.path), { filesystem: true });
    if (row.is_container) appendFolderScope(row);
    else {
      details.fact("Checksum", value.attestation?.content.digest ?? "No baseline evidence", {
        fullWidth: true, block: true, className: value.attestation ? "nami-checksum" : "",
      });
      if (value.attestation?.content.provenance === "adopted") details.fact("Checksum source", "Adopted");
      if (value.attestation !== null) details.fact("Observation time", formatLocalDateTime(value.attestation.content.observed_at));
      if (ordinaryItem !== null) {
        const outcome = runOutcome(ordinary.session_id, ordinary.outcome ?? null);
        const owner = ({baseline: "Baseline", verify: "Verification", rebaseline: "Rebaseline"})[ordinary.mode];
        // A run a later session follows is named as the last run, dated by its
        // end (task_status.js lastRunLabel); its outcome is in the run axes.
        details.fact(fresh && !superseded ? `${owner} result${runEnded(ordinary.session_id, outcome) ? ` (run ${outcome})` : ""}`
          : ordinary.session_id !== record.sessionId(task) ? lastRunLabel(ordinary.mode, ordinary.ended_at ?? null)
            : `Previous ${owner} result`, integrityLabel(ordinaryItem.result));
        if (ordinaryItem.reason !== null) details.fact("Result reason", ordinaryItem.reason);
        details.fact("Recording", `${ordinaryItem.recording === "ok" ? "OK" : ordinaryItem.recording}${ordinaryItem.record_disposition === null ? "" : ` · ${ordinaryItem.record_disposition}`}`);
        if (ordinaryItem.detail_omitted_count > 0) details.fact("Omitted result details", String(ordinaryItem.detail_omitted_count));
      }
      if (value.attestation !== null) subjectDetails("Attested", value.attestation.subject);
    }
    subjectDetails("Observed", value.observed, row.is_container);
    details.fact("Last observed", formatLocalDateTime(value.row.last_observed_at), { block: !row.is_container });
    if (!row.is_container && value.row.last_verified_at !== null) details.fact("Last verified", formatLocalDateTime(value.row.last_verified_at));
    for (const [key, date] of [["Missing since", value.row.missing_since], ["Acknowledged", value.row.acknowledged_at],
      ["Reappeared", value.row.reappeared_at]]) {
      if (date !== null) details.fact(key, formatLocalDateTime(date));
    }
    if (value.row.unsupported_reason !== null) details.fact("Unsupported reason", value.row.unsupported_reason);
    if (!row.is_container) {
      if (value.row.verification_invalidated_at !== null) details.fact("Verification invalidated", formatLocalDateTime(value.row.verification_invalidated_at));
      if (value.row.verification_invalidated_reason !== null) details.fact("Invalidation reason", value.row.verification_invalidated_reason);
    }
  }

  function dispose() {
    selectionFocus = null;
    if (current !== null) callbacks.onInterrupt?.(current);
    surface.dispose();
    header?.dispose();
    header = null;
    // A hidden viewport reads 0: the anchor last shown stands.
    if (list.checkVisibility()) saveViewport();
    tree?.dispose();
    tree = null;
    committedWindow = null;
    committedReview = null;
    committedSessionId = null;
    committedPublication = null;
    activeNodeId = null;
    activeRefreshTarget = null;
    rowOrdinaryItems.clear();
    rowOrdinaryMode = null;
    rowOrdinarySessionId = null;
    rowOrdinaryOutcome = null;
    rowOrdinarySuperseded = false;
    renderedProgress = null;
    selectionControls.clear();
    current = null;
    task = null;
  }

  function render(value, view) {
    const focusInDetails = surface.detailsHasFocus();
    const review = record.inventoryReview(value) ?? null;
    if (record.taskId(task) !== record.taskId(value)) dispose();
    if (current !== review) {
      rowMenu.close();
      baselineMenu.close();
      activeNodeId = review?.activeNodeId ?? null;
      activeRefreshTarget = review?.activeRefreshTarget ?? null;
      rowOrdinaryItems.clear();
      rowOrdinaryMode = null;
      rowOrdinarySessionId = null;
      rowOrdinaryOutcome = null;
      rowOrdinarySuperseded = false;
      renderedProgress = null;
    }
    task = value;
    current = review;
    if (tree === null && review?.activeNodeId === review?.window.anchor_node_id
        && Number.isSafeInteger(review?.window.anchor_visible_index)) {
      activeNodeId = review.activeNodeId;
      activeRefreshTarget = review.activeRefreshTarget;
    }
    ensureHeader();
    surface.syncDetails(review !== null);
    surface.restoreDetailsFocus(focusInDetails, review !== null);
    const available = review !== null;
    const syncTask = record.taskKind(value) === "sync-plan" && record.executionExists(value);
    // Verify copied is offered only once the Plan read reports the original
    // execution; an unknown copied truth there leaves admission to the server.
    const copiedExecution = record.originalExecution(value);
    const copiedScopeEmpty = copiedExecution?.has_successful_copied_files === false;
    const unclosed = wording(view?.unclosedNotice);
    const reloadAvailable = unclosed === null && (record.inventoryError(value) ? record.inventoryReloadAvailable(value) === true : review?.reload != null);
    const restored = record.inventoryFollowUp(value) === "read-only";
    const actionBlocked = !available || !canFollowUp();
    refresh.disabled = actionBlocked;
    refresh.hidden = !available || restored;
    // A Sync task's Setup is edited from its Plan.
    replaced = view?.replaced === true;
    const offers = restartOffers(value, replaced);
    const replacement = record.replacement(value);
    const ownSetup = record.taskKind(value) === "inventory" || restored;
    editSetup.hidden = !ownSetup || !offers.editSetup;
    editSetup.disabled = view?.canEditSetup !== true || Boolean(review?.pending);
    // Starting the task again keeps the focus on Retry until its answer.
    retry.hidden = !ownSetup || !offers.retry;
    retry.disabled = replacement === null && view?.canRetry !== true;
    retry.ariaDisabled = replacement === null ? null : "true";
    surface.syncPreviousRun(record.predecessor(value)?.run_token ?? null);
    const startAttempt = inventoryStart(value);
    const stopAttempt = record.stopAttempt(value);
    const stop = stopTarget(value);
    const stopCheck = record.checksStop(value, startAttempt?.recovery);
    const recovery = stopCheck ? stopAttempt.recovery : (startAttempt ?? replacement)?.recovery ?? record.inventoryAction(value)?.recovery;
    renderFilesystemText(rootPath, review?.summary.root_path ?? record.form(value)?.source?.text ?? "");
    rootLine.title = review?.summary.root_path ?? record.form(value)?.source?.text ?? "";
    const ordinary = runAccount(currentIntegrity());
    // The title names the current session's own run; an earlier kept run is
    // attributed by the digest, never titled. A Sync session names its phase.
    const activityKind = ["inventory", "baseline", "verify", "rebaseline"].includes(record.sessionKind(value))
      ? record.sessionKind(value)
      : record.snapshot(value)?.terminal_result?.phases?.find(phase => ["baseline", "verify", "rebaseline"].includes(phase.phase))?.phase
        ?? record.snapshot(value)?.phase;
    const activityLabel = ({baseline: "Baseline", verify: "Verification", rebaseline: "Rebaseline"})[activityKind];
    const activity = activityLabel ?? "Inventory scan";
    const digest = taskStatusDigest(value, false, view);
    const auxiliarySession = ["baseline", "verify", "rebaseline"].includes(record.sessionKind(value));
    // Baseline and Verify activity has every page control; a scan has only Cancel (stop).
    const currentAuxiliary = record.sessionState(value) === "active" && auxiliarySession;
    const control = taskControls(value);
    const ordinaryScan = !record.inventoryError(value) && record.sessionKind(value) === "inventory"
      && !["baseline", "verify", "rebaseline"].includes(activityKind);
    const ledgerOnly = syncTask && record.sessionKind(value) === "sync-execution" && record.sessionReleased(value)
      && available && review.summary.scan_request_id === null;
    // An ended session's own record: a sync execution's from its retained
    // execution, any other from its snapshot. Its linked verification titles
    // the pane as Plan's linked Verify view does; its times close the facts.
    const endedRecord = record.sessionState(value) === "active" ? null
      : record.sessionKind(value) === "sync-execution" ? selectTaskExecution(value).execution
        : record.currentSnapshot(value);
    const linkedVerify = ledgerOnly ? linkedVerifyOutcome(endedRecord?.result) : null;
    // A session that never started has no completion to state.
    const completion = endedRecord?.started_at == null ? null : completionText(endedRecord.started_at, endedRecord.ended_at,
      endedOutcome(endedRecord.result ?? endedRecord.terminal_result, record.sessionState(value), linkedVerify?.phase));
    const statusTitle = record.drainUnavailable(value) ? digest.title : ledgerOnly ? linkedVerify?.title ?? "Current ledger"
      : currentAuxiliary ? lifecycleTitle(control.state, sessionSubject(record.sessionKind(value)))
      : auxiliarySession || ordinaryScan ? digest.title
      : startAttempt !== null || record.sessionState(value) === "active" ? digest.title
      : record.sessionState(value) === "refused" ? `${activityLabel ?? "Scan"} did not start`
        : record.sessionState(value) === "failed" ? `${activity} failed`
          : record.sessionState(value) === "canceled" ? `${activity} canceled` : `${activity} completed`;
    const selectionText = available
      ? `${review.summary.selected_file_count} of ${review.summary.selectable_file_count} files selected`
        + (review.summary.hidden_selected_file_count > 0
          ? ` · ${review.summary.hidden_selected_file_count} hidden by filters or search` : "")
      : "";
    const scanScope = review?.summary.scan_scope;
    const hasScan = available && review.summary.scan_request_id !== null;
    const scopeLabel = scanScope?.kind === "location" ? "Entire location"
      : scanScope?.kind === "item" ? `Item: ${scanScope.path}`
      : scanScope?.kind === "folder" ? `Folder: ${scanScope.path} (including subfolders)` : "Selected items";
    const detailScopeLabel = scanScope?.kind === "item" ? `Item: ${formatFilesystemPath(review.summary.root_path, scanScope.path)}`
      : scanScope?.kind === "folder" ? `Folder: ${formatFilesystemPath(review.summary.root_path, scanScope.path)} (including subfolders)` : scopeLabel;
    const detailPublication = available
      ? hasScan ? `${review.summary.scan_request_id === record.requestId(value) ? "Displayed scan" : "Previous published scan"}: ${detailScopeLabel}` : "Current ledger · No inventory scan" : "";
    const scanCounts = hasScan
      ? `${review.summary.observed_count} observed · ${review.summary.missing_count} missing · ${review.summary.warning_count} notices from this scan.${scanScope.kind === "location" ? "" : " Other inventory items were not rescanned."}` : "";
    const action = record.inventoryAction(value);
    const checkEnabled = recovery?.canCheck === true && recovery.checking !== true
      && (stopCheck || startAttempt === null || startAttempt.running === true);
    // A load error directs to Reload view when it offers one, otherwise to Refresh
    // inventory; it prints only while that control is usable. A replaced ledger
    // directs to no control here.
    const errorControlUsable = record.inventoryError(value)?.code === "ledger_restored"
      || (reloadAvailable ? !record.inventoryLoading(value) && !record.closePending(value) : !actionBlocked);
    const guidance = (record.inventoryError(value) ? errorControlUsable
      ? taskWording(value, record.inventoryError(value), replaced, false) : "Inventory view unavailable." : null)
      ?? (stopCheck ? null : recoveryNotice((startAttempt ?? replacement)?.recovery, checkEnabled))
      ?? (replacement === null ? taskWording(value, review?.message, replaced, false) : null) ?? (record.inventoryLoading(value) ? "Loading inventory view…" : "");
    const actionNotice = action?.kind === "integrity-control"
      ? controlNotice(action, checkEnabled) : recoveryNotice(action?.recovery, checkEnabled) ?? taskWording(value, action?.message, replaced, false);
    // A canceled or failed Refresh published nothing: earlier rows stay, but only
    // another Refresh makes them selectable, and the facts are not that run's.
    const unpublishedRefresh = available && record.sessionKind(value) === "inventory"
      && ["canceled", "failed"].includes(record.sessionState(value)) && review.summary.request_id !== record.requestId(value);
    const refreshAgain = unpublishedRefresh && !actionBlocked && !record.inventoryError(value)
      ? "Select Refresh inventory again to select files or use Baseline or Verify." : "";
    const currentPublication = available && review.summary.request_id === record.requestId(value) && !record.inventoryViewUnconfirmed(value);
    const copiedOffered = available && !restored && syncTask && !currentAuxiliary && copiedExecution != null;
    const copiedReady = !copiedScopeEmpty && currentPublication && !actionBlocked;
    // An automatic Verify that did not finish can be run again; what one that finished found stays.
    const verifyCopiedAgain = copiedOffered && copiedReady && ["canceled", "incomplete"].includes(linkedVerify?.outcome)
      ? "Select Verify copied to check the copied files." : "";
    const publicationAdvice = restored ? "Saved check. The current ledger is read-only here."
      : !available ? "" : !hasScan ? actionBlocked || refreshAgain ? "Current ledger; no inventory scan." : "Current ledger; use Refresh to scan this location."
      : [review.summary.scan_request_id === record.requestId(value) ? "" : "Showing the previous published scan.",
        review.summary.scan_complete ? "" : "The displayed scan is incomplete.",
        scanScope.kind === "location" ? "" : "Only the selected scope was rescanned."].filter(Boolean).join(" ");
    // The ended run's statement (endedRunStatement): its advice, then its
    // recording and audit warnings whatever its headline, then those of an
    // earlier integrity run a later session follows, attributed to that run.
    const activityAdvice = digest.advice.join(" ");
    const warningAdvice = joinDistinctText([digest.warnings.full.join(" "), digest.earlier]);
    const lifecycleSubject = sessionSubject(record.sessionKind(value)) ?? "Inventory scan";
    // The card's toggle model; the lifecycle wording names Resume only while it is usable.
    const controlBlocked = Boolean(record.closeHoldsReview(value) || current?.pending
      || action?.pending || action?.accepted || record.drainUnavailable(value));
    const toggleModel = { controls: currentAuxiliary, control, pauseBlocked: controlBlocked };
    const page = currentAuxiliary ? { ...toggleModel, details: available } : { bulkResume: view?.bulkResumeAvailable === true, details: available };
    const controlAdvice = record.sessionState(value) === "active"
      ? lifecycleAdvice(control.state, lifecycleSubject, page) : "";
    // A live run's audit warning leads, beside the lifecycle wording, until the
    // run's terminal state; its result's warnings then take over (liveWarnings).
    const liveAdvice = currentAuxiliary ? digest.liveWarnings.full.join(" ") : "";
    // A Sync task's Retry and Edit setup are on its Sync page, and so is why a start was refused.
    const againNotice = (ownSetup || replacement !== null) && replacement?.recovery?.message == null
      ? wording(startAgainNotice(value)) : null;
    // A scan that ended without one left nothing to review; reading again finds none.
    const unscanned = !available && !auxiliarySession && !record.inventoryError(value) && !record.inventoryLoading(value)
      && (record.sessionState(value) === "canceled"
        || (record.sessionKind(value) === "inventory" && ["failed", "refused"].includes(record.sessionState(value))))
      ? joinDistinctText(["No scan was recorded.", ownSetup && againNotice === null && replacement === null ? restartAdvice(value, offers) : ""]) : "";
    // While updates are lost, a usable Check outcome or Reload view still works and says
    // so; a read starts once the session is released, or during a Baseline or Verify.
    const statusText = record.drainUnavailable(value) ? joinDistinctText([digest.detail, ...(unclosed !== null ? [] : [
      checkEnabled ? recoveryNotice(recovery, true) : null,
      reloadAvailable && !record.inventoryLoading(value) && !record.closePending(value)
        && (record.sessionReleased(value) || currentAuxiliary)
        ? wording(record.inventoryError(value) ?? review?.reload?.message) : null])])
      : unclosed !== null ? joinDistinctText([unclosed, warningAdvice]) : joinDistinctText([liveAdvice, wording(view?.keptNotice), joinDistinctText([
      publicationAdvice, refreshAgain, verifyCopiedAgain, activityAdvice, unscanned, againNotice, warningAdvice, controlAdvice,
      guidance, actionNotice, stopNotice(stopAttempt, stopCheck, checkEnabled),
      reloadAvailable && !record.inventoryLoading(value) && !record.closePending(value) ? wording(review?.reload?.message) : null,
      ordinary?.gap ? "Integrity event history has gaps; live results may be incomplete." : "",
      available && !restored && syncTask && copiedScopeEmpty && record.sessionReleased(value)
        ? review.summary.selectable_file_count === 0
          ? "Execution copied no files successfully. There are no files available for verification."
          : review.summary.selected_file_count > 0 && !blocked() && !record.inventoryViewUnconfirmed(value)
            && review.summary.request_id === record.requestId(value)
            ? "Execution copied no files successfully. Use Verify selected to check the selected files."
            : "Execution copied no files successfully. Select available files for verification." : "",
    ]) || (record.sessionState(value) === "active"
      ? lifecycleGuidance(control.state, lifecycleSubject, page)
      : auxiliarySession ? lifecycleGuidance(control.state, lifecycleSubject, page, true)
        : "Review items or select files for integrity checks.")]);
    // The server's capabilities decide which control is offered; the
    // dispatcher still decides each request.
    reviewStatus.render({
      owner: record.controlOwner(value), sessionKind: record.sessionKind(value),
      subject: stop?.subject ?? sessionSubject(record.sessionKind(value)), ...toggleModel, cancelBlocked: controlBlocked,
      ...(stop === null ? null : { controls: true, control: { ...control, canStop: stop.canStop }, cancelBlocked: false }),
      check: recovery?.canCheck === true
        ? { disabled: !checkEnabled } : null,
      reload: reloadAvailable ? { disabled: Boolean(record.inventoryLoading(value) || record.closePending(value)) } : null,
      title: statusTitle, facts: available ? [
          // The status line is a live region; ticking progress stays here in the facts.
          // The activity label keeps "3 of 10 items" apart from the rollup's item count; it never stands alone.
          // A paused run's title already names it, and the run is not doing it.
          currentAuxiliary && !record.drainUnavailable(value) && progressFacts(digest.progress) !== null
            ? progressFacts(digest.progress, control.state === "paused" ? null : sessionActivity(record.sessionKind(value))) : null,
          unpublishedRefresh ? null : completion,
          `${unpublishedRefresh && hasScan ? "Previous scan: " : ""}${rollupText(review.summary.rollup)}`,
        ].filter(Boolean).join(" · ")
        : record.sessionState(value) === "active" && !record.inventoryError(value) ? loadingFacts(value, digest.progress) : null,
      factsTitle: available && !review.summary.filters.includes("acknowledged")
        ? `${review.summary.rollup.acknowledged} acknowledged items hidden as matches; folder context may remain. Show them with the Acknowledged filter.` : "",
      status: statusText, tone: record.drainUnavailable(value) ? digest.state : record.inventoryError(value) ? "attention" : digest.state,
      progress: digest.progress,
    });
    renderFilesystemText(globalScanFacts, available
      ? `${detailPublication}${hasScan ? ` · ${review.summary.scan_complete ? "complete" : "incomplete"} · ${scanCounts}` : ""}` : "");
    if (!available) {
      reviewToolbar.render({ scope: record.taskId(value) });
      rows.replaceChildren();
      list.ariaRowCount = "1";
      header.render({ disabled: true });
      rowMenu.close();
      for (const control of [baselineGroup, verify, copiedVerify]) control.hidden = true;
      baselineMenu.close();
      updateSelectionControls();
      detailActions.hidden = true;
      scopeHint.hidden = true;
      return;
    }
    renderText(globalFacts, `${selectionText}. ${rollupText(review.summary.rollup, false)}. ${review.summary.rollup.acknowledged} acknowledged items.`);
    // The ended integrity run's kept result, also while a later session follows
    // it (then named as the last run, with its end and outcome:
    // endedRunStatement); before its release, the current run's own result.
    const keptRun = ordinary?.complete === true ? ordinary : null;
    const lastRun = keptRun !== null && keptRun.session_id !== record.sessionId(value)
      ? endedRunStatement(keptRun.result, keptRun.mode, keptRun.outcome, keptRun.ended_at ?? null) : null;
    const runResult = keptRun?.result ?? (auxiliarySession ? record.currentSnapshot(value)?.terminal_result ?? null : null);
    updateText(globalRunAxes, runResult === null ? ""
      : [lastRun?.lastOutcome, ...recordingAxes(runResult)].filter(Boolean).join(" · "));
    globalRunAxes.hidden = runResult === null;
    const runIssues = runResult === null ? "" : recordingIssues(runResult).join(" · ");
    updateText(globalRunIssues, runIssues);
    globalRunIssues.hidden = runIssues === "";
    const selected = review.detail?.row ?? null;
    const domain = selected !== null && selected.warning === null;
    const currentOrdinary = currentAuxiliary;
    const canStart = !actionBlocked && currentPublication && review.summary.selected_file_count > 0;
    baselineGroup.hidden = currentOrdinary || restored;
    baseline.disabled = baselineMenuTrigger.disabled = !canStart;
    verify.hidden = currentOrdinary || restored;
    verify.disabled = !canStart;
    renderText(verify, syncTask ? "Verify selected" : "Verify");
    copiedVerify.hidden = !copiedOffered;
    copiedVerify.disabled = !copiedReady;
    const missingCount = selected?.is_container ? selected.rollup.missing
      : selected?.presence === "missing" && !selected.acknowledged ? 1 : 0;
    const acknowledgedCount = selected?.is_container ? selected.rollup.acknowledged
      : selected?.presence === "missing" && selected.acknowledged ? 1 : 0;
    detailActions.hidden = restored || !domain || (missingCount === 0 && acknowledgedCount === 0);
    renderText(acknowledge, selected?.is_container ? "Acknowledge all" : "Acknowledge");
    renderText(restore, selected?.is_container ? "Restore all" : "Restore");
    acknowledge.hidden = !domain || missingCount === 0;
    acknowledge.disabled = actionBlocked || !currentPublication;
    restore.hidden = !domain || acknowledgedCount === 0;
    restore.disabled = actionBlocked || !currentPublication;
    const scopeHintText = domain && selected.is_container
      ? "Includes all missing items below this folder, even hidden items. Restore changes visibility only."
      : domain && acknowledgedCount > 0 ? "Restore visibility does not restore the missing file." : "";
    renderText(scopeHint, scopeHintText);
    scopeHint.hidden = detailActions.hidden || scopeHintText === "";
    const counts = Object.fromEntries(FACETS.map(([key]) => [key,
      key === "notice" ? review.summary.warning_count
        : key === "recall" ? review.summary.recall_item_count : review.summary.rollup[key]]));
    const total = review.summary.rollup.domain_count + review.summary.warning_count;
    counts.all = total - review.summary.rollup.acknowledged;
    // app.js: changeInventoryView and queueReviewFollow refuse while closing, loading or
    // a review request holds the slot (a view read queues search). Inventory actions
    // do not hold that slot. Search queues behind an unresolved Integrity start;
    // filters also wait while an action is pending or accepted, because a start
    // is bound to the reviewed view revision and counts.
    const admitted = !record.closePending(value) && !record.inventoryLoading(value);
    reviewToolbar.render({
      scope: record.taskId(value), owner: review, query: review.summary.search_query, queued: review.queuedSearchQuery,
      viewPending: review.pending === "view",
      admits: {
        search: admitted && (review.pending === null || review.pending === "view"),
        filters: admitted && review.pending === null && !blocked(),
        navigation: admitted && review.pending === null,
      },
      selected: review.summary.filters, counts, matched: review.summary.matched_item_count, total,
      follow: review.follow,
    });
    header.render({ sortColumn: review.summary.sort_column, sortDirection: review.summary.sort_direction,
      disabled: Boolean(blocked()) });
    ensureTree();
    if (review.pending === "selection" && selectionFocus === null) {
      if (document.activeElement === headerSelection) selectionFocus = {nodeId:null, control:headerSelection};
      else {
        const focused = [...selectionControls].find(([, control]) => control === document.activeElement);
        if (focused !== undefined) selectionFocus = {nodeId:focused[0], control:focused[1]};
      }
    }
    const replacingRows = committedWindow !== review.window || review.keyboardRevealWindow === review.window;
    if (replacingRows) {
      const focusedCheckbox = [...selectionControls].find(([, control]) => control === document.activeElement)?.[0];
      const scrollTop = review.scrollTop ?? list.scrollTop;
      const keyboard = review.keyboardRevealWindow === review.window;
      // A table created again shows the review at its left viewport (data_table.js).
      const reopening = committedWindow === null && !keyboard;
      tree.setScrollTop(scrollTop);
      const generation = tree.beginWindowRequest();
      commitTreeWindow(tree, generation, review.window, {
        preferredNodeId: keyboard ? review.summary.highlight_focus_node_id : null,
        reveal: keyboard, passive: review.passiveRevealWindow === review.window,
      });
      review.passiveRevealWindow = null;
      if (reopening) tree.restoreViewport(scrollTop, focusedIndex(review));
      else if (!keyboard) tree.setScrollTop(scrollTop);
      if (focusedCheckbox !== undefined && review.pending !== "selection") {
        selectionControls.get(focusedCheckbox)?.focus?.({preventScroll: true});
      }
      review.keyboardRevealWindow = null;
    }
    const active = record.progressPresentation(value)?.activeItem;
    const progressKey = JSON.stringify([record.sessionId(value), record.sessionKind(value), record.sessionState(value),
      record.snapshot(value)?.session_id, record.snapshot(value)?.session_state, active?.item_type,
      active?.item_id, record.progressPresentation(value)?.itemPercent]);
    // A finished run (also a completed one) may add or drop a row's not-recorded marker.
    const ended = runOutcome(rowOrdinarySessionId, rowOrdinaryOutcome) !== null;
    if (!replacingRows && renderedProgress?.key !== progressKey) {
      for (const row of review.window.rows) {
        const itemId = `${review.summary.location_id}:${row.row_id}`;
        if (renderedProgress?.ended === ended && itemId !== active?.item_id
            && itemId !== renderedProgress?.itemId) continue;
        const rowElement = selectionControls.get(row.node_id)?.parentElement?.parentElement;
        if (rowElement !== undefined && rowElement !== null) renderPresence(rowElement.children[2], row, undefined, true);
      }
    }
    if (!replacingRows && (paintedNode !== review.localNodeId || paintedRange !== review.stagedRevision)) {
      for (const row of review.window.rows) {
        const checkbox = selectionControls.get(row.node_id);
        if (checkbox) paintHighlight(checkbox.parentElement.parentElement, checkbox, row);
      }
    }
    paintedNode = review.localNodeId;
    paintedRange = review.stagedRevision;
    renderedProgress = {key:progressKey, itemId:active?.item_id, ended};
    const follow = review.follow;
    if (Number.isSafeInteger(follow?.scrollOffset)) {
      tree.setPassiveScrollOffset(follow.scrollOffset, follow.scrollExplicit === true);
      follow.scrollOffset = null;
    }
    saveViewport();
    updateSelectionControls();
    if (selectionFocus !== null && review.pending !== "selection") {
      const retained = selectionFocus;
      selectionFocus = null;
      const control = retained.nodeId === null ? headerSelection : selectionControls.get(retained.nodeId);
      if (!selectionBlocked() && control !== undefined && !control.disabled
          && (document.activeElement === document.body || document.activeElement === retained.control)) {
        control.focus({preventScroll:true});
      }
    }
    header.refresh();
    renderDetails();
    rowMenu.reconcile();
    baselineMenu.reconcile();
  }

  return Object.freeze({ element: pane, render, suspend: surface.suspend, dispose, focusPreviousRun: surface.focusPreviousRun, userGesture: () => tree?.userGesture() });
}
