import { wording } from "./causes.js";
import { createTableHeader, createTree } from "./data_table.js";
import { createExecutionConfirmation } from "./execution_confirmation.js";
import { createFilterMenu } from "./filter_menu.js";
import { formatByteCount, formatLocalDateTime } from "./format.js";
import { button, element, iconButton } from "./page_parts.js";
import { renderFilesystemText, renderText } from "./render.js";
import { createReviewDetails } from "./review_details.js";
import { createSearchBox } from "./review_toolbar.js";
import { createRowMenu } from "./row_menu.js";
import { currentSnapshot, form, sessionReleased, sessionState, stopAttempt } from "./task_record.js";
import { comparisonRecording, taskCanStop, taskControls, taskStatusDigest } from "./task_status.js";

const COLUMNS = [
  ["filename", "Name", 9], ["status", "Status", 8], ["a-size", "A size", 5],
  ["b-size", "B size", 5], ["a-modified", "A modified", 8], ["b-modified", "B modified", 8],
];
const FILTERS = [["differences", "Differences"], ["only-a", "Only in A"], ["only-b", "Only in B"]];
const STATUS = {
  same: "Same", differs: "Differs", "only-a": "Only in A", "only-b": "Only in B", case: "Case differs",
  "case-differs": "Case and metadata differ", unreadable: "Unreadable", type: "File vs folder",
};
const LARGE = "Over 120,000 entries. Choose a smaller folder to avoid the 150,000 limit.";
const differences = n => `${n.toLocaleString()} difference${n === 1 ? "" : "s"}`;
const modified = time => time === null ? "—" : formatLocalDateTime(Number(BigInt(time) / 1000000n), true);
const size = bytes => bytes === null ? "—" : formatByteCount(bytes);

function status(row) {
  if (!row.is_container) return STATUS[row.status];
  if (row.status.startsWith("only-")) return `${STATUS[row.status]}, ${row.items.toLocaleString()} item${row.items === 1 ? "" : "s"}`;
  return [row.status === "same" ? null : STATUS[row.status], differences(row.differences)].filter(Boolean).join(" · ");
}

function decorateRow(node, row) {
  node.classList.add("nami-file-row");
  node.dataset.folder = String(row.is_container);
  node.style.setProperty("--nami-file-depth", String(row.depth));
  const name = element("div", "nami-file-row__cell nami-file-row__name");
  node.children[0].classList.add("nami-file-row__disclosure");
  node.children[0].append(element("span", "nami-file-row__chevron"));
  node.children[1].classList.add("nami-file-row__name-text");
  name.append(...Array.from(node.children));
  name.title = name.textContent;
  node.append(name);
  for (const value of [status(row), size(row.a_size), size(row.b_size), modified(row.a_modified), modified(row.b_modified)]) {
    const cell = element("div", "nami-file-row__cell", value);
    cell.title = value;
    node.append(cell);
  }
}

