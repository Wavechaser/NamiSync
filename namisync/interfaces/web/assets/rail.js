import * as record from "./task_record.js";
import { createIcon } from "./icons.js";
import { createActionMenu, createFilterMenu } from "./filter_menu.js";
import { paintProgress, renderText, updateText } from "./render.js";
import { cause, wording } from "./causes.js";
import { TASK_GROUPS, bulkControlAvailability, cardTone, closeFinishedRule, railDigest, restartOffers, selectTaskExecution, stoppableCount, taskErrorText, taskRecoveryActions, taskWording } from "./task_status.js";

// The bulk requests, by the action each sends. unusable: why its entry cannot be used while none runs.
const BULK_ACTIONS = Object.freeze({
  pause: Object.freeze({ label: "Pause all", running: wording(cause("pausing_all")), unusable: "Nothing can be paused now." }),
  resume: Object.freeze({ label: "Resume all", running: "Resuming all tasks…", unusable: "Nothing can be resumed now." }),
  // Always confirmed first (task_commands.js stopAllTasks); this words the cancel it then sends.
  cancel: Object.freeze({ label: "Stop all", running: "Requesting cancel…", unusable: "Nothing can be stopped now." }),
  // Always confirmed first too (task_commands.js closeFinishedTasks).
  close: Object.freeze({ label: "Close finished tasks", running: "Closing tasks…", unusable: wording(cause("close_nothing")) }),
});

// The pages a render can name; any other value is a caller's mistake.
const PAGES = Object.freeze(["task", "draft", "settings", "history", "locations", "database"]);

