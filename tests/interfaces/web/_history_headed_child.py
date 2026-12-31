"""Installed-wheel child for the History journey (M2-B6 O3).

The production host runs on the parent's data folder, which already holds
inventory runs the parent recorded through the CLI. The page syncs a folder
pair through Setup, Create plan and Execute, opens History, measures its layout
at the window's default and minimum sizes, opens the sync run and presses Open
in Setup with a trusted double click, then returns to History. Last it starts
the synced task's edited Setup, which replaces that task, and opens the sync run
again through the new task's Previous run (M2-B9b), returns with Back to task and
opens the run from the rail and the list. The page reads tasks and
Setup through the bridge; the parent judges what the child reports.
"""

from __future__ import annotations

import json

from _page_journey import run_page_steps


SCREENSHOTS = ("list-minimum", "detail-minimum", "setup-opened", "note-editing", "note-saved", "previous-run", "back-to-runs")
NOTE = "Folders from the Sync run started {started}. Settings are the current defaults, not that run's."
# The host's minimum logical window size (host.py).
MINIMUM = (1024, 640)

_HELPERS = r"""
const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const shown = (element) => element instanceof Element && element.checkVisibility();
const text = (element) => shown(element) ? element.textContent : "";
const paths = __PATHS__;
const journey = (window.__historyJourney ??= {});
const bridge = () => import("./bridge.js");
const setup = () => [...document.querySelectorAll(".nami-setup")].find(shown) ?? null;
function form() {
  const root = setup();
  const input = (purpose) => root?.querySelector(`#setup-${purpose}-path`) ?? null;
  const location = (purpose) => ({value: input(purpose)?.value ?? null, state: input(purpose)?.dataset.state ?? null});
  const checked = (key) => root?.querySelector(`[data-option="${key}"]`)?.checked ?? null;
  const status = root?.querySelector(".nami-setup__action-status") ?? null;
  return {
    visible: root !== null,
    mode: document.querySelector('#title-selector [aria-label="Task type"] [aria-checked="true"]')?.dataset.action.slice(5) ?? null,
    source: location("source"),
    target: location("target"),
    options: {
      filters: [...(root?.querySelectorAll(".nami-setup__filter-list span") ?? [])].map((item) => item.textContent),
      deletion_policy: checked("deletion_policy") ? "additive" : "trash",
      trash_on_update: checked("trash_on_update"),
      preservation: {preserve_ads: checked("preserve_ads"), preserve_created: checked("preserve_created"),
        preserve_acl: checked("preserve_acl")},
      propagate_source_casing: checked("propagate_source_casing"),
      verify_after_execute: checked("verify_after_execute"),
    },
    status: [...(status?.children ?? [])].filter((item) => shown(item) && item.textContent !== "").map((item) => item.textContent),
    heading_focused: document.activeElement !== null && document.activeElement === root?.querySelector("h2"),
  };
}
async function until(predicate, label, polls = 2400) {
  for (let attempt = 0; attempt < polls; attempt += 1) {
    const value = predicate();
    if (value) return value;
    await sleep(25);
  }
  throw new Error(`timed out waiting for ${label}`);
}
async function setPath(purpose, value) {
  const input = setup().querySelector(`#setup-${purpose}-path`);
  input.focus();
  input.value = value;
  input.dispatchEvent(new Event("input", {bubbles: true}));
  input.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}));
  await until(() => input.dataset.state === "resolved", `${purpose} admission`);
}
const page = () => document.querySelector(".nami-history");
const detail = () => page()?.querySelector(".nami-history__detail") ?? null;
const list = () => page()?.querySelector(".nami-history__list") ?? null;
const button = (label) => [...(page()?.querySelectorAll("button") ?? [])]
  .find((item) => shown(item) && (item.textContent === label || item.ariaLabel === label)) ?? null;
const ROW = ".nami-data-table__row:not(.nami-data-table__row--filler)";
const runRows = () => [...(list()?.querySelectorAll(ROW) ?? [])].filter(shown);
const syncRow = () => runRows().find((row) => row.children[1]?.textContent === "Sync"
  && row.children[3].textContent.includes(paths.source)) ?? null;
const itemRows = () => [...(detail()?.querySelectorAll(ROW) ?? [])].filter(shown);
const inDetail = () => shown(detail()) && text(detail().querySelector(".nami-history__summary-heading")) === "Sync run"
  && itemRows().length > 0 && text(detail().querySelector(".nami-history__position")) !== "";
const card = () => document.querySelector('.nami-task-rail__items .nami-task-card[data-task-label="Task 1"]');
const action = (name) => {
  const value = document.querySelector(`.nami-plan-review [data-action="${name}"]`);
  return shown(value) && !value.disabled ? value : null;
};
const point = (element) => {
  const rect = element.getBoundingClientRect();
  return {x: (rect.left + rect.right) / 2, y: (rect.top + rect.bottom) / 2};
};
// Whether the element is shown whole inside the viewport.
function inView(element) {
  if (!shown(element)) return false;
  const rect = element.getBoundingClientRect();
  return rect.top >= -0.5 && rect.left >= -0.5 && rect.bottom <= innerHeight + 0.5 && rect.right <= innerWidth + 0.5;
}
const overflows = (element) => element.scrollHeight > element.clientHeight + 1 || element.scrollWidth > element.clientWidth + 1;
// The page's real layout: nothing outside a table body scrolls; the shown
// table's body does, under the header, the detail bar and the pager.
function layout() {
  const view = shown(detail()) ? detail() : list();
  const body = view.querySelector(".nami-table__body");
  const pager = view.querySelector(".nami-history__pager");
  const header = page().querySelector(".nami-history__header");
  const scroller = document.scrollingElement;
  const facts = () => ({
    document_scroll: [scroller.scrollTop, scroller.scrollLeft],
    header_in_view: inView(header),
    bar_in_view: view === detail() ? inView(view.querySelector(".nami-history__detail-bar")) : null,
    open_setup_in_view: view === detail() ? inView(button("Open in Setup")) : null,
    pager_in_view: inView(pager),
  });
  const before = facts();
  const result = {
    view: view === detail() ? "detail" : "list",
    viewport: [innerWidth, innerHeight],
    document_overflows: overflows(scroller),
    panel_overflows: overflows(document.querySelector(".nami-work-panel")),
    page_overflows: overflows(page()),
    body: {
      overflow_y: getComputedStyle(body).overflowY, rows: body.querySelectorAll(ROW).length,
      client_height: body.clientHeight, scroll_height: body.scrollHeight,
      bottom: body.getBoundingClientRect().bottom, pager_top: pager.getBoundingClientRect().top,
    },
    summary: view === detail() ? (() => {
      const card = view.querySelector(".nami-history__summary");
      return {client_height: card.clientHeight, scroll_height: card.scrollHeight};
    })() : null,
    before,
    scrolled: null,
  };
  // A table that overflows scrolls inside its body: the rest stays put.
  if (result.body.scroll_height > result.body.client_height + 1) {
    body.scrollTop = body.scrollHeight;
    result.scrolled = {body_scroll_top: body.scrollTop, ...facts()};
    body.scrollTop = 0;
  }
  return result;
}
"""

