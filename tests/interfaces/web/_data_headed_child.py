"""Installed-wheel child for the Data page journey (M2-B3a O5, M2-B3b O5).

The production host runs on the parent's data folder, whose ledger already
holds the locations the parent recorded through the CLI. The page opens Data
from the rail, reads one location's counts, measures its layout at the window's
default and minimum sizes, purges and then forgets the location, confirming each
with a trusted click, and reads what History shows of both. Before them it checks
and backs up both databases; after them it restores the ledger from that backup,
refused first, for an open plan, then done, with what the list, Recents and
History show of it. The parent judges what the child reports.
"""

from __future__ import annotations

import json

from _page_journey import run_page_steps


SCREENSHOTS = ("locations-default", "locations-minimum", "data-default", "purge-confirmation", "data-checked", "data-minimum", "forget-confirmation",
               "history-forgotten", "restore-confirmation", "restore-refused", "data-restored")
# The host's minimum logical window size (host.py).
MINIMUM = (1024, 640)

_HELPERS = r"""
const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const shown = (element) => element instanceof Element && element.checkVisibility();
const text = (element) => shown(element) ? element.textContent : "";
const paths = __PATHS__;
const journey = (window.__dataJourney ??= {});
async function until(predicate, label, polls = 1200) {
  for (let attempt = 0; attempt < polls; attempt += 1) {
    const value = predicate();
    if (value) return value;
    await sleep(25);
  }
  throw new Error(`timed out waiting for ${label}; the page shows: ${document.querySelector(".nami-work-panel")?.innerText}`);
}
const ROW = ".nami-data-table__row:not(.nami-data-table__row--filler)";
const page = () => document.querySelector(".nami-data");
const rows = () => [...(page()?.querySelectorAll(ROW) ?? [])];
function focusedRow(index) {
  const buttons = rows().map((item) => item.querySelector("[data-row-action]"));
  const target = buttons.at(index);
  const body = page().querySelector(".nami-table__body").getBoundingClientRect();
  const rect = target.getBoundingClientRect();
  if (document.activeElement !== target || rect.top < body.top - 1 || rect.bottom > body.bottom + 1
      || buttons.some((button) => button.tabIndex !== (button === target ? 0 : -1) || button.ariaPressed !== "false")) {
    throw new Error(`Location focus or selection at row ${index}`);
  }
}
const cells = (row) => [...row.children].map((cell) => cell.textContent);
const library = () => rows().find((row) => row.children[0].textContent === paths.library) ?? null;
const dataSurface = () => page() ?? document.querySelector("#database-settings");
const action = (kind) => dataSurface().querySelector(`[data-action="${kind}"]`);
const notice = () => text(dataSurface().querySelector(".nami-data__notice"));
const settled = () => rows().length > 0 && rows().every((row) => !row.textContent.includes("…"));
const counts = () => Object.fromEntries([...page().querySelectorAll(".nami-data__counts > div")]
  .map((pair) => [pair.children[0].textContent, pair.children[1].textContent]));
const dialog = (kind) => document.querySelector(`#${kind}-confirmation`);
const asked = (kind) => ({
  open_dialogs: document.querySelectorAll("dialog[open]").length,
  lines: ["subject", "count"].map((part) => text(dialog(kind).querySelector(`#${kind}-confirmation-${part}`))),
  notes: [...dialog(kind).querySelectorAll(`#${kind}-confirmation-notes > p`)].map(text),
  cancel_focused: document.activeElement === dialog(kind).querySelector("[data-cancel-execution]"),
});
const point = (element) => {
  const rect = element.getBoundingClientRect();
  return {x: (rect.left + rect.right) / 2, y: (rect.top + rect.bottom) / 2};
};
// The databases: one group each, Ledger first, and a group's backups.
const groups = () => [...page().querySelectorAll(".nami-data__database")];
const backups = () => groups().map((group) => [...group.querySelectorAll(".nami-data__backup")]);
const databases = () => groups().map((group) => [...group.querySelector(".nami-data__listing").children].map(text));
async function askRestore() {
  const restore = backups()[0].find((item) => item.firstElementChild.title === journey.backup).querySelector("button");
  if (!restore.querySelector(".nami-icon--history") || restore.textContent) throw new Error("Restore icon");
  restore.focus();
  restore.click();
  await until(() => dialog("restore-ledger").open, "the restore confirmation");
  await sleep(400);
  return asked("restore-ledger");
}
const cards = () => [...document.querySelectorAll(".nami-task-rail__row .nami-task-card")];
const setupPanel = () => [...document.querySelectorAll(".nami-setup")].find(shown);
const recentsRead = () => !setupPanel().querySelector(".nami-setup__refresh-recents").disabled;
const recentPairs = () => [...setupPanel().querySelectorAll(".nami-setup__recent-pair")].map(text);
const selector = () => document.querySelector('[role="radiogroup"][aria-label="History and Data"]');
const choose = (id) => selector().querySelector(`[data-action="pane-${id}"]`).click();
const historyPage = () => document.querySelector(".nami-history");
const runRows = () => [...(historyPage()?.querySelectorAll(`.nami-history__list ${ROW}`) ?? [])].filter(shown);
async function historyRuns(first) {
  choose("history");
  await until(() => shown(historyPage()) && runRows()[0]?.children[1]?.textContent === first, `the ${first} run`);
  await sleep(200);
  return runRows().map((row) => cells(row).slice(1));
}
// Whether the element is shown whole inside the viewport.
function inView(element) {
  if (!shown(element)) return false;
  const rect = element.getBoundingClientRect();
  return rect.top >= -0.5 && rect.left >= -0.5 && rect.bottom <= innerHeight + 0.5 && rect.right <= innerWidth + 0.5;
}
const overflows = (element) => element.scrollHeight > element.clientHeight + 1 || element.scrollWidth > element.clientWidth + 1;
// Whether the element is as wide as its text: even a fraction of a pixel less
// shows an ellipsis, which scrollWidth's whole pixels do not tell.
function whole(element) {
  const width = element.getBoundingClientRect().width;
  element.style.flex = "none";
  element.style.maxInlineSize = "none";
  const natural = element.getBoundingClientRect().width;
  element.removeAttribute("style");
  return width > 0 && natural <= width + 0.01;
}
// The page's real layout: only the table body and the file list scroll, and
// every control stays in view whatever they hold.
function layout() {
  const body = page().querySelector(".nami-table__body");
  if (shown(action("check"))) throw new Error("Database controls on Locations");
  const refresh = [...page().querySelectorAll("button")].find((item) => item.ariaLabel === "Refresh");
  const controls = () => Object.fromEntries(Object.entries({refresh, purge: action("purge"), forget: action("forget"),
    counts: page().querySelector(".nami-data__counts"), selector: selector()}).map(([name, item]) => [name, inView(item)]));
  const list = page().querySelector(".nami-data__list").getBoundingClientRect();
  const card = page().querySelector(".nami-data__location").getBoundingClientRect();
  const headings = [...page().querySelectorAll(".nami-history__heading")];
  // Force a short label and enough room for one line even on an unlabelled test disk.
  const volume = rows()[0].children[1];
  const [label, serial] = volume.children;
  const originalLabel = label.textContent;
  volume.style.inlineSize = "14rem";
  label.textContent = "A ";
  const spaced = serial.getBoundingClientRect();
  label.textContent = "A";
  const adjacent = serial.getBoundingClientRect();
  label.textContent = originalLabel;
  volume.style.removeProperty("inline-size");
  const result = {
    separated: spaced.top === adjacent.top && spaced.left > adjacent.left,
    beside: card.left > list.right && card.top === list.top && card.bottom === list.bottom,
    headings: headings.filter((cell) => !overflows(cell)).map(text),
    serials: rows().every((row) => {
      const volume = row.children[1];
      const serial = volume.lastElementChild;
      return /^[0-9A-F]{8}$/.test(text(serial)) && !overflows(volume) && !overflows(serial)
        && volume.textContent === volume.title;
    }),
    viewport: [innerWidth, innerHeight],
    overflows: {document: overflows(document.scrollingElement), panel: overflows(document.querySelector(".nami-work-panel")),
      page: overflows(page()), list: overflows(page().querySelector(".nami-data__list")), place: overflows(page().querySelector(".nami-data__place"))},
    body: {client_height: body.clientHeight, scroll_height: body.scrollHeight, client_width: body.clientWidth,
      scroll_width: body.scrollWidth, rows: rows().length},
    leaves: rows().map((row) => row.querySelector(".nami-data__path-leaf"))
      .map((leaf) => [leaf.textContent, whole(leaf)]),
    lead: rows()[0].querySelector(".nami-data__path-lead").clientWidth,
    controls: controls(),
  };
  // Stress only the layout, preserving the actual selected path for the journey.
  const place = page().querySelector(".nami-data__place");
  const original = place.textContent;
  place.textContent = original.repeat(20);
  result.longPath = place.scrollHeight > place.clientHeight && place.clientHeight > 0
    && action("forget").getBoundingClientRect().bottom <= card.bottom;
  place.textContent = original;
  body.scrollTop = body.scrollHeight;
  result.scrolled = {top: body.scrollTop, controls: controls()};
  body.scrollTop = 0;
  return result;
}
async function openDatabase() {
  choose("database");
  await until(() => backups()[0]?.length > 0, "the backups");
  if (shown(action("purge"))) throw new Error("Location controls on Database");
  const header = page().querySelector(".nami-history__header");
  if (!["prune", "check", "backup"].every(kind => header.contains(action(kind)))
      || page().querySelector(".nami-data__retention") || page().querySelectorAll('[data-action="prune"]').length !== 1
      || !groups().every(group => group.querySelector(".nami-data__database-head details")))
    throw new Error("Database actions and live details");
  return {in_view: inView(page().querySelector(".nami-data__files"))
    && inView(action("check")) && inView(action("backup"))};
}
"""

