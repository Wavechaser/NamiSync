import {
  controlNotice, createReviewStatus, recoveryNotice, stopNotice, lifecycleAdvice, lifecycleGuidance, lifecycleTitle,
  loadingFacts, NO_MATCH_MESSAGE, sessionSubject,
} from "./review_status.js";
import { createReviewToolbar } from "./review_toolbar.js";
import { cellText, createReviewDetails, detailText } from "./review_details.js";
import { createRowMenu } from "./row_menu.js";
import { element, renderText } from "./render.js";

// The wording helpers pages use beside the surface's parts.
export {
  cellText, controlNotice, detailText, recoveryNotice, stopNotice, lifecycleAdvice, lifecycleGuidance, lifecycleTitle,
  loadingFacts, NO_MATCH_MESSAGE, sessionSubject,
};

const classes = (...names) => names.filter(Boolean).join(" ");

// The review surface shared by the Plan and Inventory reviews. It composes the
// page header card with the page's header content, the status card with the
// Previous run link and the Details toggle, the table card (the toolbar, the page's table region, then
// Go to current), Details, and the menus, in that order, and disposes every part. Pages supply content,
// strings and callbacks; each difference between the pages is an option:
// - pageClass, label: the page root's class and accessible name;
// - headerClass, header: an extra header card class and the header content;
// - status: review_status.js options except meta, which holds Previous run and
//   the Details toggle;
// - onPreviousRun(runToken): opens that run in History; focusPreviousRun() gives
//   the link the focus on return;
// - detailsAction: the Details toggle's data-action;
// - toolbar: review_toolbar.js options;
// - contentClass, tableClass: the content wrapper's class and an extra table card class;
// - table: the page's table region, between the toolbar and Go to current;
// - details: review_details.js options, plus task and item, page content
//   appended to the Task details and Item details regions.
// detailsState is the app session's Details disclosure, shared by both pages.
export function createReviewSurface({
  pageClass, label = null, headerClass = "", header = [], status, onPreviousRun, detailsAction,
  toolbar: toolbarOptions, contentClass, tableClass = "", table = [], details: detailsOptions = {},
}, detailsState) {
  const root = element("section", pageClass);
  if (label !== null) root.ariaLabel = label;
  const headerCard = element("div", classes("nami-card nami-plan-review__plan", headerClass));
  headerCard.append(...header);

  // The run of the task this one replaced (M2-B9b), while the last list names one.
  const previousRun = element("button", "nami-button nami-hyperlink-button nami-plan-review__previous-run");
  previousRun.type = "button";
  renderText(previousRun, "Previous run");
  previousRun.ariaLabel = previousRun.title = "Previous run in History";
  previousRun.dataset.action = "previous-run";
  previousRun.hidden = true;
  let previousToken = null;
  function syncPreviousRun(runToken) {
    previousToken = runToken;
    previousRun.hidden = runToken === null;
  }
  // Enter still held from Back to task, which focuses the link, does not press it.
  previousRun.addEventListener("keydown", (event) => { if (event.key === "Enter" && event.repeat) event.preventDefault(); });
  previousRun.addEventListener("click", () => onPreviousRun(previousToken));
  const focusPreviousRun = () => previousRun.focus();

  const detailsToggle = element("button", "nami-button nami-button--clear nami-plan-review__details-toggle");
  detailsToggle.type = "button";
  renderText(detailsToggle, "Details");
  detailsToggle.ariaExpanded = "false";
  detailsToggle.dataset.action = detailsAction;
  const reviewStatus = createReviewStatus({ ...status, meta: [previousRun, detailsToggle] });

  const reviewToolbar = createReviewToolbar(toolbarOptions);
  const tableCard = element("div", classes("nami-card nami-plan-review__table-card", tableClass));
  tableCard.append(reviewToolbar.element, ...table, reviewToolbar.goToCurrent);
  const content = element("div", contentClass);
  content.append(tableCard);

  const { task = [], item = [], ...paneOptions } = detailsOptions;
  const reviewDetails = createReviewDetails(paneOptions);
  reviewDetails.task.append(...task);
  reviewDetails.item.append(...item);
  root.append(headerCard, reviewStatus.element, content, reviewDetails.element);

  // Details shows only while the page has a review and the shared disclosure is open.
  let available = false;
  function syncDetails(value = available) {
    available = value === true;
    detailsToggle.hidden = !available;
    detailsToggle.ariaExpanded = String(detailsState.expanded);
    reviewDetails.element.hidden = !available || !detailsState.expanded;
  }
  function showDetails() {
    detailsState.expanded = true;
    syncDetails();
  }
  // Collapsing keeps focus that was inside Details on the toggle.
  detailsToggle.addEventListener("click", () => {
    detailsState.expanded = !detailsState.expanded;
    detailsToggle.ariaExpanded = String(detailsState.expanded);
    if (!detailsState.expanded && reviewDetails.element.contains(document.activeElement)) detailsToggle.focus?.();
    syncDetails();
  });
  function detailsHasFocus() {
    return reviewDetails.element.contains(document.activeElement);
  }
  // When a render hides Details that held focus, focus moves to the status
  // title without a review, else to the Details toggle.
  function restoreDetailsFocus(hadFocus, value) {
    if (!hadFocus) return;
    if (!value) reviewStatus.title.focus?.();
    else if (!detailsState.expanded) detailsToggle.focus?.();
  }

  // Menus open one at a time and close the filter menu first. trigger and
  // label are row_menu.js options; onTrigger(event) opens a trigger's menu on
  // click, ArrowDown or ArrowUp.
  const menus = [];
  function createMenu({ trigger = null, label: menuLabel, onTrigger } = {}) {
    const menu = createRowMenu(root, trigger === null ? {} : { trigger, label: menuLabel });
    menus.push(menu);
    if (trigger !== null) {
      trigger.addEventListener("click", onTrigger);
      trigger.addEventListener("keydown", (event) => {
        if (["ArrowDown", "ArrowUp"].includes(event.key)) onTrigger(event);
      });
    }
    return Object.freeze({
      open(...args) {
        reviewToolbar.closeFilters();
        for (const other of menus) if (other !== menu) other.close();
        menu.open(...args);
      },
      close: menu.close,
      reconcile: menu.reconcile,
    });
  }
  const rowMenu = createMenu();

  function suspend() {
    for (const menu of menus) menu.close();
    reviewToolbar.suspend();
    reviewStatus.dispose();
  }

  // Disposes every part's timers, popups and document listeners. The shared
  // disclosure stays as it is; only this page's Details pane hides.
  function dispose() {
    for (const menu of menus) menu.dispose();
    reviewToolbar.dispose();
    reviewStatus.dispose();
    reviewDetails.element.hidden = true;
    detailsToggle.ariaExpanded = String(detailsState.expanded);
  }

  return Object.freeze({
    element: root, status: reviewStatus, toolbar: reviewToolbar, details: reviewDetails,
    detailsToggle, rowMenu, createMenu, syncPreviousRun, focusPreviousRun, syncDetails, showDetails, detailsHasFocus, restoreDetailsFocus, suspend, dispose,
  });
}
