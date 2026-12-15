import { createIcon } from "./icons.js";
import { renderFilesystemText, updateText } from "./render.js";
import { keyboardHighlightGesture, pointerHighlightGesture } from "./row_highlight.js";
import { createTableColumns } from "./table_columns.js";
import { createTableController } from "./table_controller.js";

let nextTreeId = 1;

// The header row: one cell per column, given as {name, label, minimum} plus
// either sort (the server's sort key) or control (a page element, such as a
// select-all checkbox). One column is flexible; the last donates width. A sort
// button states its column and direction in its own name and pressed state;
// the server owns the sort, so onSort receives only the requested patch.
// render's labels ({name: label}) renames columns, such as one page's two views.
export function createTableHeader(header, grid, columns, onSort, disabledFocus = () => {}) {
  const document = header.ownerDocument;
  header.classList.add("nami-file-list__header", "nami-table__header");
  const sorts = [];
  const labelled = new Map();
  let sorted = {column: null, direction: null};
  const cells = columns.map((column, index) => {
    const cell = document.createElement("div");
    cell.classList.add("nami-file-list__header-cell");
    const named = {cell: null, text: null, resizer: null, sort: null};
    labelled.set(column.name, named);
    if (column.control !== undefined) cell.append(column.control);
    else if (column.sort === undefined) {
      updateText(cell, column.label);
      named.cell = cell;
    } else {
      const button = document.createElement("button");
      button.type = "button";
      button.classList.add("nami-plan-review__sort");
      button.dataset.sortColumn = column.sort;
      const text = document.createElement("span");
      updateText(text, column.label);
      const up = createIcon(document, "chevron-up", "sm");
      const down = createIcon(document, "chevron-down", "sm");
      up.hidden = true;
      down.hidden = true;
      button.append(text, up, down);
      cell.append(button);
      button.addEventListener("click", () => {
        const same = sorted.column === column.sort;
        onSort(same && sorted.direction === "descending"
          ? {sortColumn: "path", sortDirection: "ascending"}
          : {sortColumn: column.sort, sortDirection: same ? "descending" : "ascending"});
      });
      named.text = text;
      named.sort = {button, up, down, column: column.sort, label: column.label};
      sorts.push(named.sort);
    }
    if (index < columns.length - 1) {
      const resizer = document.createElement("div");
      resizer.classList.add("nami-file-list__column-resizer");
      resizer.dataset.columnIndex = String(index);
      resizer.dataset.column = column.name;
      resizer.setAttribute("role", "separator");
      resizer.ariaOrientation = "vertical";
      resizer.ariaLabel = `Resize ${column.label} column`;
      resizer.tabIndex = 0;
      cell.append(resizer);
      named.resizer = resizer;
    }
    return cell;
  });
  header.replaceChildren(...cells);
  const sizing = createTableColumns(grid, cells, columns.map((column) => column.name),
    columns.map((column) => column.minimum), columns.findIndex((column) => column.flexible === true),
    columns.length - 1);

  // Renames a column's label, sort button name and resizer name; an omitted
  // column keeps its current label.
  function relabel(labels) {
    for (const [name, label] of Object.entries(labels)) {
      const named = labelled.get(name);
      if (named === undefined || typeof label !== "string") continue;
      // Rewriting the cell's text drops its resizer, so it goes back after.
      if (named.cell !== null && updateText(named.cell, label) && named.resizer !== null) {
        named.cell.append(named.resizer);
      }
      if (named.text !== null) updateText(named.text, label);
      if (named.sort !== null) named.sort.label = label;
      if (named.resizer !== null) named.resizer.ariaLabel = `Resize ${label} column`;
    }
  }

  // An omitted sort keeps the rendered one, so disabling never clears it.
  function render({sortColumn = sorted.column, sortDirection = sorted.direction, disabled, labels = {}}) {
    const losesFocus = disabled && sorts.some(({button}) => button === document.activeElement);
    relabel(labels);
    sorted = {column: sortColumn, direction: sortDirection};
    for (const {button, up, down, column, label} of sorts) {
      const direction = sortColumn === column ? sortDirection : null;
      up.hidden = direction !== "ascending";
      down.hidden = direction !== "descending";
      button.ariaPressed = String(direction !== null);
      button.ariaLabel = direction === null ? null : `${label}, sorted ${direction}`;
      button.disabled = disabled;
    }
    if (losesFocus) disabledFocus();
  }
  function refresh() {
    sizing.freeze();
    sizing.refresh();
  }
  // Releases an active column drag and the header's cells with their listeners.
  function dispose() {
    sizing.dispose();
    header.replaceChildren();
  }
  return Object.freeze({render, refresh, dispose});
}