export function createTaskRail({ onCreate, onSelect, onClose, onRetryUpdates, onHistory, onSettings, onPauseAll, onResumeAll, onStopAll,
  onCloseFinished }) {
  if (![onCreate, onSelect, onClose, onRetryUpdates, onHistory, onSettings, onPauseAll, onResumeAll, onStopAll, onCloseFinished]
    .every((callback) => typeof callback === "function")) {
    throw new TypeError("task rail callbacks must be callable");
  }
  const rail = document.createElement("nav");
  rail.classList.add("nami-task-rail");
  rail.ariaLabel = "Task navigation";

  const header = document.createElement("div");
  header.classList.add("nami-task-rail__header");
  const create = document.createElement("button");
  create.classList.add("nami-button", "nami-button--clear", "nami-task-rail__create");
  create.type = "button";
  create.append(createIcon(document, "add-square-multiple", "lg"));
  create.ariaLabel = "New task";
  create.title = "New task";
  create.addEventListener("click", onCreate);
  const actions = createActionMenu("Actions", [
    { id: "pause-all", label: BULK_ACTIONS.pause.label, glyph: "pause", run: onPauseAll },
    { id: "resume-all", label: BULK_ACTIONS.resume.label, glyph: "play", run: onResumeAll },
    { id: "stop-all", label: BULK_ACTIONS.cancel.label, glyph: "stop", run: () => onStopAll(actions.trigger) },
    { id: "close-finished", label: BULK_ACTIONS.close.label, glyph: "dismiss", run: () => onCloseFinished(actions.trigger) },
  ], { id: "new-task", glyph: "add-square-multiple", button: create });
  // The bulk result stays readable until the next bulk request replaces it.
  const notice = document.createElement("p");
  notice.classList.add("nami-task-rail__notice");
  notice.setAttribute("role", "status");
  // Beside the notice of a late answer, whose entry is in a closed menu.
  const check = document.createElement("button");
  check.type = "button";
  check.classList.add("nami-button", "nami-task-rail__check");
  check.hidden = true;
  let checkOutcome = null;
  check.addEventListener("click", () => { if (check.ariaDisabled !== "true") checkOutcome?.(); });
  const membership = document.createElement("p");
  membership.classList.add("nami-task-rail__notice");
  membership.setAttribute("role", "status");
  const retryList = document.createElement("button");
  retryList.type = "button";
  retryList.classList.add("nami-button", "nami-task-rail__retry-list");
  renderText(retryList, "Retry task list");
  let recovery = null;
  retryList.addEventListener("click", () => recovery?.retry());
  // The filter only hides cards: every task keeps its row, its count and its
  // place in the bulk controls. The choice lasts as long as the page.
  let groups = new Set();
  let currentId = null;
  const filter = createFilterMenu(TASK_GROUPS, (next) => { groups = next; applyFilter(); }, "Filter", "task", true);
  const hiddenCount = document.createElement("p");
  hiddenCount.classList.add("nami-task-rail__hidden");
  const controls = document.createElement("div");
  controls.classList.add("nami-task-rail__controls");
  controls.append(filter.element, actions.element, create);
  // One press is one action: the focus moves between these controls while a key is held.
  controls.addEventListener("keydown", (event) => {
    if (event.repeat && ["Enter", " "].includes(event.key)) event.preventDefault();
  });
  header.append(controls, hiddenCount, notice, check, membership, retryList);

  const list = document.createElement("div");
  list.classList.add("nami-task-rail__items");
  // The gaps above and below the list belong to the rail itself. A card
  // under the pointer is never the subject of these actions.
  rail.addEventListener("contextmenu", (event) => {
    if (event.target === rail || list.contains(event.target)) {
      event.preventDefault();
      actions.openAt(event.clientX, event.clientY);
    }
  });
  list.addEventListener("keydown", (event) => {
    if (event.key !== "ContextMenu" && !(event.shiftKey && event.key === "F10")) return;
    event.preventDefault();
    const rect = event.target.getBoundingClientRect();
    actions.openAt(rect.left, rect.bottom);
  });
  // The rail bottom: History, the one entrance History and Data share (the
  // title strip's selector switches between them), then Settings.
  function pageButton(className, glyph, label, onClick) {
    const value = document.createElement("button");
    value.classList.add("nami-task-card", className);
    value.type = "button";
    value.append(createIcon(document, glyph, "sm"));
    const text = document.createElement("span");
    renderText(text, label);
    value.append(text);
    value.addEventListener("click", onClick);
    return value;
  }
  const history = pageButton("nami-task-rail__history", "database-settings", "History and Data", onHistory);
  const settings = pageButton("nami-task-rail__settings", "settings", "Settings", onSettings);
  rail.append(header, list, history, settings);
  const entries = new Map();
  const emptySlot = document.createElement("button");
  emptySlot.classList.add("nami-button", "nami-task-rail__empty-slot");
  emptySlot.type = "button";
  const emptyText = document.createElement("span");
  renderText(emptyText, "New Task");
  emptySlot.append(createIcon(document, "add-square-multiple", "lg"), emptyText);
  emptySlot.addEventListener("click", onCreate);

  // focused: the element that holds the focus, or is about to.
  function applyFilter(focused = document.activeElement ?? null) {
    const counts = Object.fromEntries([["all", entries.size], ...TASK_GROUPS.map(([key]) => [key, 0])]);
    let hidden = 0;
    for (const [taskId, entry] of entries) {
      counts[entry.group] += 1;
      // The current task always shows; a card with the focus stays until it leaves.
      const hide = groups.size > 0 && !groups.has(entry.group) && taskId !== currentId
        && !(focused !== null && entry.row.contains(focused));
      if (entry.row.hidden !== hide) entry.row.hidden = hide;
      if (hide) hidden += 1;
    }
    filter.element.hidden = entries.size === 0;
    filter.render(groups, counts, false, groups.size === 0 ? null : entries.size - hidden, entries.size);
    hiddenCount.hidden = hidden === 0;
    renderText(hiddenCount, hidden === 0 ? "" : `${hidden} task${hidden === 1 ? "" : "s"} hidden by the filter.`);
  }
  // A press in the rail moves the focus before its click lands, so its cards
  // keep their places until the render that follows. A window that loses the
  // focus keeps its active element, and so the card.
  list.addEventListener("focusout", (event) => {
    if (!rail.matches(":active")) applyFilter(event.relatedTarget ?? document.activeElement);
  });

  // closable: whether some task can be proposed to be closed with others, whatever the
  // dialog's boxes then leave out.
  function renderBulkControl(tasks, bulkControl, batch, closable) {
    const available = { ...bulkControlAvailability(tasks, batch), cancel: stoppableCount(tasks) > 0, close: closable };
    const running = bulkControl?.running === true;
    const waiting = running ? `Waiting for ${BULK_ACTIONS[bulkControl.action].label} to answer.` : null;
    const reason = (action) => waiting ?? (available[action] ? null : BULK_ACTIONS[action].unusable);
    actions.render({ "pause-all": reason("pause"), "resume-all": reason("resume"), "stop-all": reason("cancel"),
      "close-finished": reason("close") });
    const checkable = running && bulkControl.recovery?.canCheck === true;
    if (!checkable && document.activeElement === check) actions.trigger.focus();
    check.hidden = !checkable;
    check.ariaDisabled = String(checkable && bulkControl.recovery.checking === true);
    renderText(check, checkable ? `Check ${BULK_ACTIONS[bulkControl.action].label} outcome` : "");
    checkOutcome = checkable ? { pause: onPauseAll, resume: onResumeAll, cancel: () => onStopAll(actions.trigger),
      close: () => onCloseFinished(actions.trigger) }[bulkControl.action] : null;
    renderText(notice, running ? wording(bulkControl.recovery?.message) ?? BULK_ACTIONS[bulkControl.action].running
      : wording(bulkControl?.message) ?? "");
  }

  // page: the page shown ("task", "draft", "settings", "history", "locations" or "database"); a task is
  // current only on the task page and on its own Setup draft. views: each task's render view from app.js, by task id.
  // batch: what the bulk controls can do to the page's pair batch, or null.
  function render(tasks, selectedTaskId, createAttempt, page = "task", bulkControl = null, views = new Map(), listRecovery = null,
    batch = null) {
    if (!PAGES.includes(page)) throw new TypeError(`unknown page ${page}`);
    const checkCreate = createAttempt?.recovery?.canCheck === true;
    create.disabled = createAttempt?.recovery?.state === "fixed-unknown"
      || (createAttempt?.running === true && (!checkCreate || createAttempt.recovery.checking));
    create.ariaLabel = checkCreate ? "Check new task outcome" : "New task";
    create.title = create.ariaLabel;
    emptySlot.disabled = create.disabled;
    emptySlot.ariaLabel = create.ariaLabel;
    emptySlot.title = create.title;
    history.ariaCurrent = page === "history" || page === "locations" || page === "database" ? "page" : "false";
    settings.ariaCurrent = page === "settings" ? "page" : "false";
    recovery = listRecovery;
    membership.hidden = recovery === null;
    renderText(membership, wording(recovery?.message) ?? "");
    retryList.hidden = recovery === null;
    retryList.disabled = recovery?.checking === true;
    if (tasks.length === 0) {
      for (const entry of entries.values()) {
        entry.row.remove();
      }
      entries.clear();
      if (emptySlot.parentNode !== list) {
        list.append(emptySlot);
      }
      applyFilter();
      renderBulkControl(tasks, bulkControl, batch, false);
      return;
    }
    emptySlot.remove();
    const retained = new Set(tasks.map((task) => record.taskId(task)));
    for (const [taskId, entry] of entries) {
      if (!retained.has(taskId)) {
        entry.row.remove();
        entries.delete(taskId);
      }
    }
    let closable = false;
    for (const [index, task] of tasks.entries()) {
      let entry = entries.get(record.taskId(task));
      if (entry === undefined) {
        const row = document.createElement("div");
        row.classList.add("nami-task-rail__row");
        const select = document.createElement("button");
        select.classList.add("nami-task-card");
        select.type = "button";
        const title = document.createElement("span");
        title.classList.add("nami-task-card__title");
        const status = document.createElement("span");
        status.classList.add("nami-task-card__status");
        const paths = document.createElement("span");
        paths.classList.add("nami-task-card__paths");
        const source = document.createElement("span");
        const target = document.createElement("span");
        const sourceLabel = document.createElement("span");
        const targetLabel = document.createElement("span");
        for (const [value, caption] of [[source, sourceLabel], [target, targetLabel]]) {
          const pathRow = document.createElement("span");
          pathRow.classList.add("nami-labeled-path");
          value.classList.add("nami-labeled-path__value");
          pathRow.append(caption, value);
          paths.append(pathRow);
        }
        const progress = document.createElement("span");
        progress.classList.add("nami-progress", "nami-progress--inline", "nami-task-card__progress");
        progress.setAttribute("role", "progressbar");
        progress.ariaValueMin = "0";
        progress.ariaValueMax = "100";
        const progressBar = document.createElement("span");
        progressBar.classList.add("nami-progress__bar");
        progress.append(progressBar);
        select.append(title, status, paths, progress);
        select.addEventListener("click", () => onSelect(record.taskId(task)));
        const close = document.createElement("button");
        close.classList.add("nami-icon-button", "nami-button--clear", "nami-task-rail__close");
        close.type = "button";
        close.append(createIcon(document, "dismiss", "sm"));
        close.addEventListener("click", () => onClose(record.taskId(task)));
        const retry = document.createElement("button");
        retry.classList.add("nami-button", "nami-task-rail__retry");
        retry.type = "button";
        retry.addEventListener("click", () => onRetryUpdates(record.taskId(task)));
        row.append(select, retry, close);
        entry = { row, select, title, status, source, target, sourceLabel, targetLabel, progress, retry, close };
        entries.set(record.taskId(task), entry);
        // A task new to the rail always shows, whatever created it.
        groups = new Set();
      }
      const current = (page === "task" || page === "draft") && record.taskId(task) === selectedTaskId;
      entry.select.ariaCurrent = current ? "page" : "false";
      const view = views.get(record.taskId(task));
      const digest = railDigest(task, !current, view);
      const { group, withheld } = closeFinishedRule(task, view, digest);
      entry.group = group;
      closable ||= withheld === null;
      const offers = restartOffers(task, view?.replaced === true);
      const errorText = taskErrorText(task, !current);
      const recovery = taskRecoveryActions(task);
      const {checkRelease, checkClose, closeUnavailable} = recovery;
      updateText(entry.title, closeUnavailable ? "Outcome unavailable" : digest.title);
      const closeReason = wording(view?.closeBlockReason);
      // A card names no control of the task's page. Selecting a task reads its
      // Inventory again, a sync task's only from its Integrity pane.
      const inventoryError = record.inventoryError(task);
      const readsAgain = !current && inventoryError?.code !== "inventory_refused_scan"
        && (record.taskKind(task) === "inventory" || record.workPane(task) === "verify");
      const inventoryErrorText = ["inventory_unavailable", "inventory_changed", "inventory_refused_scan"].includes(inventoryError?.code)
        ? wording(inventoryError, readsAgain ? "rail-unread" : "rail")
        : taskWording(task, inventoryError, view?.replaced === true, false);
      const result = record.sessionKind(task) === "sync-execution" ? selectTaskExecution(task).execution.result
        : record.currentSnapshot(task)?.terminal_result;
      // An ended run's statement words its line when its recording or audit
      // degraded: the headline unless a plain completion, then the warnings; the
      // tooltip below carries the full text (endedRunStatement). So does an
      // earlier run's finding that still stands (railDigest).
      const runWarning = digest.line ?? "";
      // A live run's audit warning leads its line ahead of its progress; the
      // tooltip below states it in full (liveWarnings).
      const liveWarning = digest.liveWarnings.short.join(" · ");
      const liveDetail = liveWarning === "" ? digest.detail : `${liveWarning}. ${digest.detail}`;
      const unclosed = wording(view?.unclosedNotice);
      const detail = recovery.message ?? unclosed ?? (errorText || inventoryErrorText ? errorText ?? inventoryErrorText
          : record.executionExists(task) && record.sessionKind(task) === "sync-execution" && result?.disposition === "unrun"
            && runWarning === ""
            ? offers.retry ? "Retry is available." : offers.planAgain ? "Plan again to retry." : digest.detail
            : runWarning !== "" ? `${runWarning}${result?.error ? " Select task to review issues." : ""}`
            : result?.error ? "Select task to review issues."
              : digest.kind === "baseline_created" ? "Review baseline details." : liveDetail);
      const closeStatus = record.closePending(task)
        ? recovery.message
        : closeReason ?? detail;
      updateText(entry.status, closeStatus);
      entry.status.title = record.closePending(task)
        ? wording(record.closeRecovery(task)?.message ?? record.closeMessage(task)) ?? closeStatus
        : closeReason ?? wording(record.releaseRecovery(task)?.message) ?? unclosed ?? errorText ?? inventoryErrorText
          ?? (liveWarning === "" ? digest.detail : [...digest.liveWarnings.full, digest.detail].join(" "));
      updateText(entry.sourceLabel, digest.singleFolder ? "Folder:" : digest.browse ? "A:" : "Source:");
      entry.target.parentNode.hidden = digest.singleFolder;
      updateText(entry.targetLabel, digest.browse ? "B:" : "Target:");
      updateText(entry.source, digest.sourcePath, true);
      updateText(entry.target, digest.targetPath, true);
      entry.source.title = digest.sourcePath;
      entry.target.title = digest.targetPath;
      entry.select.dataset ??= {};
      entry.select.dataset.taskLabel = record.taskLabel(task);
      entry.select.ariaLabel = `${record.taskLabel(task)}: ${digest.title}`;
      entry.select.dataset.status = closeUnavailable ? "unavailable" : digest.state;
      entry.select.dataset.headlineStatus = cardTone(task, digest);
      paintProgress(entry.progress, digest.progress, record.sessionId(task));
      if (digest.progress.indeterminate) entry.progress.removeAttribute("aria-valuenow");
      else entry.progress.ariaValueNow = String(digest.progress.value);
      entry.retry.hidden = !recovery.retryVisible;
      entry.retry.disabled = recovery.retryDisabled;
      updateText(entry.retry, checkRelease ? record.releaseRecovery(task).checking ? "Checking outcome…" : "Check outcome"
        : record.recoveryRunning(task) ? "Retrying updates…" : "Retry updates");
      entry.retry.ariaLabel = `${checkRelease ? "Check release outcome for"
        : record.recoveryRunning(task) ? "Retrying updates for" : "Retry updates for"} ${record.taskLabel(task)}`;
      entry.close.disabled = closeReason !== null && (!checkClose || record.closeRecovery(task).checking);
      entry.close.ariaLabel = checkClose ? `Check Close outcome for ${record.taskLabel(task)}` : closeReason ?? `${closeUnavailable ? "Retry close outcome for"
        : record.closeFailed(task) ? "Retry close for" : "Close"} ${record.taskLabel(task)}`;
      entry.close.title = entry.close.ariaLabel;
      const next = list.children[index] ?? null;
      if (next !== entry.row) list.insertBefore(entry.row, next);
    }
    currentId = selectedTaskId;
    applyFilter();
    renderBulkControl(tasks, bulkControl, batch, closable);
  }

  renderBulkControl([], null, null, false);
  // hides: whether the filter hides a task's card.
  return Object.freeze({ element: rail, render, hides: (taskId) => entries.get(taskId)?.row.hidden === true });
}
