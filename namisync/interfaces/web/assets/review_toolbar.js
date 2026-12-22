import { createFilterMenu } from "./filter_menu.js";
import { createIcon } from "./icons.js";
import { element } from "./render.js";

// The review toolbar shared by the Plan and Inventory reviews: the labelled
// filter group, search with its Clear and submit, and the floating Go to
// current and Autoscroll toggle. Pages supply filter definitions, names and
// callbacks; each render supplies the server's accepted view and the page's
// busy facts. Sorting lives in the table header, not here.
//
// One disable rule for every control: it is unavailable exactly while the app
// would refuse its request. Each page supplies that admission from app.js:
// - search, Clear and submit: admits.search (a view read queues the newest query);
// - filters: admits.filters;
// - Go to current, and Autoscroll while off: admits.navigation; Autoscroll
//   also needs an eligible view. Turning it off is never refused.
const SEARCH_DELAY_MS = 150; // typing debounce and explicit-submit throttle
const FOLLOW_INELIGIBLE = "Autoscroll needs path order with no search or filters";

function iconButton(className, label, action, ...icons) {
  const value = element("button", className);
  value.type = "button";
  value.ariaLabel = label;
  value.dataset.action = action;
  value.append(...icons.map((icon) => createIcon(document, icon, "sm")));
  return value;
}

export function createSearchBox(action, searchLabel, onSearch, onDraft = () => {}) {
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
  let timer = null;
  let lastSubmit = -Infinity;
  function setSearchLabel(text) { field.placeholder = field.ariaLabel = text; }
  setSearchLabel(searchLabel);
  function cancelTimer() {
    if (timer !== null) clearTimeout(timer);
    timer = null;
  }
  function schedule(delay) {
    cancelTimer();
    timer = setTimeout(() => {
      timer = null;
      onSearch(field.value);
    }, delay);
  }

  field.addEventListener("input", () => {
    onDraft();
    clear.hidden = field.value === "";
    schedule(SEARCH_DELAY_MS);
  });
  // Enter and the submit button share one repeat guard; a guarded repeat
  // leaves the pending typing timer in place.
  function submitSearch() {
    if (field.disabled) return;
    const now = performance.now();
    if (now - lastSubmit < SEARCH_DELAY_MS) return;
    lastSubmit = now;
    cancelTimer();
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
    if (field.disabled) return;
    cancelTimer();
    field.value = "";
    onDraft();
    clear.hidden = true;
    field.focus();
    onSearch("");
  });

  return Object.freeze({
    element: searchBox, field, clear, submit, setSearchLabel, cancelTimer, schedule,
    get pending() { return timer !== null; },
  });
}