_STEPS: tuple[tuple[str, str, str | None], ...] = (
    ("sync", r"""
  await until(() => form().visible && form().mode === "sync-plan" && form().options.verify_after_execute !== null,
    "an editable Sync Setup");
  const defaults = form().options;
  await setPath("source", paths.source);
  await setPath("target", paths.target);
  const create = await until(() => {
    const value = [...setup().querySelectorAll(".nami-setup__actions .nami-button--primary")].find(shown);
    return value instanceof HTMLButtonElement && !value.disabled ? value : null;
  }, "Create plan");
  create.click();
  const execute = await until(() => {
    const value = [...document.querySelectorAll('.nami-plan-review [data-action="execute"]')].find(shown);
    return value instanceof HTMLButtonElement && !value.disabled ? value : null;
  }, "Execute");
  execute.click();
  const {listTasks} = await bridge();
  let done = null;
  for (let attempt = 0; attempt < 480 && done === null; attempt += 1) {
    if (document.querySelector("#execution-confirmation")?.open) throw new Error("a copy-only plan asked for confirmation");
    done = (await listTasks()).tasks.find((task) => task.session_kind === "sync-execution"
      && task.session_state !== "active") ?? null;
    if (done === null) await sleep(250);
  }
  if (done === null) throw new Error("the sync did not end");
  return {defaults, execution: done.session_state};
""", None),
    ("list_default", r"""
  document.querySelector(".nami-task-rail__history").click();
  await until(() => shown(list()) && runRows().length > 0, "the run list");
  // History records the run's end in its own window; Refresh reads again.
  for (let attempt = 0; syncRow() === null; attempt += 1) {
    if (attempt === 40) throw new Error("History lists no sync run");
    await sleep(250);
    button("Refresh").click();
    await sleep(250);
  }
  await sleep(200);
  const handles = list().querySelectorAll('[role="separator"]');
  if (handles.length !== 4 || !page().classList.contains("nami-card")) throw new Error("History frame");
  const widths = () => [...runRows()[0].children].map(cell => cell.getBoundingClientRect().width);
  for (const [index, delta] of [[0, [-16, 0, 0, 16, 0]], [3, [0, 0, 0, 16, -16]]]) {
    const initial = widths();
    handles[index].dispatchEvent(new PointerEvent("pointerdown", {clientX: 100}));
    window.dispatchEvent(new PointerEvent("pointermove", {clientX: index ? 116 : 84}));
    if (widths().some((width, i) => Math.abs(width - initial[i] - delta[i]) > 0.1)) throw new Error("Folders donor");
    window.dispatchEvent(new PointerEvent("pointermove", {clientX: index ? -5000 : 5000}));
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    if (Math.abs(widths()[3] - 10 * rem) > 0.1) throw new Error("Folders minimum");
    window.dispatchEvent(new PointerEvent("pointermove", {clientX: 100}));
    window.dispatchEvent(new PointerEvent("pointerup"));
  }
  return {layout: layout(), activities: runRows().map((row) => row.children[1].textContent)};
""", None),
    ("detail_default", r"""
  syncRow().querySelector(".nami-history__open").click();
  await until(inDetail, "the sync run's detail");
  await sleep(200);
  return {layout: layout(), folders: [...detail().querySelectorAll(".nami-history__folder")].map((item) => item.textContent),
    times: text(detail().querySelector(".nami-history__times"))};
""", None),
    ("shrink", r"""
  journey.height = innerHeight;
  return {resize: __MINIMUM__};
""", None),
    ("detail_minimum", r"""
  await until(() => innerHeight < journey.height - 40, "the minimum window");
  await sleep(400);
  return {layout: layout()};
""", "detail-minimum"),
    ("list_minimum", r"""
  button("Back to runs").click();
  await until(() => shown(list()) && syncRow() !== null, "the run list again");
  await sleep(200);
  const field = page().querySelector(".nami-calendar__field");
  const calendar = page().querySelector(".nami-calendar__popup");
  if (!inView(field) || text(field) !== "All dates") throw new Error("History date filter");
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
  if (field.offsetWidth >= 15 * rem) throw new Error("History date field still full width");
  const caption = field.firstElementChild;
  const height = field.offsetHeight;
  caption.textContent = "2026-12-28 – 2026-12-29";
  if (!inView(field) || field.offsetHeight !== height || caption.scrollWidth > caption.clientWidth
      || field.scrollWidth > field.clientWidth) throw new Error("History date range clipped");
  caption.textContent = "All dates";
  const filters = page().querySelector(".nami-filter-menu__trigger");
  filters.click();
  const choice = (kind) => page().querySelector(`[data-filter="${kind}"]`);
  const inventory = choice("inventory");
  if (!inView(inventory) || inventory.children[1].scrollWidth > inventory.children[1].clientWidth)
    throw new Error("Inventory scan label clipped");
  choice("sync").click();
  inventory.click();
  await until(() => syncRow() !== null && inventory.ariaChecked === "true", "multiple activities");
  choice("all").click();
  filters.click();
  await until(() => syncRow() !== null, "all activities");
  field.click();
  if (!inView(calendar) || !inView(button("Apply")) || !inView(button("Until")))
    throw new Error("History date picker at minimum size");
  const today = () => calendar.querySelector('[aria-current="date"]');
  today().click();
  if (!button("Apply").disabled) throw new Error("unfinished History range");
  today().click();
  button("Apply").click();
  await until(() => syncRow() !== null, "today's runs");
  if (document.activeElement !== field || !/^\d{4}-\d{2}-\d{2}$/.test(text(field))) throw new Error("History day selection");
  field.click();
  button("Until").click();
  button("Cancel").click();
  if (text(field).startsWith("Until")) throw new Error("History date cancellation");
  field.click();
  button("From").click();
  button("Apply").click();
  await until(() => syncRow() !== null, "runs since today");
  if (!text(field).startsWith("From ")) throw new Error("History open start");
  field.click();
  button("Clear").click();
  button("Apply").click();
  await until(() => syncRow() !== null, "all dates");
  if (text(field) !== "All dates") throw new Error("History date reset");
  return {layout: layout()};
""", "list-minimum"),
    ("open_point", r"""
  syncRow().querySelector(".nami-history__open").click();
  await until(inDetail, "the sync run's detail again");
  const {listTasks} = await bridge();
  journey.before = (await listTasks()).tasks.map((task) => task.task_id);
  journey.started = text(detail().querySelector(".nami-history__times"));
  return {double: point(button("Open in Setup"))};
""", None),
    ("opened", r"""
  await until(() => !shown(page()) && form().visible && form().source.state === "resolved"
    && form().target.state === "resolved", "the new task's Setup");
  const opened = form();
  // A second task would have been created by now; read the list again after a pause.
  await sleep(1500);
  const {listTasks, readSetup} = await bridge();
  const after = (await listTasks()).tasks.map((task) => task.task_id);
  const added = after.filter((id) => !journey.before.includes(id));
  const setups = [];
  for (const id of added) setups.push((await readSetup(id)).snapshot.setup_state);
  return {form: opened, later: form(), added: added.length, setups, started: journey.started};
""", "setup-opened"),
    ("returned", r"""
  document.querySelector(".nami-task-rail__history").click();
  await until(inDetail, "History's open run on return");
  return {times: text(detail().querySelector(".nami-history__times"))};
""", None),
    # A note is written at the minimum window, with the field's real editing.
    ("note_editing", r"""
  const add = await until(() => button("Add note"), "Add note");
  add.focus();
  add.click();
  const input = document.activeElement;
  if (input.ariaLabel !== "Note") throw new Error("the note's field did not take focus");
  // A single-line field takes pasted lines as one line, as a preset's name does.
  document.execCommand("insertText", false, "before\r\nthe move");
  const pasted = input.value;
  input.select();
  document.execCommand("insertText", false, "before move 🌊");
  input.setSelectionRange(7, 7);
  document.execCommand("insertText", false, "the ");
  const note = detail().querySelector(".nami-history__note");
  return {pasted, value: input.value, caret: [input.selectionStart, input.selectionEnd], same: document.activeElement === input,
    count: text(note.querySelector(".nami-history__note-count")),
    in_view: [input, button("Save note"), button("Cancel"), note].every(inView), layout: layout()};
""", "note-editing"),
    ("note_saved", r"""
  const enter = {key: "Enter", bubbles: true, cancelable: true};
  document.activeElement.dispatchEvent(new KeyboardEvent("keydown", enter));
  const shownNote = () => text(detail().querySelector(".nami-history__note-text"));
  await until(() => shownNote().startsWith("Note:"), "the saved note");
  const saved = shownNote();
  const focused = document.activeElement === button("Edit note");
  button("Refresh").click();
  await until(() => inDetail() && shownNote() !== "", "the note read again");
  return {saved, focused, read: shownNote()};
""", "note-saved"),
    ("pruned", r"""
  button("Back to runs").click();
  await until(() => runRows().filter(row => row.children[1].textContent === "Sync").length === 2, "both sync runs");
  runRows().filter(row => row.children[1].textContent === "Sync").at(-1).querySelector("button").click();
  const empty = () => text(detail().querySelector(":scope > .nami-history__message"));
  await until(() => empty() === "Items pruned.", "the pruned run");
  return {holds: text(detail().querySelector(".nami-history__holds")), empty: empty(),
    counts: text(detail().querySelector(".nami-history__counts"))};
""", None),
    # The synced task is replaced through Edit setup; the new task links to its run.
    ("replaced", r"""
  card().click();
  const edit = await until(() => action("edit-setup"), "Edit setup on the synced task");
  const {listTasks} = await bridge();
  const old = (await listTasks()).tasks.find((task) => task.session_kind === "sync-execution");
  const before = action("previous-run") !== null;
  edit.click();
  const create = await until(() => [...document.querySelectorAll(".nami-setup__actions button")].find((value) => shown(value)
    && value.textContent === "Create plan" && !value.disabled && form().source.state === "resolved"
    && form().target.state === "resolved") ?? null, "the draft ready to start");
  create.click();
  const link = await until(() => action("edit-setup") && action("previous-run"), "the new task's plan and Previous run");
  await sleep(200);
  const tasks = (await listTasks()).tasks;
  const task = tasks.find((value) => value.predecessor !== null);
  const toggle = document.querySelector(".nami-plan-review .nami-plan-review__details-toggle");
  const [box, other] = [link, toggle].map((value) => value.getBoundingClientRect());
  link.focus();
  return {
    before, label: link.textContent, name: link.ariaLabel, focused: document.activeElement === link, tab: link.tabIndex,
    in_view: inView(link), unclipped: link.scrollWidth <= link.clientWidth,
    beside_details: box.top === other.top && box.height === other.height && box.right <= other.left,
    old_gone: !tasks.some((value) => value.task_id === old.task_id), predecessor: task.predecessor.task_id === old.task_id,
    run_known: typeof task.predecessor.run_token === "string", kept: task.predecessor.kept,
  };
""", "previous-run"),
    ("previous_run_open", r"""
  if (document.activeElement !== action("previous-run")) throw new Error("Previous run lost the focus");
  return {key: "Enter"};
""", None),
    ("previous_run", r"""
  await until(inDetail, "the replaced task's run");
  const opened = {focus_on_back: document.activeElement === button("Back to task") && button("Back to runs") === null, times: text(detail().querySelector(".nami-history__times")), task_shown: action("previous-run") !== null,
    folders: [...detail().querySelectorAll(".nami-history__folder")].map((item) => item.textContent)};
  journey.linked = opened;
  return {key: "Enter"};
""", None),
    # Back to task returns to the link; entered from the rail, the same run goes back to the runs.
    ("previous_run_back", r"""
  await until(() => !shown(page()) && action("previous-run"), "the task again");
  const returned = card().ariaCurrent === "page" && document.activeElement === action("previous-run");
  document.querySelector(".nami-task-rail__history").click();
  await until(inDetail, "the same run from the rail");
  const rail = [text(detail().querySelector(".nami-history__times")), button("Back to runs") !== null, button("Back to task")];
  button("Back to runs").click();
  await until(() => shown(list()) && syncRow() !== null, "the run list");
  syncRow().querySelector(".nami-history__open").click();
  await until(inDetail, "the run from the list");
  return {...journey.linked, returned, rail, listed: button("Back to runs") !== null && button("Back to task") === null};
""", "back-to-runs"),
)


def step_script(body: str, paths: dict[str, str]) -> str:
    helpers = _HELPERS.replace("__PATHS__", json.dumps(paths))
    body = body.replace("__MINIMUM__", json.dumps(list(MINIMUM)))
    return ("(async () => {" + helpers + "\ntry {" + body
            + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")


if __name__ == "__main__":
    raise SystemExit(run_page_steps(_STEPS, step_script))