// Each instance names its row height; it sizes the rows (--row-h) and drives
// the spacer, viewport and keyboard arithmetic, and there is no default.
export function createTree(root, callbacks = {}, rowHeight, viewport = root, topInset = 0) {
  if (!(root instanceof Element)) {
    throw new TypeError("tree root must be an Element");
  }
  if (!Number.isSafeInteger(rowHeight) || rowHeight <= 0) {
    throw new TypeError("tree row height must be a positive integer");
  }
  if (!(viewport instanceof Element) || !Number.isSafeInteger(topInset) || topInset < 0) {
    throw new TypeError("tree viewport and top inset must be valid");
  }
  const document = root.ownerDocument;
  if (document === null || typeof document?.createElement !== "function") {
    throw new TypeError("tree root must belong to a document");
  }
  if (callbacks?.mode !== undefined) return createFlatTable(root, callbacks, rowHeight, viewport, topInset, document);
  const requestIndex = optionalCallback(callbacks, "requestIndex");
  const requestCancelled = optionalCallback(callbacks, "requestCancelled");
  const toggle = optionalCallback(callbacks, "toggle");
  const activate = optionalCallback(callbacks, "activate");
  const activeChanged = optionalCallback(callbacks, "activeChanged");
  const decorateRow = optionalCallback(callbacks, "decorateRow");
  const reuseRow = optionalCallback(callbacks, "reuseRow");
  const context = optionalCallback(callbacks, "context");
  const highlight = optionalCallback(callbacks, "highlight");
  const resized = optionalCallback(callbacks, "resized");
  const interrupt = callbacks.interrupt === undefined ? null : optionalCallback(callbacks, "interrupt");
  // The row the page's pending keyboard travel is heading for, or null; the
  // page owns it for as long as that travel runs.
  const pendingTravelTarget = optionalCallback(callbacks, "pendingTravelTarget");
  const emptyText = callbacks.emptyText ?? null;
  if (emptyText !== null && typeof emptyText !== "string") {
    throw new TypeError("tree empty text must be a string");
  }
  const treeId = nextTreeId;
  nextTreeId += 1;

  root.classList.add("nami-tree");
  root.style.setProperty("--row-h", `${rowHeight}px`);
  root.setAttribute("role", "tree");
  if (callbacks.highlight !== undefined) root.ariaMultiSelectable = "true";
  root.tabIndex = 0;

  const topSpacer = createSpacer(document);
  const bottomSpacer = createSpacer(document);
  root.replaceChildren(topSpacer, bottomSpacer);
  // An opted-in empty window shows the page's text inside the body.
  let empty = null;
  if (emptyText !== null) {
    empty = document.createElement("p");
    empty.classList.add("nami-shell__guidance");
    updateText(empty, emptyText);
  }

  let renderedByIndex = new Map();
  let painted = null;
  let activeElement = null;
  let activeNodeId = callbacks.initialActive?.nodeId ?? null;
  let activeVisibleIndex = callbacks.initialActive?.visibleIndex ?? null;
  let initializedActive = activeNodeId !== null;
  let passiveReveal = initializedActive;
  // The view revision of the last committed window, when windows carry one.
  let committedRevision = null;
  // A row key (Enter, ArrowRight/Left, the context-menu key) waiting for the
  // keyboard read that pages its detached active row back in.
  let pendingRowKey = null;
  // A row key on its revealed row, waiting for the page's commit to return or,
  // for the context-menu key, for the reveal's scroll.
  let pendingRowAction = null;
  let disposed = false;

  const table = createTableController(viewport, rowHeight, topInset, {
    requestIndex, requestCancelled, resized, viewportChanged: reconcileVisibleActive,
    // A manual scroll leaves the active row on its node, detached while it is
    // outside the rendered window; the next Up or Down travels on from it, and
    // the reply's keyboard reveal brings the target into view.
    manualScroll: (first, last) => {
      if (callbacks.interactionAllowed?.() !== false) passiveReveal = activeNodeId !== null;
      callbacks.manualScroll?.(first, last);
    },
    travelScroll: (first, last) => callbacks.manualScroll?.(first, last),
    // The user's gesture that skipped a Follow tick has ended.
    gestureEnded: () => callbacks.gestureEnded?.(),
  });
  // A review's left viewport: the record viewportRecord() returns (the review
  // the table shows) keeps scrollTop, the position the table last showed,
  // written on each scroll and at dispose while the viewport is rendered; a
  // hidden viewport reads 0, so its last shown position stands. A page whose
  // table is created again for that record shows it with restoreViewport.
  const viewportRecord = callbacks.viewportRecord === undefined ? null : optionalCallback(callbacks, "viewportRecord");
  function keepViewport() {
    const record = viewportRecord?.() ?? null;
    if (record !== null && viewport.checkVisibility()) record.scrollTop = viewport.scrollTop;
  }
  if (viewportRecord !== null) viewport.addEventListener("scroll", keepViewport, {passive: true});
  root.addEventListener("keydown", onKeyDown);
  root.addEventListener("focus", onFocus);
  root.addEventListener("focusin", onFocusIn);
  // With an interrupt callback, any input in the document except this table's
  // own Up/Down travel, pressed on the root or a control inside it, retires
  // pending keyboard travel and reaches the page. The listeners live until
  // dispose and act only while the table is shown, because a hidden peer page
  // stays mounted.
  const interruptListeners = interrupt === null ? [] : INTERRUPT_EVENTS.map((name) => [name, (event) => {
    if (!root.checkVisibility()) return;
    if (name === "keydown" && withinRoot(event.target) && (event.key === "ArrowUp" || event.key === "ArrowDown")
        && !event.altKey && !event.ctrlKey && !event.metaKey) return;
    table.cancelNavigation();
    interrupt(event);
  }]);
  for (const [name, listener] of interruptListeners) {
    document.addEventListener(name, listener, {capture: true, passive: true});
  }

  function withinRoot(node) {
    for (; node !== null && node !== undefined; node = node.parentElement) if (node === root) return true;
    return false;
  }

  function withinFocus() {
    return withinRoot(document.activeElement);
  }

  // A list with no active node gets one only from focus or input: focus marks
  // its first fully visible row, even after a passive publication.
  function onFocus() {
    if (callbacks.interactionAllowed?.() === false) return;
    if (activeElement !== null) {
      if (!passiveReveal) revealActiveRow();
      return;
    }
    if (!initializedActive) {
      const first = visibleEntry();
      if (first !== null) {
        acceptRenderedIntent(first);
      }
    }
  }

  // The row holding focus is the active row: focus on a control in another
  // row, such as after a click on it, makes that row active without a
  // highlight, an action or a scroll. It places the row passively, and the
  // next Up or Down moves on from it.
  function onFocusIn(event) {
    if (event.target === root || callbacks.interactionAllowed?.() === false) return;
    let row = event.target;
    while (row != null && row.parentElement !== root) row = row.parentElement;
    const entry = [...renderedByIndex.values()].find((value) => value.element === row);
    if (entry === undefined || entry.element === activeElement) return;
    passiveReveal = true;
    setActive(entry, false);
  }

  // Paints a window's rows and spacers. A retained row the page accepts in
  // reuseRow keeps its element; previous is the row last painted in it.
  function paintRows(window) {
    const offset = window.offset;
    const total = window.total;
    const entries = window.rows.map((sourceRow) => {
      const retained = renderedByIndex.get(sourceRow.visible_index);
      if (retained?.row.node_id === sourceRow.node_id
          && reuseRow(retained.element, sourceRow, retained.sourceRow) === true) {
        return Object.freeze({...retained, sourceRow});
      }
      const row = snapshotRow(sourceRow);
      let entry;
      const element = createRow(document, treeId, row, (event) => {
        event.stopPropagation();
        if (callbacks.interactionAllowed?.() === false) return;
        if (row.expanded === null) {
          return;
        }
        acceptRenderedIntent(entry);
        root.focus({preventScroll: true});
        toggle(row.node_id, !row.expanded);
      });
      decorateRow(element, sourceRow);
      setRowTabbable(element, false);
      entry = Object.freeze({element, row, sourceRow});
      element.addEventListener("click", (event) => {
        if (inRowControl(event.target)) return;
        if (callbacks.interactionAllowed?.() === false) return;
        acceptRenderedIntent(entry, callbacks.highlight === undefined);
        root.focus({preventScroll: true});
        if (callbacks.highlight !== undefined) highlight(pointerHighlightGesture(event), row.node_id);
        activate(row.node_id, event);
      });
      element.addEventListener("contextmenu", (event) => {
        if (callbacks.interactionAllowed?.() === false) { event.preventDefault(); event.stopPropagation(); return; }
        acceptRenderedIntent(entry, false);
        context(row.node_id, event, element);
      });
      return entry;
    });
    const nextByIndex = new Map(
      entries.map((entry) => [entry.row.visible_index, entry]),
    );

    const leadingRows = Math.min(offset, total);
    const trailingRows = Math.max(
      total - leadingRows - entries.length,
      0,
    );
    topSpacer.style.blockSize = `${leadingRows * rowHeight}px`;
    bottomSpacer.style.blockSize = `${trailingRows * rowHeight}px`;
    if (empty !== null && total === 0) {
      root.insertBefore(empty, bottomSpacer.parentElement === root ? bottomSpacer : null);
    } else empty?.remove();
    const retainedElements = new Set(entries.map((entry) => entry.element));
    for (const entry of renderedByIndex.values()) {
      if (!retainedElements.has(entry.element)) entry.element.remove();
    }
    for (const [index, entry] of entries.entries()) {
      const next = root.children[index + 1];
      if (next !== entry.element) root.insertBefore(entry.element, next);
    }
    renderedByIndex = nextByIndex;
    painted = {offset, total};
    return entries;
  }

  function commitWindow(generation, window, preferredNodeId = null, reveal = true, passive = false) {
    let rowAction = null;
    const accepted = table.commitWindow(generation, window, (admittedRequest, restoreScroll) => {
      const total = window.total;
      const requestKind = admittedRequest?.kind ?? null;
      // Only the keyboard read that pages in the active row for a row key
      // carries that key; any other commit supersedes it.
      const pendingAction = requestKind === "keyboard" ? pendingRowKey : null;
      pendingRowKey = null;
      if (passive) passiveReveal = true;
      const requestedIndex = admittedRequest?.index ?? null;
      const entries = paintRows(window);
      restoreScroll();

      // With no active node, only a list that holds focus takes a nearby row;
      // otherwise focus marks one later.
      const adopting = activeNodeId !== null || withinFocus();
      const anchorMatches = activeNodeId !== null && window.anchor_node_id === activeNodeId;
      const disappeared = anchorMatches && window.anchor_visible_index === null;
      // A window of another view revision that does not anchor the active
      // node says nothing of where that node now is: the old index may name
      // another row there.
      const viewChanged = activeNodeId !== null && !anchorMatches && committedRevision !== null
        && window.view_revision != null && window.view_revision !== committedRevision;
      if (window.view_revision != null) committedRevision = window.view_revision;
      if (disappeared) { passiveReveal = true; clearActive(true); }
      else if (anchorMatches) {
        activeVisibleIndex = window.anchor_visible_index;
        if (requestKind === "external" && preferredNodeId === null) passiveReveal = true;
      }
      let target = null;
      if (requestKind === "keyboard") {
        // A highlight table pages in only the active row, so its keyboard
        // read takes the active node's row; a plain table travels by index.
        target = callbacks.highlight === undefined ? renderedByIndex.get(requestedIndex) ?? null
          : entries.find(entry => entry.row.node_id === activeNodeId) ?? null;
        // A row key acts only on its own row: another node at the paged-in
        // index leaves the row detached and sends nothing.
        if (pendingAction !== null && target?.row.node_id !== pendingAction.nodeId) {
          target = null;
          passiveReveal = true;
        }
      } else if (preferredNodeId !== null) {
        target = entries.find(entry => entry.row.node_id === preferredNodeId) ?? null;
      } else if (passiveReveal) {
        target = entries.find(entry => entry.row.node_id === activeNodeId) ?? null;
      } else if (requestKind === "scroll") {
        target = adopting ? activeInView() ?? visibleEntry() : null;
      } else if (anchorMatches) {
        target = entries.find(entry => entry.row.node_id === activeNodeId) ?? null;
      }
      if (
        !passiveReveal && !anchorMatches && !viewChanged && target === null && requestKind !== "scroll" &&
        requestedIndex !== null && adopting
      ) {
        target = renderedByIndex.get(requestedIndex) ?? null;
      }
      if (
        !passiveReveal && !anchorMatches && target === null && requestKind !== "scroll" && activeNodeId !== null
      ) {
        target = entries.find(
          (entry) => entry.row.node_id === activeNodeId,
        ) ?? null;
      }
      // With no active node, a focused list takes a nearby row; so does a
      // preferred node the window does not hold. An active node the window
      // does not hold is kept, never replaced by a nearby row.
      if (
        !passiveReveal && !anchorMatches && target === null && requestKind !== "scroll" && entries.length > 0
        && adopting && (activeNodeId === null || preferredNodeId !== null)
      ) {
        target = nearestEntry(entries, activeVisibleIndex);
      }
      if (target === null) {
        if (viewChanged && total > 0) {
          detachActive();
          activeVisibleIndex = null;
        } else if ((passiveReveal || anchorMatches || activeNodeId !== null) && !disappeared && total > 0) {
          detachActive();
        }
        else clearActive(adopting && (passiveReveal || requestKind === "scroll" || disappeared));
      } else {
        if (requestKind === "keyboard" || preferredNodeId !== null) passiveReveal = false;
        setActive(target, reveal && requestKind !== "scroll", requestKind === "keyboard" || preferredNodeId !== null);
        if (pendingAction !== null) rowAction = pendingAction;
      }
    }, reveal);
    if (rowAction !== null) {
      // The key acts once the page's own commit has returned, never inside it.
      const pending = pendingRowAction = rowAction;
      queueMicrotask(() => {
        if (disposed || pendingRowAction !== pending) return;
        pendingRowAction = null;
        const current = renderedByIndex.get(activeVisibleIndex);
        if (current?.element === activeElement && current.row.node_id === pending.nodeId) {
          actOnActiveRow(pending.event, true);
        }
      });
    }
    return accepted;
  }

  // travel marks a reveal that answers keyboard travel: the scroll it causes
  // reaches the page's manualScroll as the user's, so Follow turns off when
  // the travel takes its row out of view.
  function setActive(entry, reveal = true, travel = false) {
    const changed = activeNodeId !== entry.row.node_id;
    if (activeElement !== null) {
      delete activeElement.dataset.active;
      setRowTabbable(activeElement, false);
    }
    activeElement = entry.element;
    activeElement.dataset.active = "true";
    setRowTabbable(activeElement, true);
    activeNodeId = entry.row.node_id;
    activeVisibleIndex = entry.row.visible_index;
    initializedActive = true;
    root.setAttribute("aria-activedescendant", activeElement.id);
    if (reveal) {
      revealActiveRow(travel);
    }
    if (changed) activeChanged(activeNodeId);
  }

  function revealActiveRow(travel = false) {
    if (activeVisibleIndex !== null) table.revealRow(activeVisibleIndex, travel);
  }

  function clearActive(suppressFocusInitialization = false) {
    const changed = activeNodeId !== null;
    detachActive();
    activeNodeId = null;
    activeVisibleIndex = null;
    initializedActive = suppressFocusInitialization;
    if (changed) activeChanged(null);
  }

  function detachActive() {
    if (activeElement !== null) {
      delete activeElement.dataset.active;
      setRowTabbable(activeElement, false);
    }
    activeElement = null;
    root.removeAttribute("aria-activedescendant");
  }

  // Moves the active row to a row in a table without a highlight callback;
  // a table with one travels through travel(). A row outside the window is
  // paged in first.
  function navigateTo(visibleIndex) {
    pendingRowKey = null;
    pendingRowAction = null;
    table.resetTravel();
    if (visibleIndex < 0 || visibleIndex >= table.total) {
      return;
    }
    const rendered = renderedByIndex.get(visibleIndex);
    if (rendered !== undefined) {
      acceptRenderedIntent(rendered, true, true);
      return;
    }
    table.requestKeyboard(visibleIndex);
  }

  // Where keyboard travel starts: the row the page's pending travel is heading
  // for, else the active row (kept while it is detached), else, with no active
  // row, the first fully visible row.
  function travelOrigin() {
    const pending = pendingTravelTarget() ?? null;
    if (Number.isSafeInteger(pending) && pending >= 0 && pending < table.total) return pending;
    if (activeVisibleIndex !== null) return activeVisibleIndex;
    const [first, last] = table.bounds(true);
    return last >= first ? first : null;
  }

  // The one emitter of keyboard travel in a table with a highlight callback:
  // Up and Down, plain or Shift, name the row beside travelOrigin(), Home and
  // End the first or last row, and ArrowRight and ArrowLeft the active row's
  // child or parent (`to`). Only Shift+Up and Shift+Down extend; the rest
  // replace. Each carries {index, from: origin}, and the node when that row
  // is rendered. The active row stays until the page
  // paints the server's reply, which commits it with the highlight's node.
  function travel({move, extend = false, to = null}) {
    const from = to === null ? travelOrigin() : activeVisibleIndex;
    // Travel supersedes a pending keyboard or scroll read of the table's own.
    table.invalidateInternalRequest();
    const total = table.total;
    if (total <= 0) return;
    const index = to !== null ? Math.max(0, Math.min(total - 1, to))
      : move === "first" ? 0 : move === "last" ? total - 1
        : from === null ? (move > 0 ? 0 : total - 1) : Math.max(0, Math.min(total - 1, from + move));
    const rendered = renderedByIndex.get(index);
    highlight(extend ? "extend" : "replace", rendered?.row.node_id ?? null, true, index, from);
  }

  function reconcileVisibleActive(preferredIndex = null) {
    if (passiveReveal || callbacks.interactionAllowed?.() === false) {
      const retained = [...renderedByIndex.values()].find(entry => entry.row.node_id === activeNodeId);
      if (retained !== undefined) setActive(retained, false);
      else detachActive();
      return;
    }
    if (activeNodeId === null && !withinFocus()) return;
    const target = activeInView() ?? visibleEntry(preferredIndex);
    if (target !== null) {
      if (target.element !== activeElement) {
        setActive(target, false);
      }
    } else {
      clearActive(true);
    }
  }

  // A marked active row stays active while any of it is in view, such as a
  // last row that a fractional scroll extent leaves a device pixel short;
  // only a row wholly out of view gives way to a fully visible one.
  function activeInView() {
    const entry = renderedByIndex.get(activeVisibleIndex);
    if (entry === undefined || entry.row.node_id !== activeNodeId) return null;
    const [first, last] = table.bounds();
    return last >= first && activeVisibleIndex >= first && activeVisibleIndex <= last ? entry : null;
  }

  function visibleEntry(preferredIndex = null) {
    const [firstFullIndex, lastFullIndex] = table.bounds(true);
    if (lastFullIndex < firstFullIndex) return null;
    const nearestIndex = preferredIndex ?? activeVisibleIndex ?? firstFullIndex;
    let active = null;
    let nearest = null;
    for (const entry of renderedByIndex.values()) {
      const index = entry.row.visible_index;
      if (index < firstFullIndex || index > lastFullIndex) {
        continue;
      }
      if (index === preferredIndex) {
        return entry;
      }
      if (entry.row.node_id === activeNodeId) {
        active = entry;
      }
      if (
        nearest === null ||
        Math.abs(index - nearestIndex) <
          Math.abs(nearest.row.visible_index - nearestIndex)
      ) {
        nearest = entry;
      }
    }
    return active ?? nearest;
  }

  function acceptRenderedIntent(entry, reveal = true, travel = false) {
    pendingRowKey = null;
    pendingRowAction = null;
    passiveReveal = false;
    table.invalidateInternalRequest();
    setActive(entry, reveal, travel);
  }

  // Only the active row's in-row controls are Tab stops, so Tab from the root
  // reaches that row's controls and no other row's. The page's disabled and
  // hidden still decide whether a control can take focus.
  function setRowTabbable(element, tabbable) {
    for (const child of element.children) {
      if (child.tagName === "BUTTON" || child.tagName === "INPUT" || child.dataset?.rowControl !== undefined) {
        child.tabIndex = tabbable ? 0 : -1;
      }
      setRowTabbable(child, tabbable);
    }
  }

  // A button, an input or an element the page marks with data-row-control
  // inside a row owns its clicks; the row neither moves nor activates.
  function inRowControl(target, tags = ["BUTTON", "INPUT"]) {
    for (let node = target; node !== null && node !== root; node = node.parentElement) {
      if (tags.includes(node.tagName) || node.dataset?.rowControl !== undefined) return true;
    }
    return false;
  }

  function onKeyDown(event) {
    // A newer key supersedes a row key still waiting for its row.
    pendingRowKey = null;
    pendingRowAction = null;
    // A button or data-row-control keeps its own Enter and Space. Every other
    // key, and every key on an input, reaches the table as from the root: a
    // checkbox's native Space is consumed only while interaction is blocked.
    if ((event.key === "Enter" || event.key === " ") && inRowControl(event.target, ["BUTTON"])) return;
    if (callbacks.interactionAllowed?.() === false) {
      event.stopPropagation();
      if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", " ", "ContextMenu"].includes(event.key)
          || (event.key === "F10" && event.shiftKey)) {
        event.preventDefault();
      }
      return;
    }
    // Travel from an in-row control returns focus to the root, the list's
    // Tab stop, so focus never stays on a row that stops being active.
    if (event.target != null && inRowControl(event.target) && !event.altKey && !event.ctrlKey && !event.metaKey
        && ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
      root.focus({preventScroll: true});
    }
    const gesture = keyboardHighlightGesture(event);
    if (!event.defaultPrevented && callbacks.highlight !== undefined && gesture !== null) {
      event.preventDefault();
      if (gesture !== "clear") travel(gesture);
      else {
        table.invalidateInternalRequest();
        highlight(gesture, null);
      }
      return;
    }
    if (event.altKey || event.ctrlKey || event.metaKey
        || !["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) table.invalidateInternalRequest();
    if (
      event.defaultPrevented || event.altKey || event.ctrlKey ||
      event.metaKey
    ) {
      return;
    }
    if (activeVisibleIndex === null) {
      if (event.key === "Home" && table.total > 0) {
        event.preventDefault();
        navigateTo(0);
      } else if (event.key === "End" && table.total > 0) {
        event.preventDefault();
        navigateTo(table.total - 1);
      }
      return;
    }
    const contextKey = event.key === "ContextMenu" || (event.key === "F10" && event.shiftKey);
    // Plain Space on the list acts on the active row's checkbox; an input
    // keeps its own Space and Shift+Space keeps the browser's.
    const spaceKey = event.key === " " && !event.shiftKey && !inRowControl(event.target);
    if (contextKey || spaceKey || event.key === "Enter" || event.key === "ArrowRight" || event.key === "ArrowLeft") {
      if (!contextKey) event.preventDefault();
      // A held Space toggles once, as a native checkbox does.
      if (spaceKey && event.repeat) return;
      const reveal = revealActiveForRowKey(event);
      if (reveal !== "wait") actOnActiveRow(event, reveal === "revealed");
      return;
    }
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        navigateTo(Math.min((table.keyboardIndex ?? activeVisibleIndex) + 1, table.total - 1));
        break;
      case "ArrowUp":
        event.preventDefault();
        navigateTo(Math.max((table.keyboardIndex ?? activeVisibleIndex) - 1, 0));
        break;
      case "Home":
        event.preventDefault();
        navigateTo(0);
        break;
      case "End":
        event.preventDefault();
        navigateTo(table.total - 1);
        break;
    }
  }

  // A row key acts on the active row, which a manual scroll can leave out of
  // view or detached outside the rendered window. Like travel, the key first
  // reveals a row wholly out of view ("revealed"); a detached row is paged in through a
  // keyboard read ("wait") whose commit applies the key once.
  function revealActiveForRowKey(event) {
    const rendered = activeEntry();
    if (activeNodeId === null || activeVisibleIndex === null) return "act";
    if (activeElement !== null) {
      // A partly clipped row is in view; the key acts on it where it is.
      const [first, last] = table.bounds();
      if (rendered?.element !== activeElement || last < first
          || (activeVisibleIndex >= first && activeVisibleIndex <= last)) return "act";
      acceptRenderedIntent(rendered, true, true);
      return "revealed";
    }
    if (renderedByIndex.has(activeVisibleIndex) || activeVisibleIndex < 0 || activeVisibleIndex >= table.total) return "act";
    event.preventDefault();
    table.resetTravel();
    pendingRowKey = {event, nodeId: activeNodeId};
    table.requestKeyboard(activeVisibleIndex);
    return "wait";
  }

  // The active node's own rendered row. A row at the active index that holds
  // another node is not it, so a row key there acts on no row.
  function activeEntry() {
    const entry = renderedByIndex.get(activeVisibleIndex);
    return entry?.row.node_id === activeNodeId ? entry : undefined;
  }

  function actOnActiveRow(event, revealed = false) {
    const active = activeEntry();
    if (active === undefined) return;
    if (event.key === "ContextMenu" || event.key === "F10") {
      table.invalidateInternalRequest();
      if (revealed) {
        // Open the menu after the reveal's own scroll event, which the browser
        // dispatches before the next frame, so it is placed on the row where
        // the reveal leaves it.
        event.preventDefault();
        const pending = pendingRowAction = {event, nodeId: active.row.node_id};
        document.defaultView.requestAnimationFrame(() => {
          if (disposed || pendingRowAction !== pending) return;
          pendingRowAction = null;
          const current = renderedByIndex.get(activeVisibleIndex);
          if (current?.element === activeElement && current.row.node_id === pending.nodeId) {
            context(current.row.node_id, pending.event, current.element);
          }
        });
      } else {
        context(active.row.node_id, event, active.element);
      }
    } else if (event.key === "ArrowRight") {
      if (active.row.expanded === false) {
        table.invalidateInternalRequest();
        toggle(active.row.node_id, true);
      } else if (active.row.expanded === true && active.row.first_child_visible_index !== null) {
        travelOrNavigate(active.row.first_child_visible_index);
      }
    } else if (event.key === "ArrowLeft") {
      if (active.row.expanded === true) {
        table.invalidateInternalRequest();
        toggle(active.row.node_id, false);
      } else if (active.row.parent_visible_index !== null) {
        travelOrNavigate(active.row.parent_visible_index);
      }
    } else if (event.key === "Enter") {
      table.invalidateInternalRequest();
      activate(active.row.node_id);
    } else if (event.key === " ") {
      // As a click on that checkbox, so the page's own handlers run.
      table.invalidateInternalRequest();
      rowCheckbox(active.element)?.click();
    }
  }

  // ArrowRight to a child or ArrowLeft to a parent: named travel with a
  // highlight callback, else a move of the active row.
  function travelOrNavigate(visibleIndex) {
    if (callbacks.highlight !== undefined) travel({to: visibleIndex});
    else navigateTo(visibleIndex);
  }

  // A row's first enabled, shown checkbox, in document order.
  function rowCheckbox(element) {
    for (const child of element.children) {
      if (child.tagName === "INPUT" && child.type === "checkbox" && !child.disabled && !child.hidden) return child;
      const nested = rowCheckbox(child);
      if (nested !== null) return nested;
    }
    return null;
  }

  function dispose() {
    if (disposed) {
      return;
    }
    disposed = true;
    if (viewportRecord !== null) {
      keepViewport();
      viewport.removeEventListener("scroll", keepViewport);
    }
    table.dispose();
    root.removeEventListener("keydown", onKeyDown);
    root.removeEventListener("focus", onFocus);
    root.removeEventListener("focusin", onFocusIn);
    for (const [name, listener] of interruptListeners) {
      document.removeEventListener(name, listener, {capture: true});
    }
  }

  function commitPassiveWindow(generation, window) {
    return commitWindow(generation, window, null, false, true);
  }
  // Repaints the shown window with newer cell data, such as execution progress:
  // the same offset, total and rows. Pending reads, scroll and the active row
  // stay; any other window comes through a request.
  function refreshWindow(window) {
    if (disposed || painted?.offset !== window.offset || painted.total !== window.total
        || window.rows.length !== renderedByIndex.size
        || !window.rows.every((row) => renderedByIndex.get(row.visible_index)?.row.node_id === row.node_id)) {
      return false;
    }
    // Replacing rows can briefly shrink the extent, which clamps the scroll.
    const scrollTop = viewport.scrollTop;
    paintRows(window);
    if (viewport.scrollTop !== scrollTop) table.setScrollTop(scrollTop, false);
    const active = renderedByIndex.get(activeVisibleIndex);
    if (activeElement !== null && active !== undefined && active.element !== activeElement) setActive(active, false);
    return true;
  }
  // Replaces the opted-in empty text, whether or not it is shown.
  function setEmptyText(text) {
    if (empty === null || typeof text !== "string") throw new TypeError("tree empty text must be a string");
    updateText(empty, text);
  }
  // explicit: the page's navigation, such as Go to current or a move reveal,
  // not a Follow tick, so it writes even during the user's gesture.
  function setPassiveScrollOffset(offset, explicit = false) {
    passiveReveal = true;
    table.setFollowScrollTop(offset * rowHeight, explicit);
  }
  // Shows a table created again for a record at its left viewport (scrollTop),
  // after the first window commits: there while its first row still exists,
  // else with the row at highlightIndex revealed, else at the top. A position
  // outside the window reads the window there through requestIndex.
  function restoreViewport(scrollTop, highlightIndex = null) {
    if (disposed) return;
    if (Number.isFinite(scrollTop) && scrollTop >= 0 && Math.floor(scrollTop / rowHeight) < table.total) {
      table.setScrollTop(scrollTop);
      return;
    }
    table.setScrollTop(0);
    if (Number.isSafeInteger(highlightIndex) && highlightIndex >= 0 && highlightIndex < table.total) {
      table.revealRow(highlightIndex);
    }
  }
  function cancelNavigation() {
    table.cancelNavigation();
  }

  // setScrollTop is a page's own scroll of the viewport: the table writes it,
  // so its scroll is never the user's.
  return Object.freeze({beginWindowRequest: table.beginWindowRequest, commitWindow,
    commitPassiveWindow, refreshWindow, setPassiveScrollOffset, restoreViewport,
    activePlace: () => ({nodeId: activeNodeId, visibleIndex: activeVisibleIndex}),
    setScrollTop: table.setScrollTop, setEmptyText,
    acceptsWindow: table.acceptsWindow, finishWindowRequest: table.finishWindowRequest,
    schedule: table.schedule, cancelNavigation, dispose});
}

