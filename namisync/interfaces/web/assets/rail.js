import * as record from "./task_record.js";
import { createIcon } from "./icons.js";
import { createFilterMenu } from "./filter_menu.js";
import { paintProgress, renderFilesystemText, renderText } from "./render.js";
import { cause, wording } from "./causes.js";
import { TASK_GROUPS, bulkControlAvailability, cardTone, railDigest, restartOffers, selectTaskExecution, stoppableCount, taskErrorText, taskGroup, taskRecoveryActions, taskWording } from "./task_status.js";

const BULK_ACTIONS = Object.freeze({
  pause: Object.freeze({ label: "Pause all", glyph: "pause", running: wording(cause("pausing_all")) }),
  resume: Object.freeze({ label: "Resume all", glyph: "play-filled", running: "Resuming all tasks…" }),
  // Always confirmed first (task_commands.js stopAllTasks); this words the cancel it then sends.
  cancel: Object.freeze({ label: "Stop all", glyph: "stop", running: "Requesting cancel…" }),
});

// The pages a render can name; any other value is a caller's mistake.
const PAGES = Object.freeze(["task", "draft", "settings", "history", "locations", "database"]);

export function createTaskRail({ onCreate, onSelect, onClose, onRetryUpdates, onHistory, onSettings, onPauseAll, onResumeAll, onStopAll }) {
  if (![onCreate, onSelect, onClose, onRetryUpdates, onHistory, onSettings, onPauseAll, onResumeAll, onStopAll]
    .every((callback) => typeof callback === "function")) {
    throw new TypeError("task rail callbacks must be callable");
  }
  const rail = document.createElement("nav");
  rail.classList.add("nami-task-rail");
  rail.ariaLabel = "Task navigation";

  const header = document.createElement("div");
  header.classList.add("nami-task-rail__header");
  const heading = document.createElement("h2");
  renderText(heading, "Tasks");
  const create = document.createElement("button");
  create.classList.add("nami-button", "nami-button--clear", "nami-task-rail__create");
  create.type = "button";
  create.append(createIcon(document, "add-square-multiple", "lg"));
  create.ariaLabel = "New task";
  create.title = "New task";
  create.addEventListener("click", onCreate);
  const bulkButtons = new Map();
  // Where the focus goes from a bulk button that cannot hold it.
  const nextHeaderButton = () => [...bulkButtons.values(), create].find((button) => !button.disabled) ?? null;
  // Asked as the Stop all dialog closes.
  const afterStopAll = () => bulkButtons.get("cancel").disabled ? nextHeaderButton() : bulkButtons.get("cancel");
  for (const [action, callback] of [["pause", onPauseAll], ["resume", onResumeAll], ["cancel", () => onStopAll(afterStopAll)]]) {
    const button = document.createElement("button");
    button.classList.add("nami-icon-button", "nami-button--clear", "nami-task-rail__bulk");
    button.type = "button";
    button.disabled = true;
    button.append(createIcon(document, BULK_ACTIONS[action].glyph, "lg"));
    button.ariaLabel = BULK_ACTIONS[action].label;
    button.title = BULK_ACTIONS[action].label;
    button.addEventListener("click", callback);
    bulkButtons.set(action, button);
  }
  const actions = document.createElement("div");
  actions.classList.add("nami-task-rail__actions");
  actions.append(...bulkButtons.values(), create);
  // One press is one action: the focus moves between these buttons while a key is held.
  actions.addEventListener("keydown", (event) => {
    if (event.repeat && ["Enter", " "].includes(event.key)) event.preventDefault();
  });
  // The bulk result stays readable until the next bulk request replaces it.
  const notice = document.createElement("p");
  notice.classList.add("nami-task-rail__notice");
  notice.setAttribute("role", "status");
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
  const filter = createFilterMenu(TASK_GROUPS, (next) => { groups = next; applyFilter(); }, "Filter", "tasks");
  const hiddenCount = document.createElement("p");
  hiddenCount.classList.add("nami-task-rail__hidden");
  header.append(heading, actions, filter.element, hiddenCount, notice, membership, retryList);

  const list = document.createElement("div");
  list.classList.add("nami-task-rail__items");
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

  function renderBulkControl(tasks, bulkControl, batch) {
    const available = { ...bulkControlAvailability(tasks, batch), cancel: stoppableCount(tasks) > 0 };
    const running = bulkControl?.running === true;
    const focused = document.activeElement ?? null;
    for (const [action, button] of bulkButtons) {
      const own = running && bulkControl.action === action;
      const check = own && bulkControl.recovery?.canCheck === true;
      const blocked = running ? !check || bulkControl.recovery.checking === true : !available[action];
      // The invoked button keeps focus while its request is in flight; its
      // click is ignored until the request settles or offers a check.
      button.disabled = blocked && !own;
      button.ariaDisabled = blocked && own ? "true" : null;
      button.ariaLabel = check ? `Check ${BULK_ACTIONS[action].label} outcome` : BULK_ACTIONS[action].label;
      button.title = button.ariaLabel;
    }
    if (focused !== null && [...bulkButtons.values()].includes(focused) && focused.disabled) {
      nextHeaderButton()?.focus?.();
    }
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
    renderBulkControl(tasks, bulkControl, batch);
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
        for (const [value, label] of [[source, "Source:"], [target, "Target:"]]) {
          const pathRow = document.createElement("span");
          pathRow.classList.add("nami-labeled-path");
          const caption = document.createElement("span");
          renderText(caption, label);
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
        renderText(retry, "Retry updates");
        retry.addEventListener("click", () => onRetryUpdates(record.taskId(task)));
        row.append(select, retry, close);
        entry = { row, select, title, status, source, target, progress, retry, close };
        entries.set(record.taskId(task), entry);
        // A task new to the rail always shows, whatever created it.
        groups = new Set();
      }
      const current = (page === "task" || page === "draft") && record.taskId(task) === selectedTaskId;
      entry.select.ariaCurrent = current ? "page" : "false";
      const view = views.get(record.taskId(task));
      const digest = railDigest(task, !current, view);
      entry.group = taskGroup(task, view, digest);
      const offers = restartOffers(task, view?.replaced === true);
      const errorText = taskErrorText(task, !current);
      const recovery = taskRecoveryActions(task);
      const {checkRelease, checkClose, closeUnavailable} = recovery;
      renderText(entry.title, closeUnavailable ? "Outcome unavailable" : digest.title);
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
      renderText(entry.status, closeStatus);
      entry.status.title = record.closePending(task)
        ? wording(record.closeRecovery(task)?.message ?? record.closeMessage(task)) ?? closeStatus
        : closeReason ?? wording(record.releaseRecovery(task)?.message) ?? unclosed ?? errorText ?? inventoryErrorText
          ?? (liveWarning === "" ? digest.detail : [...digest.liveWarnings.full, digest.detail].join(" "));
      renderFilesystemText(entry.source, digest.sourcePath);
      renderFilesystemText(entry.target, digest.targetPath);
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
      renderText(entry.retry, checkRelease ? record.releaseRecovery(task).checking ? "Checking outcome…" : "Check outcome"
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
  }

  return Object.freeze({ element: rail, render });
}