// filters: [[key, label]] categories after All. action names the search data
// actions (`${action}-search`); subject names the current-target controls
// ("operation" or "item"). onSearch(query), onFilters(selected),
// onNavigateCurrent(enableFollow) and onDisableFollow() act on the review last
// rendered. fallbackFocus is the page's tree root: it holds focus while a
// pending request disables the focused Autoscroll toggle.
export function createReviewToolbar({ filters, action, subject, searchLabel, onSearch, onFilters, onNavigateCurrent, onDisableFollow, fallbackFocus }) {
  const toolbar = element("div", "nami-plan-review__toolbar");
  const filterGroup = element("div", "nami-plan-review__filters");
  filterGroup.setAttribute("role", "group");
  filterGroup.ariaLabel = "Filters";
  const filterMenu = createFilterMenu(filters, (selected) => {
    if (owner !== null && !filtersDisabled) onFilters(selected);
  });
  filterGroup.append(filterMenu.element);
  const search = createSearchBox(action, searchLabel, (query) => {
    deferred = owner === null || !searchAdmitted;
    if (!deferred) onSearch(query);
  }, () => { draft = true; deferred = false; });
  const { element: searchBox, field, clear, submit, setSearchLabel, cancelTimer } = search;
  function arm(delay) {
    deferred = false;
    search.schedule(delay);
  }
  toolbar.append(filterGroup, searchBox);

  const goToCurrent = element("div", "nami-plan-review__floating-controls");
  const go = iconButton("nami-button nami-button--secondary nami-button--icon",
    `Go to current ${subject}`, `go-current-${subject}`, "navigation-location-target");
  // A toggle: accent with Filled artwork while off, offering to turn on;
  // neutral with Regular artwork while on.
  const followToggle = iconButton("nami-button nami-button--primary nami-button--icon",
    "Autoscroll", `toggle-${subject}-follow`, "location-arrow", "location-arrow-filled");
  const [followIcon, filledFollowIcon] = followToggle.children;
  followIcon.hidden = true;
  followToggle.ariaPressed = "false";
  go.title = go.ariaLabel;
  followToggle.title = "Turn on autoscroll";
  const surfaces = [go, followToggle].map((control) => {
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
  let toggleFocusReturn = false; // the toggle lent focus to fallbackFocus
  for (const type of ["keydown", "pointerdown"]) {
    fallbackFocus.addEventListener(type, () => { toggleFocusReturn = false; });
  }
  go.addEventListener("click", () => {
    if (owner !== null && !go.disabled) onNavigateCurrent(false);
  });
  followToggle.addEventListener("click", () => {
    if (owner === null || followToggle.disabled) return;
    if (followToggle.ariaPressed === "true") onDisableFollow();
    else onNavigateCurrent(true);
  });

  // view is { scope } without a review, else { scope, owner, query, queued,
  // viewPending, admits: { search, filters, navigation }, selected, counts,
  // matched, total, follow, searchLabel }. scope is the page's task and owner
  // its review. Leaving stores only unsent edits on that review. A replacement
  // in the same scope may inherit the timer, never a submitted search.
  // While search is admitted, the draft clears once nothing is typed, waiting,
  // read or queued; the field then shows the server's query, including one a
  // conflict restored.
  function preserveSearch() {
    if (owner !== null && (search.pending || deferred)) owner.queuedSearchQuery = field.value;
    cancelTimer();
    draft = deferred = false;
  }

  function render(view) {
    const nextScope = view.scope;
    const next = view.owner ?? null;
    const replaced = next !== owner;
    if (nextScope !== scope) {
      preserveSearch();
    } else if (replaced && search.pending) {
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
      toggleFocusReturn = false;
      return;
    }
    if (view.searchLabel !== undefined) setSearchLabel(view.searchLabel);
    searchAdmitted = view.admits.search === true;
    field.disabled = submit.disabled = clear.disabled = !searchAdmitted;
    if (draft && replaced && deferred) {
      if (field.value !== view.query && field.value !== view.queued) arm(SEARCH_DELAY_MS);
      else deferred = false;
    } else if (deferred && searchAdmitted) arm(0);
    if (draft && searchAdmitted && !search.pending && !deferred && !view.viewPending && (view.queued ?? null) === null) draft = false;
    if (!draft) field.value = view.queued ?? view.query;
    clear.hidden = field.value === "";
    filtersDisabled = view.admits.filters !== true;
    filterMenu.render(view.selected, view.counts, filtersDisabled, view.matched, view.total);
    // Both show while there is a current target to go to or follow.
    const follow = view.follow ?? null;
    const eligible = follow?.eligible === true;
    const on = eligible && follow.enabled === true;
    const toggleFocused = document.activeElement === followToggle;
    goToCurrent.hidden = go.hidden = followToggle.hidden = follow?.hasTarget !== true;
    go.disabled = view.admits.navigation !== true;
    followToggle.disabled = !on && (go.disabled || !eligible);
    // Turning Autoscroll off during a pending request disables the toggle under
    // focus: the tree root holds focus until the toggle is usable again, unless
    // focus moved on meanwhile.
    if (toggleFocused && followToggle.disabled && !followToggle.hidden) {
      toggleFocusReturn = true;
      fallbackFocus.focus({ preventScroll: true });
    } else if (toggleFocusReturn && (followToggle.hidden || document.activeElement !== fallbackFocus)) {
      toggleFocusReturn = false;
    } else if (toggleFocusReturn && !followToggle.disabled) {
      toggleFocusReturn = false;
      followToggle.focus({ preventScroll: true });
    }
    followToggle.ariaPressed = String(on);
    followToggle.classList.toggle("nami-button--primary", !on);
    followToggle.classList.toggle("nami-button--secondary", on);
    followIcon.hidden = !on;
    filledFollowIcon.hidden = on;
    followToggle.title = on ? "Turn off autoscroll" : eligible ? "Turn on autoscroll" : FOLLOW_INELIGIBLE;
  }

  function dispose() {
    filterMenu.dispose();
    preserveSearch();
    owner = null;
    scope = undefined;
  }

  // A retained hidden page keeps its draft for its next render, without
  // letting the debounce target a review the app no longer admits.
  function suspend() {
    filterMenu.close();
    preserveSearch();
    searchAdmitted = false;
  }

  return Object.freeze({ element: toolbar, goToCurrent, render, closeFilters: filterMenu.close, suspend, dispose });
}
