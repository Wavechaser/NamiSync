"""Installed-wheel child for the History journey (M2-B6 O3).

The production host runs on the parent's data folder, which already holds
inventory runs the parent recorded through the CLI. The page syncs a folder
pair through Setup, Create plan and Execute, opens History, measures its layout
at the window's default and minimum sizes, opens the sync run and presses Open
in Setup with a trusted double click, then returns to History. The page reads
tasks and Setup through the bridge; the parent judges what the child reports.
"""

from __future__ import annotations

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

from _headed_cdp import decode_png
from _headed_evidence import EvidencePaths
from _page_journey import PageCdp, PageRecorder


SCREENSHOTS = ("list-minimum", "detail-minimum", "setup-opened")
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
    mode: root?.querySelector('.nami-setup__mode [aria-checked="true"]')?.dataset.value ?? null,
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
  .find((item) => shown(item) && item.textContent === label) ?? null;
const ROW = ".nami-data-table__row:not(.nami-data-table__row--filler)";
const runRows = () => [...(list()?.querySelectorAll(ROW) ?? [])].filter(shown);
const syncRow = () => runRows().find((row) => row.children[1]?.textContent === "Sync") ?? null;
const itemRows = () => [...(detail()?.querySelectorAll(ROW) ?? [])].filter(shown);
const inDetail = () => shown(detail()) && text(detail().querySelector(".nami-history__summary-heading")) === "Sync run"
  && itemRows().length > 0 && text(detail().querySelector(".nami-history__position")) !== "";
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
)


def step_script(body: str, paths: dict[str, str]) -> str:
    helpers = _HELPERS.replace("__PATHS__", json.dumps(paths))
    body = body.replace("__MINIMUM__", json.dumps(list(MINIMUM)))
    return ("(async () => {" + helpers + "\ntry {" + body
            + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")


class _Recorder(PageRecorder):
    def fail(self, stage: str, reason: str, detail: str = "") -> None:
        self.failure({"failure": {"stage": stage, "type": reason, "detail": detail[:2000]}})


def _drive(window: object, paths: dict[str, str], recorder: _Recorder,
           retained: list[object], screenshots: Path) -> None:

    def fail(error: BaseException, _task: object | None, step: str, _method: str) -> None:
        recorder.fail(step, type(error).__name__, str(error))

    cdp = PageCdp(window, retained, recorder, fail)
    report: dict[str, object] = {"screenshots": {}, "window": []}

    def run(index: int) -> None:
        if index == len(_STEPS):
            recorder.complete(report)
            return
        name, body, capture = _STEPS[index]

        def received(value: object) -> None:
            if type(value) is not dict or "error" in value:
                detail = value.get("error") if type(value) is dict else repr(value)
                recorder.fail(name, "PageStepFailed", str(detail))
                return
            if "double" in value:
                click(value["double"], 2, lambda: run(index + 1), name)
                return
            if "resize" in value:
                resize(value["resize"])
                run(index + 1)
                return
            report[name] = value
            if capture is None:
                run(index + 1)
                return
            target = screenshots / f"{capture}.png"
            cdp.capture(target, lambda: captured(target), name + "-capture")

        def captured(target: Path) -> None:
            report["screenshots"][capture] = list(decode_png(target))
            run(index + 1)

        cdp.evaluate(step_script(body, paths), received, name)

    def resize(size: object) -> None:
        # On the UI thread: CDP completions arrive there (NativeCdp).
        native = window.native
        scale = native.DeviceDpi / 96
        native.Width = int(size[0] * scale)
        native.Height = int(size[1] * scale)
        report["window"].append({"requested": list(size), "scale": scale,
                                 "outer": [int(native.Width), int(native.Height)]})

    def click(point: object, count: int, then: object, step: str) -> None:
        if type(point) is not dict or set(point) != {"x", "y"}:
            raise RuntimeError(f"history {step} target is unavailable")
        events = []
        for number in range(1, count + 1):
            events.append({"type": "mousePressed", "button": "left", "buttons": 1, "clickCount": number, **point})
            events.append({"type": "mouseReleased", "button": "left", "buttons": 0, "clickCount": number, **point})

        def send(position: int) -> None:
            if position == len(events):
                then()
                return
            cdp.call("Input.dispatchMouseEvent", events[position], lambda _v: send(position + 1), f"{step}-{position}")

        send(0)

    run(0)


def _run(arguments: argparse.Namespace, recorder: _Recorder) -> int:
    from namisync.interfaces.web import host
    from namisync.interfaces.web.host import DesktopInstanceIdentity
    from namisync.interfaces.web.paths import AppPaths

    paths = json.loads(arguments.paths)
    retained: list[object] = []
    with ExitStack() as stack:
        stack.enter_context(recorder.attach(
            host, retained, lambda window: _drive(window, paths, recorder, retained, arguments.screenshot_dir),
        ))
        code = host.run_desktop(
            AppPaths.from_root(arguments.data_dir),
            DesktopInstanceIdentity(arguments.mutex, arguments.title),
            startup_error=lambda _message: recorder.fail("startup", "DesktopStartupError"),
        )
    recorder.finish(code, True)
    return code


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--screenshot-dir", required=True, type=Path)
    parser.add_argument("--paths", required=True)
    parser.add_argument("--mutex", required=True)
    parser.add_argument("--title", required=True)
    arguments = parser.parse_args()
    recorder = _Recorder(EvidencePaths(arguments.evidence_dir.resolve()))
    try:
        return _run(arguments, recorder)
    except BaseException as error:
        recorder.fail("child", type(error).__name__, str(error))
        recorder.finish(1, False)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
