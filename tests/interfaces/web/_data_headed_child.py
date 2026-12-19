"""Installed-wheel child for the Data page journey (M2-B3a O5).

The production host runs on the parent's data folder, whose ledger already
holds the locations the parent recorded through the CLI. The page opens Data
from the rail, reads one location's counts, measures its layout at the window's
default and minimum sizes, purges and then forgets the location, confirming each
with a trusted click, and reads what History shows of both. The parent judges
what the child reports.
"""

from __future__ import annotations

import json

from _page_journey import run_page_steps


SCREENSHOTS = ("data-default", "purge-confirmation", "data-minimum", "forget-confirmation", "history-forgotten")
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
const cells = (row) => [...row.children].map((cell) => cell.textContent);
const library = () => rows().find((row) => row.children[0].textContent === paths.library) ?? null;
const action = (kind) => page().querySelector(`[data-action="${kind}"]`);
const notice = () => text(page().querySelector(".nami-data__notice"));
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
  const files = page().querySelector(".nami-data__files");
  const refresh = [...page().querySelectorAll("button")].find((item) => item.textContent === "Refresh");
  const controls = () => Object.fromEntries(Object.entries({refresh, purge: action("purge"), forget: action("forget"),
    counts: page().querySelector(".nami-data__counts"), selector: selector()}).map(([name, item]) => [name, inView(item)]));
  const result = {
    viewport: [innerWidth, innerHeight],
    overflows: {document: overflows(document.scrollingElement), panel: overflows(document.querySelector(".nami-work-panel")),
      page: overflows(page()), place: overflows(page().querySelector(".nami-data__place"))},
    body: {client_height: body.clientHeight, scroll_height: body.scrollHeight, client_width: body.clientWidth,
      scroll_width: body.scrollWidth, rows: rows().length},
    leaves: rows().map((row) => row.querySelector(".nami-data__path-leaf"))
      .map((leaf) => [leaf.textContent, whole(leaf)]),
    lead: rows()[0].querySelector(".nami-data__path-lead").clientWidth,
    files: {client_height: files.clientHeight, scroll_height: files.scrollHeight, in_view: inView(files)},
    controls: controls(),
  };
  body.scrollTop = body.scrollHeight;
  result.scrolled = {top: body.scrollTop, controls: controls()};
  body.scrollTop = 0;
  return result;
}
"""

_STEPS: tuple[tuple[str, str, str | None], ...] = (
    ("opened", r"""
  // The window opens on a new task's Setup; leave it once it is there.
  await until(() => [...document.querySelectorAll(".nami-setup")].some(shown), "the first task's Setup");
  const entrance = document.querySelector(".nami-task-rail__history");
  entrance.click();
  await until(() => shown(selector()), "the History and Data selector");
  choose("data");
  await until(settled, "every listed location's counts");
  await until(() => page().querySelectorAll(".nami-data__file-groups li").length > 0, "the files beside the databases");
  const row = library();
  if (row === null) throw new Error("the list lacks the library");
  row.querySelector("button").click();
  await until(() => text(page().querySelector(".nami-data__place")) === paths.library, "the selected location");
  return {entrance: entrance.innerText.trim(), current: entrance.ariaCurrent, row: cells(library()), counts: counts(),
    listed: rows().length, notice: notice(),
    files: [...page().querySelectorAll(".nami-data__file-groups > *")].map(text), layout: layout()};
""", "data-default"),
    ("purge_asked", r"""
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
    ("shrink", r"""
  journey.height = innerHeight;
  return {resize: __MINIMUM__};
""", None),
    ("minimum", r"""
  await until(() => innerHeight < journey.height - 40, "the minimum window");
  choose("data");
  await until(settled, "the locations again");
  await until(() => page().querySelectorAll(".nami-data__file-groups li").length > 0, "the files again");
  library().querySelector("button").click();
  await until(() => text(page().querySelector(".nami-data__place")) === paths.library, "the selected location");
  await sleep(400);
  return {notice: notice(), layout: layout()};
""", "data-minimum"),
    ("forget_asked", r"""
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
)


def step_script(body: str, paths: dict[str, object]) -> str:
    helpers = _HELPERS.replace("__PATHS__", json.dumps(paths))
    body = body.replace("__MINIMUM__", json.dumps(list(MINIMUM)))
    return ("(async () => {" + helpers + "\ntry {" + body
            + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")


if __name__ == "__main__":
    raise SystemExit(run_page_steps(_STEPS, step_script))