_STEPS: tuple[tuple[str, str, str | None], ...] = (
    ("enter_locations", r"""
  // The window opens on a new task's Setup; leave it once it is there.
  await until(() => [...document.querySelectorAll(".nami-setup")].some(shown), "the first task's Setup");
  const entrance = document.querySelector(".nami-task-rail__history");
  if (!entrance.querySelector(".nami-icon--database-settings")) throw new Error("History and Data icon");
  entrance.click();
  await until(() => shown(selector()), "the History and Data selector");
  choose("locations");
  await until(settled, "every listed location's counts");
  const field = action("locations-search");
  const total = rows().length;
  if (!inView(field) || field.getBoundingClientRect().right > page().querySelector(".nami-data__refresh").getBoundingClientRect().left)
    throw new Error("Locations search layout");
  field.value = "PATH:" + paths.library.toUpperCase();
  field.dispatchEvent(new Event("input"));
  await until(() => rows().length < total && library() && settled(), "filter by recorded path");
  field.value = "vol:" + library().children[1].lastElementChild.textContent.toLowerCase();
  field.dispatchEvent(new Event("input"));
  await until(() => rows().length === total && settled(), "filter by volume serial");
  action("locations-search-clear").click();
  await until(() => rows().length === total && settled(), "clear location search");
  const body = page().querySelector(".nami-table__body");
  if (rows().at(-1).getBoundingClientRect().top < body.getBoundingClientRect().bottom) {
    throw new Error("the final row must start offscreen");
  }
  const handles = page().querySelectorAll('[role="separator"]');
  if (handles.length !== 5 || !page().classList.contains("nami-card")) throw new Error("Locations frame");
  const widths = () => [...rows()[0].children].map(cell => cell.getBoundingClientRect().width);
  const initial = widths();
  const key = key => handles[1].dispatchEvent(new KeyboardEvent("keydown", {key}));
  key("ArrowRight");
  const resized = widths();
  if (resized.some((width, i) => Math.abs(width - initial[i] - [8, 0, -8, 0, 0, 0][i]) > 0.1)) {
    throw new Error(`Location donor ${initial} -> ${resized}, available ${body.clientWidth}`);
  }
  key("ArrowLeft");
  handles[4].focus();
  return {key: "Tab"};
""", None),
    ("first_row", 'focusedRow(0); return {key: "End"};', None),
    ("last_row", 'focusedRow(-1); return {key: "ArrowUp"};', None),
    ("previous_row", 'focusedRow(-2); return {key: "Home"};', None),
    ("home_row", 'focusedRow(0); return {key: "ArrowDown"};', None),
    ("next_row", 'focusedRow(1); return {key: " "};', None),
    ("select_row", r"""
  if (rows()[1].dataset.selected !== "true") throw new Error("Space did not select the second row");
  return {key: "Tab"};
""", None),
    ("leave_rows", r"""
  if (page().querySelector(".nami-table__body").contains(document.activeElement)) throw new Error("Tab stayed in rows");
  library().querySelector("button").focus();
  return {key: "Enter"};
""", None),
    ("opened", r"""
  const entrance = document.querySelector(".nami-task-rail__history");
  await until(() => text(page().querySelector(".nami-data__place")) === paths.library, "the selected location");
  return {entrance: entrance.innerText.trim(), current: entrance.ariaCurrent, row: cells(library()), counts: counts(),
    listed: rows().length, notice: notice(),
    layout: layout()};
""", "locations-default"),
    ("databases", r"""
  return {...await openDatabase(), files: databases()};
""", "data-default"),
    ("checked", r"""
  action("check").click();
  const running = notice().startsWith("Checking");
  await until(() => databases().every(parts => parts[0]?.includes("Passed check")), "the check's result");
  return {notice: notice(), databases: databases(), running};
""", "data-checked"),
    ("backed_up", r"""
  action("backup").click();
  await until(() => notice().startsWith("Backed up") && backups().every((items) => items.length > 0), "the backup's result");
  journey.backup = backups()[0][0].firstElementChild.title;
  return {notice: notice(), backups: backups().map((items) => items.map(text)), backup: journey.backup};
""", None),
    ("purge_asked", r"""
  choose("locations");
  await until(settled, "locations after backup");
  library().querySelector("button").click();
  action("purge").focus();
  action("purge").click();
  await until(() => dialog("purge")?.open, "the purge confirmation");
  await sleep(400);
  return asked("purge");
""", "purge-confirmation"),
    ("purge_confirm", r"""
  return {click: point(dialog("purge").querySelector("[data-confirm-execution]"))};
""", None),
    ("purged", r"""
  await until(() => notice().startsWith("Purged") && settled() && !dialog("purge").open, "the purge's result");
  await sleep(200);
  return {notice: notice(), counts: counts(), listed: rows().length, purge_offered: !action("purge").disabled,
    focus_on_page: page().contains(document.activeElement)};
""", None),
    ("purge_history", r"""
  return {runs: await historyRuns("Purge")};
""", None),
    ("forget_asked", r"""
  choose("locations");
  await until(settled, "the locations again");
  library().querySelector("button").click();
  await until(() => text(page().querySelector(".nami-data__place")) === paths.library, "the selected location");
  action("forget").click();
  await until(() => dialog("forget")?.open, "the forget confirmation");
  await sleep(400);
  return asked("forget");
""", "forget-confirmation"),
    ("forget_confirm", r"""
  return {click: point(dialog("forget").querySelector("[data-confirm-execution]"))};
""", None),
    ("forgot", r"""
  await until(() => notice().startsWith("Forgot ") && library() === null && settled() && !dialog("forget").open,
    "the forget's result");
  return {notice: notice(), listed: rows().length, place: text(page().querySelector(".nami-data__place")),
    focus_on_page: page().contains(document.activeElement)};
""", None),
    ("forget_history", r"""
  return {runs: await historyRuns("Forget")};
""", "history-forgotten"),
    ("plan_open", r"""
  cards()[0].click();
  await until(() => setupPanel(), "the first task's Setup");
  for (const purpose of ["source", "target"]) {
    const input = setupPanel().querySelector(`#setup-${purpose}-path`);
    input.value = paths[purpose];
    input.dispatchEvent(new Event("input", {bubbles: true}));
    input.dispatchEvent(new Event("blur", {bubbles: true}));
    await until(() => input.dataset.state === "resolved", `the ${purpose} folder`);
  }
  [...setupPanel().querySelectorAll("button")].find((item) => item.textContent === "Create plan").click();
  await until(() => !setupPanel() && /review|no changes|nothing/i.test(text(cards()[0])), "the plan");
  journey.planned = cards()[0].dataset.taskLabel;
  const named = cards()[0].ariaLabel;
  // A second task's Setup stays open through the restore.
  document.querySelector(".nami-task-rail__create").click();
  await until(() => cards().length === 2 && setupPanel() && recentsRead(), "the second task's Setup");
  return {named, pairs: recentPairs()};
""", None),
    ("refusal_asked", r"""
  document.querySelector(".nami-task-rail__history").click();
  await until(() => shown(selector()), "the selector");
  choose("locations");
  await until(settled, "the locations before restore");
  journey.beforeRestore = rows().length;
  choose("database");
  await until(() => backups()[0]?.length === 2, "the backups");
  return await askRestore();
""", "restore-confirmation"),
    ("refusal_confirm", r"""
  return {click: point(dialog("restore-ledger").querySelector("[data-confirm-execution]"))};
""", None),
    ("refused", r"""
  await until(() => notice().startsWith("Ledger not restored."), "the refusal");
  await until(() => !dialog("restore-ledger").open, "the refusal dialog to close");
  return {notice: notice(), listed: journey.beforeRestore, backups: backups()[0].length,
    focus_on_page: page().contains(document.activeElement)};
""", "restore-refused"),
    ("restore_asked", r"""
  cards().find((card) => card.dataset.taskLabel === journey.planned).closest(".nami-task-rail__row")
    .querySelector(".nami-task-rail__close").click();
  await until(() => cards().length === 1, "the plan's close");
  return await askRestore();
""", None),
    ("restore_confirm", r"""
  return {click: point(dialog("restore-ledger").querySelector("[data-confirm-execution]"))};
""", None),
    ("restored", r"""
  await until(() => notice().startsWith("Ledger restored") && backups()[0]?.length === 3, "the restore's result");
  await until(() => !dialog("restore-ledger").open, "the restore dialog to close");
  const restored = {notice: notice(), databases: databases(),
    backups: backups()[0].map((item) => item.firstElementChild.title), focus_on_page: page().contains(document.activeElement)};
  const remove = backups()[1][0].querySelectorAll("button")[1];
  if (!remove.querySelector(".nami-icon--delete") || remove.textContent) throw new Error("Delete icon");
  restored.deleted = backups()[1][0].firstElementChild.title;
  remove.click();
  await until(() => dialog("delete").open, "the delete confirmation");
  restored.asked = asked("delete");
  dialog("delete").querySelector("[data-confirm-execution]").click();
  await until(() => notice().startsWith("Deleted") && backups()[1]?.length === 0, "the refreshed backup list");
  await until(() => !dialog("delete").open, "the delete dialog to close");
  choose("locations");
  await until(() => settled() && library() !== null, "restored locations");
  return {...restored, row: cells(library()), listed: rows().length};
""", "data-restored"),
    ("restore_recents", r"""
  cards()[0].click();
  await until(() => setupPanel() && recentPairs().some((pair) => pair.includes(paths.library)), "the restored pair in Recents");
  return {pairs: recentPairs()};
""", None),
    ("restore_history", r"""
  document.querySelector(".nami-task-rail__history").click();
  return {runs: await historyRuns("Restore")};
""", None),
    ("shrink", r"""
  journey.height = innerHeight;
  return {resize: __MINIMUM__};
""", None),
    ("minimum", r"""
  await until(() => innerHeight < journey.height - 40, "the minimum window");
  choose("locations");
  await until(settled, "the locations again");
  library().querySelector("button").click();
  await until(() => text(page().querySelector(".nami-data__place")) === paths.library, "the selected location");
  await sleep(400);
  return {layout: layout()};
""", "locations-minimum"),
    ("minimum_files", r"""
  const files = await openDatabase();
  const summary = page().querySelector(".nami-data__details > summary");
  summary.focus();
  summary.click();
  await until(() => inView(summary.nextElementSibling), "the folder in the file details");
  const before = {...files, notice: notice(), details: text(summary.parentElement)};
  summary.parentElement.querySelector("button").click();
  await until(() => dialog("delete-temporary").open, "temporary file confirmation");
  before.asked = asked("delete-temporary");
  dialog("delete-temporary").querySelector("[data-confirm-execution]").click();
  await until(() => notice().startsWith("Deleted") && !page().querySelector(".nami-data__temporary"),
    "the refreshed temporary list");
  await until(() => !dialog("delete-temporary").open, "the temporary dialog to close");
  return before;
""", "data-minimum"),
    ("prune_asked", r"""
  await until(() => !action("prune").disabled, "Database prune");
  action("prune").click();
  await until(() => dialog("prune").open, "manual prune review");
  dialog("prune").querySelector("[data-cancel-execution]").click();
  await until(() => !dialog("prune").open, "cancel manual prune");
  document.querySelector(".nami-task-rail__settings").click();
  const settings = document.querySelector("#database-settings");
  const fields = [...settings.querySelectorAll(".nami-data__retention input[name]")];
  await until(() => fields[1]?.value === "365", "saved days");
  settings.scrollIntoView({block: "center"});
  if (settings.querySelectorAll('[data-action="prune"]').length !== 1 || !inView(action("prune")))
    throw new Error("Settings prune");
  const initial = fields.map(field => field.value);
  const edit = value => {
    fields[0].value = value;
    fields[0].dispatchEvent(new Event("input", {bubbles: true}));
  };
  fields[0].focus();
  edit("366");
  const invalid = action("prune").disabled && fields[0].value === "366";
  edit("21");
  fields[0].blur();
  const toggle = action("auto-prune");
  await until(() => !toggle.disabled && !toggle.checked, "automatic pruning off");
  toggle.click();
  await until(() => dialog("prune").open, "the prune confirmation");
  await sleep(300);
  return {initial, invalid, ...asked("prune")};
""", None),
    ("prune_confirm", r"""
  return {click: point(dialog("prune").querySelector("[data-confirm-execution]"))};
""", None),
    ("pruned", r"""
  await until(() => notice().startsWith("Removed") && !dialog("prune").open, "the prune outcome");
  const result = notice();
  const toggle = action("auto-prune");
  const retention = dataSurface().querySelector(".nami-data__retention");
  await until(() => toggle.checked && retention.innerText.includes("Last pruned"), "automatic pruning on");
  const last = retention.innerText;
  const field = retention.querySelector("input[name=all_details_days]");
  field.focus();
  field.value = "20";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  field.blur();
  await until(() => !toggle.checked && retention.innerText.includes("shorter period"), "renewed consent");
  document.querySelector(".nami-task-rail__history").click();
  return {notice: result, last, off: !toggle.checked, run: (await historyRuns("Prune"))[0]};
""", None),
)


def step_script(body: str, paths: dict[str, object]) -> str:
    helpers = _HELPERS.replace("__PATHS__", json.dumps(paths))
    body = body.replace("__MINIMUM__", json.dumps(list(MINIMUM)))
    return ("(async () => {" + helpers + "\ntry {" + body
            + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")


if __name__ == "__main__":
    raise SystemExit(run_page_steps(_STEPS, step_script))