export function createComparisonPanel(callbacks, detailsState) {
  const {comparisonBlocker, getComparisonDetail, getComparisonWindow, openComparisonView, updateComparisonView} = callbacks;
  const root = element("section", "nami-plan-review nami-comparison");
  root.ariaLabel = "Folder comparison";
  const top = element("div", "nami-card nami-plan-review__plan");
  const paths = element("div", "nami-plan-review__paths");
  const a = element("p", "nami-plan-review__path");
  const b = element("p", "nami-plan-review__path");
  paths.append(a, b);
  const home = button("Browse");
  const rescan = button("Rescan");
  const adopt = button("Adopt checksums");
  const send = button("Send to Sync", "nami-button nami-button--primary");
  const actions = element("div", "nami-plan-review__control-group");
  actions.append(home, rescan, adopt, send);
  top.append(paths, actions);
  const summary = element("div", "nami-card nami-plan-review__summary");
  const message = element("p", "nami-plan-review__status");
  message.setAttribute("role", "status");
  const blocker = button("", "nami-button nami-hyperlink-button");
  const cancel = button("Cancel");
  const toggle = button("Details", "nami-button nami-button--clear");
  const reload = button("Retry");
  summary.append(message, blocker, cancel, reload, toggle);
  const content = element("div", "nami-plan-review__content");
  const card = element("div", "nami-card nami-plan-review__table-card");
  const tools = element("div", "nami-comparison__tools");
  const back = iconButton("arrow-left", "Back");
  const forward = iconButton("arrow-right", "Forward");
  const crumbs = element("nav", "nami-comparison__crumbs");
  crumbs.ariaLabel = "Folder path";
  const filters = createFilterMenu(FILTERS, selected => change({filters:[...selected]}), "Status");
  const search = createSearchBox("comparison", "Search folders and files", query => change({searchQuery:query}));
  tools.append(back, forward, crumbs, filters.element, search.element);
  const list = element("div", "nami-file-list nami-table-scroll nami-table-scroll--single nami-plan-review__list");
  const grid = element("div", "nami-file-list__grid nami-table-layout");
  const columns = element("div");
  const rows = element("div", "nami-table__body nami-plan-review__rows");
  rows.ariaLabel = "Compared items";
  const header = createTableHeader(columns, grid, COLUMNS.map(([name, label, minimum]) =>
    ({name, label, minimum, flexible:name === "filename", sort:name})),
    patch => change(patch.sortColumn === "path" ? {...patch, sortColumn:"filename"} : patch));
  grid.append(columns, rows);
  list.append(grid);
  card.append(tools, list);
  content.append(card);
  const details = createReviewDetails();
  const facts = element("p", "nami-field__hint");
  details.task.append(facts);
  root.append(top, summary, content, details.element);
  const menu = createRowMenu(root);
  const choices = element("div", "nami-execution-confirmation__choices");
  const confirmation = createExecutionConfirmation([root], {
    id:"adoption-confirmation", heading:"Adopt checksums", confirm:"Adopt",
    consequence:"File contents haven’t been compared. Run Verify on the receiving folder to check them.",
    content:choices, live:true, least:0,
    count:(count, direction) => direction ? `${direction} · ${count.toLocaleString()} eligible` : "Choose a direction",
  });
  root.append(confirmation.element);
  let visit = null;
  const focus = view => view.crumbs.at(-1)?.node_id ?? null;
  const currentRow = id => visit?.page?.rows.find(row => row.node_id === id);

  function clearPage() {
    if (visit.tree) {
      visit.browse.active = visit.tree.activePlace();
      visit.tree.dispose();
      visit.tree = null;
    }
    visit.page = visit.detail = null;
    menu.close();
    rows.replaceChildren();
    rows.removeAttribute("aria-activedescendant");
    details.placeholder(true);
    details.paint(() => {});
  }

  function suspend() {
    if (!visit) return;
    visit.dismiss?.();
    clearTimeout(visit.timer);
    clearPage();
    search.cancelTimer();
    filters.close();
    visit = null;
  }

  function paint() {
    const {task, view, info, waiting, error, note} = visit;
    const model = form(task);
    const stop = stopAttempt(task);
    const completed = sessionState(task) === "completed" && sessionReleased(task);
    const digest = taskStatusDigest(task, false, info);
    const live = sessionState(task) === "active";
    const check = model.attempt?.recovery?.canCheck;
    cancel.hidden = !live;
    cancel.disabled = !taskCanStop(task) && !stop?.recovery?.canCheck;
    renderText(cancel, stop?.recovery?.canCheck ? "Check cancellation" : "Cancel");
    home.disabled = Boolean(visit.browse.adopting);
    rescan.disabled = Boolean(info.replaced || info.setup.closePending || model.attempt && !check);
    renderText(rescan, check ? "Check outcome" : "Rescan");
    send.hidden = !completed;
    send.disabled = Boolean(info.unclosedNotice || model.attempt || info.setup.closePending);
    adopt.hidden = !completed || !view?.recorded;
    adopt.disabled = send.disabled || info.replaced || visit.busy || home.disabled;
    toggle.hidden = content.hidden = view === null;
    reload.hidden = !error;
    toggle.disabled = visit.busy || !visit.page;
    toggle.ariaExpanded = String(detailsState.expanded);
    details.element.hidden = view === null || !detailsState.expanded;
    const owner = waiting && callbacks.taskName(waiting);
    blocker.hidden = !owner;
    if (owner) renderText(blocker, "Waiting for " + owner);
    const progress = currentSnapshot(task);
    renderText(message, [
      view ? differences(view.differences) + " · Metadata only" : completed ? "Opening comparison…" : digest.detail,
      model.setup.record && progress?.terminal_result ? comparisonRecording(progress.terminal_result) : null,
      wording(info.keptNotice), wording(info.unclosedNotice),
      ...digest.warnings.full, ...digest.liveWarnings.full,
      view?.unread ? "Some entries could not be read." : null,
      view?.large || progress?.phase === "comparison-large" ? LARGE : null,
      live && progress?.phase === "comparison-prior-large"
        ? "Inventory previously held over 120,000 entries. A smaller folder may avoid the 150,000 limit." : null,
      wording(stop?.recovery?.message ?? stop?.refusal ?? info.setup.startNotice), error, note, visit.browse.adoptionNotice,
    ].filter(Boolean).join(" "));
    if (view) {
      header.render({sortColumn:view.sort_column, sortDirection:view.sort_direction, disabled:visit.busy});
      filters.render(view.filters, {}, visit.busy);
      back.disabled = visit.busy;
      forward.disabled = visit.busy || !model.browse.forward?.length;
      renderText(facts, `File size, modified time (within ${view.granularity_ns} ns) and managed attributes. File contents weren’t read.`);
    }
  }

  async function observeWait(owner, ticket) {
    if (visit !== owner || owner.ticket !== ticket || taskControls(owner.task).state !== "pending" || currentSnapshot(owner.task)?.external_wait) return;
    let result;
    try { result = await comparisonBlocker(owner.task.id, owner.task.snapshot.sessionId); } catch {}
    if (visit !== owner || owner.ticket !== ticket || taskControls(owner.task).state !== "pending" || currentSnapshot(owner.task)?.external_wait) return;
    owner.waiting = result?.task_id;
    paint();
    owner.timer = setTimeout(() => observeWait(owner, ticket), 500);
  }

  async function readDetail(nodeId) {
    const owner = visit;
    const view = owner.view;
    const token = owner.detail = {};
    details.placeholder(true);
    details.paint(() => {});
    if (!nodeId || details.element.hidden || !view) return;
    const fresh = () => visit === owner && owner.detail === token && owner.view === view;
    try {
      const item = await getComparisonDetail(owner.task.id, view.view_revision, nodeId);
      if (!fresh()) return;
      details.setTitle("Item details");
      details.setStatus(STATUS[item.status]);
      details.paint(() => {
        if (item.checksums) details.fact("Current checksums", item.checksums === "agree" ? "Agree" : "Differ");
        for (const side of ["A", "B"]) {
          const value = item[side.toLowerCase()];
          details.fact(side, value?.path ?? (item.status === "unreadable" ? "Unknown" : "Absent"), {filesystem:true, block:true});
          if (!value) continue;
          details.fact("Type", value.kind);
          if (value.evidence) details.fact("Checksum at scan", {
            current:"Current", missing:"Missing", stale:"Stale", adopted:"Adopted · unverified",
          }[value.evidence]);
          if (value.size !== null) details.fact("Size", value.size + (value.size === "1" ? " byte" : " bytes"));
          if (value.modified !== null) details.fact("Modified", modified(value.modified) + " (" + value.modified + " ns)");
          if (value.attributes !== null) details.fact("Attributes", "0x" + value.attributes.toString(16));
        }
      });
    } catch {
      if (fresh()) details.setStatus("Couldn’t read details. Select the item again.");
    }
  }

  async function readWindow(owner, generation, offset, restore = null) {
    const {view, tree} = owner;
    try {
      const anchor = tree.activePlace().nodeId;
      const page = await getComparisonWindow(owner.task.id, view.view_revision, offset, 256, anchor);
      if (visit !== owner || owner.view !== view) return;
      if (!tree.acceptsWindow(generation, page)) {
        tree.finishWindowRequest(generation);
        return;
      }
      owner.page = page;
      if (tree.commitWindow(generation, page) && restore !== null) {
        tree.restoreViewport(restore);
        void readDetail(tree.activePlace().nodeId);
      }
    } catch {
      if (visit !== owner || owner.view !== view || !tree.finishWindowRequest(generation)) return;
      owner.error = "Couldn’t load these items.";
      paint();
    }
  }

  function createRows(owner) {
    return createTree(rows, {
      initialActive:owner.browse.active, viewportRecord:() => owner.browse,
      emptyText:"No items to show.", decorateRow, resized:() => header.refresh(),
      interactionAllowed:() => visit === owner && owner.page !== null && !owner.busy,
      requestIndex: (_index, generation, offset) => readWindow(owner, generation, offset),
      toggle: (id, expanded) => change({collapseNodeId:id, collapsed:!expanded}),
      activeChanged: id => readDetail(id),
      activate(id, event) {
        if (currentRow(id)?.is_container && (!event || event.detail === 2)) navigate(id);
        else if (!event) showDetails(id);
      },
      context(id, event, node) {
        filters.close();
        const available = [{id:"details", label:"Details", run:() => showDetails(id)}];
        if (currentRow(id)?.is_container) available.unshift({id:"open", label:"Open folder", run:() => navigate(id)});
        if (!adopt.hidden && !adopt.disabled && currentRow(id)?.is_container) {
          available.push({id:"adopt", label:"Adopt checksums in folder", run:() => review(id)});
        }
        menu.open(event, node, rows, available, () => visit === owner && node.isConnected && !owner.busy);
      },
    }, 24, list, 24);
  }

  async function review(nodeId) {
    if (adopt.hidden || adopt.disabled) return;
    const owner = visit;
    const {task, browse} = owner;
    const request = task.snapshot.requestId;
    browse.adopting = true;
    browse.adoptionNotice = "Checking recorded checksums…";
    callbacks.renderTasks();
    let preview, closeDialog;
    function finish(message) {
      owner.dismiss = null;
      browse.adopting = false;
      browse.adoptionNotice = message;
      // Suspension can happen inside a render while its old panel is still attached.
      queueMicrotask(callbacks.renderTasks);
    }
    function abandon(message = null) {
      void preview?.dismiss();
      if (visit === owner) finish(message);
    }
    try {
      preview = callbacks.reviewAdoption(task.id, request, nodeId);
      owner.dismiss = () => { closeDialog?.(); abandon(); };
      const result = await preview.promise;
      if (visit !== owner || task.snapshot.requestId !== request) return abandon();
      const options = [["a-to-b", "A → B", result.a_to_b], ["b-to-a", "B → A", result.b_to_a]]
        .filter(([, , count]) => count);
      let selected = options.length === 1 ? options[0] : null;
      const notes = [nodeId === null ? "Entire comparison, including hidden items." : "Entire folder, including hidden items."];
      if (result.disagreements) notes.push(`${result.disagreements.toLocaleString()} conflicting checksums will stay unchanged.`);
      function prompt() {
        return {destructiveOperationCount:selected?.[2] ?? 0, ready:Boolean(selected), notes,
          countDetail:selected?.[1] ?? (options.length ? null : "No matching files"), dismiss:options.length ? "Cancel" : "Close"};
      }
      choices.replaceChildren();
      for (const side of ["a", "b"]) {
        const path = element("div", "nami-execution-confirmation__subject");
        renderFilesystemText(path, side.toUpperCase() + "   " + result[side]);
        choices.append(path);
      }
      if (options.length === 2) for (const option of options) {
        const label = element("label", "nami-execution-confirmation__choice");
        const radio = element("input");
        radio.type = "radio";
        radio.name = "adoption-direction";
        radio.addEventListener("change", () => {
          if (radio.checked) {
            selected = option;
            confirmation.update(prompt());
          }
        });
        label.append(radio, element("span", "", option[1] + " (" + option[2].toLocaleString() + ")"));
        choices.append(label);
      }
      closeDialog = confirmation.show({...prompt(), returnFocus:nodeId === null ? adopt : rows,
        onTurn:() => visit === owner, onCancel:() => abandon(),
        onConfirm:async () => {
          owner.dismiss = null;
          if (visit !== owner || task.snapshot.requestId !== request) return abandon();
          browse.adoptionNotice = "Adopting checksums…";
          paint();
          try {
            const reply = await callbacks.commitAdoption(task.id, request, result.token, selected[0], selected[2]);
            const history = {"recorded":"", partial:" History is incomplete.", "not-recorded":" History is unavailable."};
            finish((reply.refused ? "The ledger changed. Compare again before adopting."
              : `Adopted ${reply.adopted.toLocaleString()}. Skipped ${reply.skipped.toLocaleString()}. The comparison shows the original scan.`)
              + history[reply.recording]);
          } catch {
            void preview.dismiss();
            finish("Adoption outcome unknown. Check Inventory before trying again.");
          }
        },
      });
    } catch {
      abandon("Couldn’t review checksums. Compare again or check Inventory.");
    }
  }

  adopt.addEventListener("click", () => review(null));

  function showDetails(id) {
    detailsState.expanded = true;
    paint();
    void readDetail(id);
  }

  function breadcrumb(name, id) {
    const part = button("", "nami-button nami-button--clear");
    renderFilesystemText(part, name);
    part.addEventListener("click", () => navigate(id));
    return part;
  }

  async function change(patch, location, travel) {
    const owner = visit;
    if (!owner) return;
    if (owner.busy) {
      if (patch?.searchQuery !== undefined) owner.queued = patch;
      return;
    }
    const {view, task} = owner;
    const browse = form(task).browse;
    owner.error = owner.note = null;
    owner.busy = true;
    paint();
    try {
      const next = !patch ? await openComparisonView(task.id) : await updateComparisonView(task.id,
        view.view_revision, {searchQuery:view.search_query, filters:view.filters,
          sortColumn:view.sort_column, sortDirection:view.sort_direction, collapseNodeId:null, collapsed:null,
          ...patch}, location === undefined ? focus(view) : location);
      if (visit !== owner) return;
      if (location !== undefined && focus(next) === location) {
        const previous = focus(view);
        if (travel === "back") browse.back.pop();
        else (browse.back ??= []).push(previous);
        if (travel === "forward") browse.forward.pop();
        else if (travel === "back") (browse.forward ??= []).push(previous);
        else browse.forward = [];
      }
      // New coordinates own new rows and details, even if their read fails.
      const top = patch?.collapseNodeId ? list.scrollTop : patch ? 0 : browse.scrollTop ?? 0;
      clearPage();
      owner.view = next;
      if (!patch) {
        search.field.value = next.search_query;
        search.clear.hidden = !next.search_query;
      }
      if (!view || focus(next) !== focus(view)) {
        crumbs.replaceChildren(breadcrumb("All items", null), ...next.crumbs.map(item => breadcrumb(item.name, item.node_id)));
        crumbs.scrollLeft = crumbs.scrollWidth;
      }
      paint();
      owner.tree = createRows(owner);
      header.refresh();
      const offset = Math.max(0, Math.floor(top / 24) - 8);
      await readWindow(owner, owner.tree.beginWindowRequest(), offset, top);
    } catch {
      if (visit === owner) owner.error = "Couldn’t open this view.";
    } finally {
      if (visit === owner) {
        owner.busy = false;
        paint();
        const queued = owner.queued;
        owner.queued = null;
        if (queued) void change(queued);
      }
    }
  }

  function navigate(id, travel) {
    if (visit?.view && focus(visit.view) !== id) void change({}, id, travel);
  }
  back.addEventListener("click", () => {
    const stack = form(visit.task).browse.back;
    if (stack?.length) navigate(stack.at(-1), "back");
    else callbacks.browseHome(true);
  });
  forward.addEventListener("click", () => navigate(form(visit.task).browse.forward.at(-1), "forward"));
  home.addEventListener("click", () => callbacks.browseHome(true));
  toggle.addEventListener("click", () => {
    if (!detailsState.expanded) showDetails(visit.tree.activePlace().nodeId);
    else { detailsState.expanded = false; paint(); }
  });
  reload.addEventListener("click", () => change());
  rescan.addEventListener("click", () => callbacks.compare(true));
  cancel.addEventListener("click", () => stopAttempt(visit.task)?.recovery?.canCheck
    ? callbacks.onCheckStop(visit.task) : callbacks.onStop(visit.task));
  blocker.addEventListener("click", () => callbacks.selectTask(visit.waiting));
  send.addEventListener("click", () => {
    const owner = visit;
    const {source, target} = form(owner.task).setup;
    owner.note = null;
    callbacks.sendToSync(source.display, target.display, cause => {
      if (owner !== visit) return;
      owner.note = wording(cause);
      paint();
    });
  });

  function render(task, info) {
    if (visit?.task !== task) {
      suspend();
      visit = {task, browse:form(task).browse, view:null, busy:false, info};
      const {source, target} = form(task).setup;
      renderFilesystemText(a, "A   " + source.display);
      renderFilesystemText(b, "B   " + target.display);
      a.title = a.textContent;
      b.title = b.textContent;
    }
    visit.info = info;
    const pending = taskControls(task).state === "pending" && !currentSnapshot(task)?.external_wait;
    if (pending !== visit.pending) {
      visit.pending = pending;
      visit.waiting = null;
      clearTimeout(visit.timer);
      visit.ticket = {};
      if (pending) void observeWait(visit, visit.ticket);
    }
    paint();
    if (sessionReleased(task) && sessionState(task) === "completed" && !visit.view && !visit.busy && !visit.error) void change();
  }
  return {element:root, render, suspend};
}
