import * as record from "./task_record.js";
import { renderText } from "./render.js";
import { createSetupPanel } from "./setup.js";
import { createBrowsePanel } from "./comparison.js";
import { createPlanReviewPanel } from "./plan_review.js";
import { createInventoryReviewPanel } from "./inventory_review.js";

export function createWorkPanel(setupCallbacks, planReviewCallbacks, settings, inventoryCallbacks) {
  if (!(settings instanceof HTMLElement)) throw new TypeError("settings view must be an element");
  const panel = document.createElement("section");
  panel.classList.add("nami-work-panel");
  panel.setAttribute("role", "region");
  panel.ariaLabel = "Work area";

  const body = document.createElement("div");
  body.classList.add("nami-work-panel__body");
  panel.append(body);
  const setup = createSetupPanel(setupCallbacks);
  const detailsState = { expanded: false };
  const review = createPlanReviewPanel({ ...planReviewCallbacks, onCheckStart: setupCallbacks.onStartPlan }, detailsState);
  const inventory = createInventoryReviewPanel({ ...inventoryCallbacks, onCheckStart: setupCallbacks.onStartInventory }, detailsState);
  settings.remove();
  settings.hidden = false;
  let comparison = null;
  let storage = null;
  let content = null;
  let renderedTaskId = null;

  function show(value) {
    if (content === value) return;
    if (content === setup.element) setup.suspend();
    if (content === comparison?.element) comparison.suspend();
    if (content === storage?.element) storage.suspend();
    value.hidden = false;
    content = value;
    body.replaceChildren(value);
  }

  // Swapping between the two review pages suspends and hides the page left.
  function showTaskPane(page, peerPage, task, view) {
    const value = page.element;
    const peer = peerPage.element;
    if (content !== value) {
      value.hidden = false;
      if (content === peer && peer.parentNode === body) {
        peerPage.suspend();
        peer.hidden = true;
        if (value.parentNode !== body) body.append(value);
        content = value;
      } else show(value);
    }
    page.render(task, view);
  }

  // view: the task's render view from app.js.
  function render(task, view) {
    panel.ariaLabel = task === null ? "Work area" : `Work area — ${record.taskLabel(task)}`;
    if (task === null) {
      review.dispose();
      inventory.dispose();
      renderedTaskId = null;
      const empty = document.createElement("p");
      empty.classList.add("nami-shell__empty");
      renderText(empty, "No task selected.");
      show(empty);
      return;
    }
    if (renderedTaskId !== null && renderedTaskId !== record.taskId(task)) {
      review.dispose();
      inventory.dispose();
    }
    renderedTaskId = record.taskId(task);
    if (record.restoreState(task) === "opening" && record.form(task) !== null) {
      show(setup.element);
      setup.render(record.form(task), view.setup);
      return;
    }
    const kind = record.form(task)?.setup?.task_kind;
    if (record.isBrowseScan(kind) && record.sessionId(task) !== null && !record.form(task).browse.home) {
      review.dispose();
      inventory.dispose();
      const page = kind === "storage" ? storage ??= createBrowsePanel(setupCallbacks, detailsState, kind)
        : comparison ??= createBrowsePanel(setupCallbacks, detailsState, kind);
      show(page.element);
      page.render(task, view);
      return;
    }
    const starting = record.form(task)?.attempt?.kind;
    if (record.taskKind(task) === "sync-plan" && record.shownFunction(task) === "verify" && !record.linkedRun(task)) {
      showTaskPane(inventory, review, task, view);
      return;
    }
    if (record.taskKind(task) === "sync-plan" && (starting === "sync-plan" || record.planReview(task) !== null
        || record.reviewLoading(task) || record.executionExists(task) || record.sessionId(task) != null)) {
      showTaskPane(review, inventory, task, view);
      return;
    }
    if (starting === "inventory" || (record.taskKind(task) === "inventory" && (record.inventoryReview(task) != null
        || record.inventoryLoading(task) || record.sessionReleased(task) || record.sessionId(task) != null || record.sessionState(task) === "active"))) {
      review.dispose();
      show(inventory.element);
      inventory.render(task, view);
      return;
    }
    inventory.dispose();
    if (starting === "sync-plan" || record.planReview(task) !== null || record.reviewLoading(task) || record.executionExists(task)) {
      show(review.element);
      review.render(task, view);
      return;
    }
    if (record.form(task) === null) {
      review.dispose();
      const loading = document.createElement("p");
      loading.classList.add("nami-shell__guidance");
      renderText(loading, "Loading task setup…");
      show(loading);
      return;
    }
    review.dispose();
    show(setup.element);
    setup.render(record.form(task), view.setup);
  }

  // A page other than a task's: Settings, or History's or Data's element.
  function renderPage(label, page) {
    review.dispose();
    inventory.dispose();
    renderedTaskId = null;
    panel.ariaLabel = label;
    show(page);
  }

  // A started task's Edit setup draft, in place of its review; both reviews are
  // left as for any other page.
  function renderDraft(task, form, view) {
    renderPage(`Edit setup — ${record.taskLabel(task)}`, setup.element);
    setup.render(form, view);
  }

  render(null);
  return Object.freeze({
    element: panel, setupSelector: setup.modeSelector, render, renderDraft,
    renderSettings: () => renderPage("Settings", settings),
    renderHistory: (page) => renderPage("History", page),
    renderData: (page, label) => renderPage(label, page),
    userGesture: () => (content === review.element ? review : inventory).userGesture?.(),
    // The review page now shown takes the focus on its Previous run link.
    focusPreviousRun: () => (content === review.element ? review : inventory).focusPreviousRun(),
    // Whether a task review page, Plan or Integrity, is shown.
    get reviewShown() { return content === review.element || content === inventory.element; },
    get detailsExpanded() { return detailsState.expanded; },
  });
}