const INTERRUPT_EVENTS = Object.freeze(["pointerdown", "wheel", "touchstart", "input", "contextmenu", "keydown"]);
const FLAT_MODES = Object.freeze(["flat", "row-action"]);
const FLAT_OPTIONS = Object.freeze(["mode", "slots", "rowKey", "decorateRow"]);
const MAX_FLAT_ROWS = 256;

// A flat table ({mode: "flat"} or {mode: "row-action"}) is static: its root is
// a row group of instance-height rows with no Tab stop, active row or arrow
// travel, so each row's own controls are its Tab stops. The page owns the
// role="table" element around the root and its header row. setRows publishes
// the page's rows as one window of at most 256, so the controller never asks
// for another. decorateRow(element, row, kept) fills a new row with its cells,
// or updates a kept one. Without rowKey every render rebuilds every row; with
// it a row is kept by its key and moved only when out of place, so a row that
// only shifts keeps its element and focus; a kept row that moves does so with
// moveBefore where the browser has it, which keeps its focus too. Inert fillers keep slots rows tall.
// In row-action mode a row paints hover, press, focus and disabled from its one
// data-row-action button, which stays the accessible action; a click elsewhere
// on the row clicks that button.
function createFlatTable(root, options, rowHeight, viewport, topInset, document) {
  if (!FLAT_MODES.includes(options.mode)) throw new TypeError("table mode must be flat or row-action");
  for (const name of Object.keys(options)) {
    if (!FLAT_OPTIONS.includes(name)) throw new TypeError(`flat table option ${name} is not supported`);
  }
  const slots = options.slots ?? 0;
  if (!Number.isSafeInteger(slots) || slots < 0) throw new TypeError("table slots must be a non-negative integer");
  const keyed = options.rowKey !== undefined;
  const rowKey = optionalCallback(options, "rowKey");
  const decorateRow = optionalCallback(options, "decorateRow");
  const rowAction = options.mode === "row-action";

  root.classList.add("nami-data-table");
  if (rowAction) root.classList.add("nami-data-table--row-action");
  root.style.setProperty("--row-h", `${rowHeight}px`);
  root.setAttribute("role", "rowgroup");
  root.replaceChildren();

  let painted = [];
  let byKey = new Map();
  const fillers = [];
  const table = createTableController(viewport, rowHeight, topInset, {
    requestIndex: () => { throw new Error("a flat table never asks for another window"); },
  });

  function createFlatRow() {
    const element = document.createElement("div");
    element.classList.add("nami-data-table__row");
    element.setAttribute("role", "row");
    if (rowAction) {
      // As Setup's select.contains(target): the action's own clicks are not
      // forwarded, and a disabled button's click() does nothing.
      element.addEventListener("click", (event) => {
        const [action] = rowActions(element);
        if (!action.contains(event.target)) action.click();
      });
    }
    return element;
  }

  // Runs after every decorate, so an update that replaces cells keeps them.
  function settleRow(element) {
    for (const cell of element.children) {
      cell.classList.add("nami-data-table__cell");
      cell.setAttribute("role", "cell");
    }
    if (rowAction) {
      const actions = rowActions(element);
      if (actions.length !== 1 || actions[0].tagName !== "BUTTON") {
        throw new TypeError("a row-action row needs one data-row-action button");
      }
    }
  }

  function createFiller() {
    const filler = document.createElement("div");
    filler.classList.add("nami-data-table__row", "nami-data-table__row--filler");
    filler.ariaHidden = "true";
    filler.inert = true;
    return filler;
  }

  function paint(rows, keys) {
    const nextByKey = new Map();
    const elements = rows.map((row, index) => {
      const keptElement = keyed ? byKey.get(keys[index]) : undefined;
      const element = keptElement ?? createFlatRow();
      decorateRow(element, row, keptElement !== undefined);
      settleRow(element);
      if (keyed) nextByKey.set(keys[index], element);
      return element;
    });
    const current = new Set(elements);
    for (const element of painted) {
      if (!current.has(element)) element.remove();
    }
    // Move a row only when it is out of place, as Setup's recent pairs do. A
    // kept row that is still in the root moves with moveBefore when the browser
    // has it, which keeps its focus and state; else insertBefore.
    for (const [index, element] of elements.entries()) {
      if (root.children[index] === element) continue;
      const reference = root.children[index] ?? null;
      if (element.parentElement === root && typeof root.moveBefore === "function") root.moveBefore(element, reference);
      else root.insertBefore(element, reference);
    }
    // Fillers follow the rows, so they never shift the rows' zebra.
    const fillerCount = Math.max(0, slots - rows.length);
    while (fillers.length > fillerCount) fillers.pop().remove();
    while (fillers.length < fillerCount) {
      const filler = createFiller();
      fillers.push(filler);
      root.insertBefore(filler, null);
    }
    painted = elements;
    byKey = nextByKey;
  }

  function setRows(rows) {
    if (!Array.isArray(rows) || rows.length > MAX_FLAT_ROWS) {
      throw new TypeError("table rows must be an array of at most 256 rows");
    }
    const keys = keyed ? rows.map((row) => rowKey(row)) : [];
    if (new Set(keys).size !== keys.length) throw new TypeError("table row keys must be unique");
    const generation = table.beginWindowRequest();
    table.commitWindow(generation, {offset: 0, total: rows.length, rows}, (_request, restoreScroll) => {
      paint(rows, keys);
      restoreScroll();
    }, false);
  }

  return Object.freeze({setRows, dispose: table.dispose});
}

