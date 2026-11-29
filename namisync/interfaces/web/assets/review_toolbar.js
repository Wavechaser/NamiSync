import { createFilterMenu } from "./filter_menu.js";
import { createIcon } from "./icons.js";

// The review toolbar shared by the Plan and Inventory reviews: the labelled
// filter group, search with its Clear and submit, and the floating Go to
// current and Turn on autoscroll controls. Pages supply filter definitions,
// names and callbacks; each render supplies the server's accepted view and
// the page's busy facts. Sorting lives in the table header, not here.
//
// One disable rule for every control: it is unavailable exactly while the app
// would refuse its request. Each page supplies that admission from app.js:
// - search, Clear and submit: admits.search (a view read queues the newest query);
// - filters: admits.filters;
// - Go to current and Turn on autoscroll: admits.navigation.
const SEARCH_DELAY_MS = 150; // typing debounce and explicit-submit throttle

function element(tag, className) {
  const value = document.createElement(tag);
  value.className = className;
  return value;
}

function iconButton(className, label, action, icon) {
  const value = element("button", className);
  value.type = "button";
  value.ariaLabel = label;
  value.dataset.action = action;
  value.append(createIcon(document, icon, "sm"));
  return value;
}

// filters: [[key, label]] categories after All. action names the search data
// actions (`${action}-search`); subject names the current-target controls
// ("operation" or "item"). onSearch(query), onFilters(selected) and
// onNavigateCurrent(enableFollow) act on the review last rendered.
export function createReviewToolbar({ filters, action, subject, searchLabel, onSearch, onFilters, onNavigateCurrent }) {
  const toolbar = element("div", "nami-plan-review__toolbar");
  const filterGroup = element("div", "nami-plan-review__filters");
  filterGroup.setAttribute("role", "group");
  filterGroup.ariaLabel = "Filters";
  const filterMenu = createFilterMenu(filters, (selected) => {
    if (owner !== null && !filtersDisabled) onFilters(selected);
  });
  filterGroup.append(filterMenu.element);
  const searchBox = element("div", "nami-plan-review__search");
  const field = element("input", "nami-input");
  field.type = "search";
  field.autocomplete = "off";
  field.dataset.action = `${action}-search`;
  const clear = iconButton("nami-button nami-button--clear nami-button--icon nami-plan-review__search-clear",
    "Clear search", `${action}-search-clear`, "dismiss");
  clear.hidden = true;
  const submit = iconButton("nami-button nami-button--clear nami-button--icon nami-plan-review__search-submit",
    "Search now", `${action}-search-submit`, "search");
  searchBox.append(field, clear, submit);
  toolbar.append(filterGroup, searchBox);

  const goToCurrent = element("div", "nami-plan-review__floating-controls");
  const go = iconButton("nami-button nami-button--secondary nami-button--icon",
    `Go to current ${subject}`, `go-current-${subject}`, "navigation-location-target");
  const enableFollow = iconButton("nami-button nami-button--primary nami-button--icon",
    "Turn on autoscroll", `enable-${subject}-follow`, "location-arrow");
  const surfaces = [go, enableFollow].map((control) => {
    control.title = control.ariaLabel;
    const surface = element("div", "nami-plan-review__floating-control");
    surface.append(control);
    return surface;
  });
  goToCurrent.append(...surfaces);
  goToCurrent.hidden = true;

  let owner = null;
  let scope; // the page's task; undefined until the first review
  let filtersDisabled = true;
  let searchAdmitted = false;
  let draft = false; // typed text the server has not yet confirmed
  let deferred = false; // a typed search waiting until search is admitted
  let timer = null;
  let lastSubmit = -Infinity;
  function setSearchLabel(text) { field.placeholder = field.ariaLabel = text; }
  setSearchLabel(searchLabel);
  function cancelTimer() {
    if (timer !== null) clearTimeout(timer);
    timer = null;
  }
  // The typed search goes to the review rendered when the timer fires; while
  // search is refused it waits for a later render that admits it.
  function arm(delay) {
    cancelTimer();
    deferred = false;
    timer = setTimeout(() => {
      timer = null;
      if (owner !== null && searchAdmitted) onSearch(field.value);
      else deferred = true;
    }, delay);
  }

  field.addEventListener("input", () => {
    draft = true;
    clear.hidden = field.value === "";
    arm(SEARCH_DELAY_MS);
  });
  // Enter and the submit button share one repeat guard; a guarded repeat
  // leaves the pending typing timer in place.
  function submitSearch() {
    if (owner === null || field.disabled) return;
    const now = performance.now();
    if (now - lastSubmit < SEARCH_DELAY_MS) return;
    lastSubmit = now;
    cancelTimer();
    deferred = false;
    onSearch(field.value);
  }
  field.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      submitSearch();
    }
  });
  submit.addEventListener("click", submitSearch);
  // Clear keeps focus in the field and searches at once, without the guard.
  clear.addEventListener("pointerdown", (event) => event.preventDefault());
  clear.addEventListener("click", () => {
    if (owner === null || field.disabled) return;
    cancelTimer();
    deferred = false;
    field.value = "";
    draft = true;
    clear.hidden = true;
    field.focus();
    onSearch("");
  });
  for (const [control, follow] of [[go, false], [enableFollow, true]]) {
    control.addEventListener("click", () => {
      if (owner !== null && !control.disabled) onNavigateCurrent(follow);
    });
  }

  // view is { scope } without a review, else { scope, owner, query, queued,
  // viewPending, admits: { search, filters, navigation }, selected, counts,
  // matched, total, follow, searchLabel }. scope is the page's task and owner
  // its review. Another scope drops the typing timer and any draft. A new
  // owner in the same scope keeps the draft and sends unconfirmed text to it.
  // While search is admitted, the draft clears once nothing is typed, waiting,
  // read or queued; the field then shows the server's query, including one a
  // conflict restored.
  function render(view) {
    const nextScope = view.scope;
    const next = view.owner ?? null;
    const replaced = next !== owner;
    if (nextScope !== scope) {
      cancelTimer();
      draft = deferred = false;
    } else if (replaced && timer !== null) {
      cancelTimer();
      deferred = true;
    }
    if (replaced || nextScope !== scope) filterMenu.close();
    scope = nextScope;
    owner = next;
    toolbar.hidden = next === null;
    if (next === null) {
      field.disabled = submit.disabled = clear.disabled = true;
      searchAdmitted = false;
      filtersDisabled = true;
      filterMenu.render([], {}, true);
      goToCurrent.hidden = true;
      return;
    }
    if (view.searchLabel !== undefined) setSearchLabel(view.searchLabel);
    searchAdmitted = view.admits.search === true;
    field.disabled = submit.disabled = clear.disabled = !searchAdmitted;
    if (draft && replaced) {
      if (field.value !== view.query && field.value !== view.queued) arm(SEARCH_DELAY_MS);
      else deferred = false;
    } else if (deferred && searchAdmitted) arm(0);
    if (draft && searchAdmitted && timer === null && !deferred && !view.viewPending && (view.queued ?? null) === null) draft = false;
    if (!draft) field.value = view.query;
    clear.hidden = field.value === "";
    filtersDisabled = view.admits.filters !== true;
    filterMenu.render(view.selected, view.counts, filtersDisabled, view.matched, view.total);
    const follow = view.follow ?? null;
    go.hidden = follow?.hasTarget !== true;
    enableFollow.hidden = go.hidden || follow.eligible !== true || follow.enabled === true;
    go.disabled = enableFollow.disabled = view.admits.navigation !== true;
    surfaces[0].hidden = go.hidden;
    surfaces[1].hidden = enableFollow.hidden;
    goToCurrent.hidden = go.hidden && enableFollow.hidden;
  }

  function dispose() {
    filterMenu.dispose();
    cancelTimer();
    draft = deferred = false;
    owner = null;
    scope = undefined;
  }

  // A retained hidden page keeps its draft for its next render, without
  // letting the debounce target a review the app no longer admits.
  function suspend() {
    filterMenu.close();
    if (timer !== null) deferred = true;
    cancelTimer();
    searchAdmitted = false;
  }

  return Object.freeze({ element: toolbar, goToCurrent, render, closeFilters: filterMenu.close, suspend, dispose });
}