// A flat row's data-row-action controls, in document order.
function rowActions(element) {
  const actions = [];
  for (const child of element.children) {
    if (child.dataset?.rowAction !== undefined) actions.push(child);
    actions.push(...rowActions(child));
  }
  return actions;
}

function optionalCallback(callbacks, name) {
  if (callbacks === null || typeof callbacks !== "object") {
    throw new TypeError("tree callbacks must be an object");
  }
  const callback = callbacks[name];
  if (callback === undefined) {
    return () => {};
  }
  if (typeof callback !== "function") {
    throw new TypeError(`tree ${name} callback must be a function`);
  }
  return callback;
}

function createSpacer(document) {
  const spacer = document.createElement("div");
  spacer.classList.add("nami-tree__spacer");
  spacer.ariaHidden = "true";
  return spacer;
}

function snapshotRow(row) {
  return Object.freeze({
    node_id: row.node_id,
    display: row.display,
    depth: row.depth,
    visible_index: row.visible_index,
    parent_visible_index: row.parent_visible_index,
    first_child_visible_index: row.first_child_visible_index,
    position_in_set: row.position_in_set,
    set_size: row.set_size,
    expanded: row.expanded,
  });
}

function createRow(document, treeId, row, onDisclosureClick) {
  const element = document.createElement("div");
  element.classList.add("nami-tree-row");
  element.id = `nami-tree-${treeId}-row-${row.visible_index}`;
  element.dataset.nodeId = row.node_id;
  // Zebra follows the row's index, not its place among the children, which
  // shifts with an odd window offset.
  if (row.visible_index % 2 === 1) element.dataset.stripe = "true";
  element.setAttribute("role", "treeitem");
  element.ariaLevel = String(row.depth + 1);
  element.ariaPosInSet = String(row.position_in_set);
  element.ariaSetSize = String(row.set_size);
  element.style.setProperty("--nami-tree-depth", String(row.depth));
  if (row.expanded !== null) {
    element.ariaExpanded = String(row.expanded);
  }

  const disclosure = document.createElement("span");
  disclosure.classList.add("nami-tree-row__disclosure");
  disclosure.ariaHidden = "true";
  if (row.expanded === null) {
    disclosure.classList.add("nami-tree-row__disclosure--leaf");
  }
  disclosure.addEventListener("click", onDisclosureClick);
  const label = document.createElement("span");
  label.classList.add("nami-tree-row__label");
  renderFilesystemText(label, row.display);
  element.append(disclosure, label);
  return element;
}

function nearestEntry(entries, visibleIndex) {
  if (visibleIndex === null) {
    return entries[0];
  }
  return entries.reduce((nearest, entry) =>
    Math.abs(entry.row.visible_index - visibleIndex) <
      Math.abs(nearest.row.visible_index - visibleIndex)
      ? entry
      : nearest);
}
