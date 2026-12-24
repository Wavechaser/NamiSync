"""Installed-wheel child for the rail's Pause all and Resume all journey.

With --commitment it runs another: an execution queued behind the same held
scan is held by Pause all and canceled, and its edited Setup replaces the task
(M2-B9d).

With --burst twelve queued scans are canceled together, the host refuses the
first releases as busy and holds another one (M2-B10c).

With --stop-all the rail's Stop all is left once and confirmed once, over scans
and three executions, one of them stopped inside its copy (M2-B10c).

With --close-finished the rail's Close finished tasks closes scans that finished; the
host keeps one of them the first time (M2-B10d).
"""

from __future__ import annotations

import argparse
import json
import re
import threading
import time
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from _headed_cdp import decode_png
from _headed_evidence import EvidencePaths
from _page_journey import PageCdp, PageRecorder, StepRecorder, drive_page_steps
from _startup_test_support import headed_command_extension


_FOLDERS = ("first", "second", "third")
_BYTES = b"NamiSync rail bulk control fixture\r\n"
_HELD_NOTICE = "Held 2; 1 cannot pause and keeps running."
_RESUMED_NOTICE = "Resumed 2."
_COMPLETED_TITLE = "Inventory scan completed"
_HELD_TITLE = "Paused, not started"
# A bounded page wait: 40 seconds at 25 ms per poll.
_POLLS = 1600


class _Queue:
    """Same-volume scans: the first runs behind a gate, the others queue behind it.

    With a target, the first folder is planned to it before any scan starts.
    """

    def __init__(self, source: Path, folders: tuple[str, ...] = _FOLDERS, target: Path | None = None) -> None:
        self.source = source
        self.folders = folders
        self.target = target
        self.lock = threading.Lock()
        self.entered = threading.Event()
        self.release = threading.Event()
        self.scanner_calls = 0
        self.sessions: list[dict[str, str]] = []
        self.controls: list[dict[str, object]] = []

    def bind(self, registry: object) -> None:
        from namisync.workflows import LocationCandidate

        self.source.mkdir(parents=True, exist_ok=True)
        if any(self.source.iterdir()):
            raise RuntimeError("rail bulk fixture root must start empty")
        runtime = registry._lifecycle._runtime
        original = runtime._inventory_deps

        def gated_scan(*args: object, **kwargs: object) -> object:
            with self.lock:
                self.scanner_calls += 1
                first = self.scanner_calls == 1
            if first:
                self.entered.set()
                if not self.release.wait(90):
                    raise RuntimeError("rail bulk scan gate timed out")
            return original.scanner(*args, **kwargs)

        runtime._inventory_deps = replace(original, scanner=gated_scan)
        control_all = registry.control_all_tasks

        def observed_control_all(action: str) -> object:
            try:
                result = control_all(action)
            except BaseException as error:
                with self.lock:
                    self.controls.append({"action": action, "error": type(error).__name__})
                raise
            with self.lock:
                self.controls.append({"action": action, "result": {
                    name: getattr(result, name) for name in type(result).__slots__}})
            return result

        registry.control_all_tasks = observed_control_all
        for name in self.folders:
            (self.source / name).mkdir()
            (self.source / name / "item.txt").write_bytes(_BYTES)
        if self.target is not None:
            self._plan(registry, self.folders[0], self.target, 1)
        for index, name in enumerate(self.folders):
            folder = self.source / name
            shell = registry.create_task_shell(f"{index + 1:032x}")
            started = registry.start_setup_inventory(
                shell.task_id, LocationCandidate.literal(str(folder)),
                command_id=f"{index + 101:032x}", wire_intent=("headed-rail-bulk", str(folder)),
            )
            with self.lock:
                self.sessions.append({"task_id": started.task_id, "session_id": started.session_id})
            if index == 0 and not self.entered.wait(10):
                self.release.set()
                raise RuntimeError("first rail bulk scan did not enter")

    def _plan(self, registry: object, folder: str, target: Path, number: int) -> None:
        from namisync.workflows import LocationCandidate
        from namisync.workflows.views import PreservationSettingsView, SetupOptionsView

        shell = registry.create_task_shell(f"{number + 200:032x}")
        started = registry.start_setup_plan(
            shell.task_id, LocationCandidate.literal(str(self.source / folder)),
            LocationCandidate.literal(str(target)),
            SetupOptionsView((), "trash", True, PreservationSettingsView(False, True, False), False, False),
            command_id=f"{number + 300:032x}", wire_intent=("headed-commitment", str(target)),
        )
        deadline = time.monotonic() + 30
        while registry._lifecycle._dispatcher.get(started.session_id).result is None:
            if time.monotonic() > deadline:
                raise RuntimeError("the plan to commit did not settle")
            time.sleep(0.02)

    def snapshot(self) -> dict[str, object]:
        with self.lock:
            return {"scanner_calls": self.scanner_calls, "sessions": list(self.sessions),
                    "controls": list(self.controls), "released": self.release.is_set()}


class _Recorder(PageRecorder):
    def fail(self, stage: str, reason: str) -> None:
        self.failure({"failure": {"stage": stage, "type": reason}})


# The rail facts every wait reads: card titles in rail order, the header's
# Actions menu with two of its entries, and the header notice.
_RAIL_FACTS = r"""
const railFacts = () => {
  const cards = [...document.querySelectorAll('.nami-task-rail__items .nami-task-card[data-task-label]')];
  const button = (action) => document.querySelector(`.nami-task-rail [data-action="${action}"]`);
  const usable = (value) => value instanceof HTMLButtonElement && !value.disabled
    && value.getAttribute('aria-disabled') !== 'true';
  const point = (value) => {
    if (!usable(value)) return null;
    const rect = value.getBoundingClientRect();
    const center = {x: (rect.left + rect.right) / 2, y: (rect.top + rect.bottom) / 2};
    return document.elementFromPoint(center.x, center.y)?.closest('button') === value ? center : null;
  };
  const trigger = button('action-menu'), pause = button('pause-all'), resume = button('resume-all');
  return {
    titles: cards.map((card) => card.querySelector('.nami-task-card__title')?.textContent ?? null),
    statuses: cards.map((card) => card.querySelector('.nami-task-card__status')?.textContent ?? null),
    shown: cards.map((card) => card.checkVisibility()),
    hiddenLine: document.querySelector('.nami-task-rail__hidden')?.textContent ?? null,
    pauseEnabled: usable(pause), resumeEnabled: usable(resume),
    pauseName: pause?.getAttribute('aria-label') ?? null, resumeName: resume?.getAttribute('aria-label') ?? null,
    menuOpen: pause?.checkVisibility() ?? null, focused: document.activeElement?.dataset?.action ?? null,
    notice: document.querySelector('.nami-task-rail__notice')?.textContent ?? null,
    noticeRole: document.querySelector('.nami-task-rail__notice')?.getAttribute('role') ?? null,
    menuPoint: point(trigger), pausePoint: point(pause), resumePoint: point(resume),
  };
};
"""


def _wait(condition: str) -> str:
    return ("(async () => {" + _RAIL_FACTS + f"""
  for (let i = 0; i < {_POLLS}; i += 1) {{
    const facts = railFacts();
    if ({condition}) return facts;
    await new Promise((resolve) => setTimeout(resolve, 25));
  }}
  return {{timeout: true, facts: railFacts()}};
}})()""")


def _drive(window: object, queue: _Queue, recorder: _Recorder, retained: list[object],
           screenshot: Path) -> None:

    def fail(error: BaseException, _task: object | None, step: str, _method: str) -> None:
        recorder.fail(step, type(error).__name__)

    cdp = PageCdp(window, retained, recorder, fail)
    report: dict[str, object] = {}

    def checked(step: str, then: object) -> object:
        def receive(value: object) -> None:
            if type(value) is not dict or value.get("timeout") is True:
                _write_timeout(screenshot, step, value, queue.snapshot())
                raise TimeoutError(f"rail bulk {step} wait timed out")
            then(value)
        return receive

    def click(point: object, then: object, step: str) -> None:
        if type(point) is not dict or set(point) != {"x", "y"}:
            raise RuntimeError(f"rail bulk {step} target is unavailable")
        down = {"type": "mousePressed", "button": "left", "buttons": 1, "clickCount": 1, **point}
        up = {"type": "mouseReleased", "button": "left", "buttons": 0, "clickCount": 1, **point}
        cdp.call("Input.dispatchMouseEvent", down,
                 lambda _v: cdp.call("Input.dispatchMouseEvent", up, lambda _u: then(), step + "-up"),
                 step + "-down")

    # Opens the Actions menu, then presses the entry at the named point.
    def choose(facts: dict[str, object], entry: str, then: object, step: str) -> None:
        def opened(open_facts: dict[str, object]) -> None:
            report[step + "_menu"] = open_facts
            click(open_facts[entry], then, step)

        click(facts["menuPoint"], lambda: cdp.evaluate(_wait(f"facts.{entry} !== null"), checked(step, opened), step + "-open"),
              step + "-menu")

    def queued(facts: dict[str, object]) -> None:
        report["queued"] = facts
        choose(facts, "pausePoint", lambda: cdp.evaluate(_wait(
            f"facts.notice === {json.dumps(_HELD_NOTICE)}"
            f" && facts.titles.filter((title) => title === {json.dumps(_HELD_TITLE)}).length === 2"
            " && facts.resumeEnabled"), checked("held", held), "held"), "pause-all")

    def held(facts: dict[str, object]) -> None:
        report["held"] = facts
        cdp.capture(screenshot, lambda: captured(facts), "capture")

    def captured(facts: dict[str, object]) -> None:
        report["capture_dimensions"] = list(decode_png(screenshot))
        choose(facts, "resumePoint", lambda: cdp.evaluate(_wait(
            f"facts.notice === {json.dumps(_RESUMED_NOTICE)} && !facts.resumeEnabled"
            " && facts.titles.every((title) => !/paused/i.test(title ?? ''))"),
            checked("resumed", resumed), "resumed"), "resume-all")

    def resumed(facts: dict[str, object]) -> None:
        report["resumed"] = facts
        report["queue_before_release"] = queue.snapshot()
        # Filter to Active and leave the focus on the last scan's card.
        cdp.evaluate("(() => {" + _RAIL_FACTS + """
  document.querySelector('.nami-task-rail [data-filter="active"]').click();
  [...document.querySelectorAll('.nami-task-rail__items .nami-task-card')].at(-1).focus();
  return railFacts();
})()""", checked("filtered", filtered), "filtered")

    def filtered(facts: dict[str, object]) -> None:
        report["filtered"] = facts
        queue.release.set()
        cdp.evaluate(_wait(
            f"facts.titles.length === 3 && facts.titles.every((title) => title === {json.dumps(_COMPLETED_TITLE)})"
            " && !facts.pauseEnabled && !facts.resumeEnabled"),
            checked("completed", completed), "completed")

    def completed(facts: dict[str, object]) -> None:
        report["completed"] = facts
        cdp.evaluate("(() => {" + _RAIL_FACTS + """
  document.activeElement.blur();
  return railFacts();
})()""", checked("left", left), "left")

    def left(facts: dict[str, object]) -> None:
        report["left"] = facts
        report["queue"] = queue.snapshot()
        recorder.complete(report)

    cdp.evaluate(_wait("facts.titles.length === 3 && facts.pauseEnabled && !facts.resumeEnabled"),
                 checked("queued", queued), "queued")


_COMMITMENT_HELPERS = r"""
const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const shown = (element) => element instanceof Element && element.checkVisibility();
const usable = (element) => shown(element) && !element.disabled && element.ariaDisabled !== "true";
const cards = () => [...document.querySelectorAll(".nami-task-rail__items .nami-task-card[data-task-label]")];
const card = () => cards().find((value) => value.dataset.taskLabel === "Task 1");
const review = () => [...document.querySelectorAll(".nami-plan-review")].find(shown) ?? null;
const part = (selector) => review()?.querySelector(selector) ?? null;
const action = (name) => part(`[data-action="${name}"]`);
const control = (name) => part(`[data-control="${name}"]`);
const text = (selector) => part(selector)?.textContent ?? "";
const title = () => text(".nami-plan-review__status-title");
// The status leads with "Refreshing the plan…" while the page reads its review again.
const settled = () => !text(".nami-plan-review__status").startsWith("Refreshing");
const facts = () => ({title: title(), status: text(".nami-plan-review__status"),
  cancel: usable(control("cancel")) ? control("cancel").ariaLabel : null,
  toggle: usable(control("pause-resume")) ? control("pause-resume").ariaLabel : null,
  retry: usable(action("retry")), edit_setup: usable(action("edit-setup")),
  place: cards().indexOf(card()), task_count: cards().length, selected: card()?.ariaCurrent === "page"});
async function until(condition, label) {
  for (let attempt = 0; attempt < 1200; attempt += 1) {
    const value = condition();
    if (value) return value;
    await sleep(25);
  }
  throw new Error(`timed out waiting for ${label}: ${JSON.stringify(facts())}`);
}
"""

COMMITMENT_SCREENSHOTS = ("commitment-held", "commitment-canceled", "rail-filter")
# The rail's header at each zoom of the smallest window, with the widest count the filter
# can show: its controls, whether each keeps to the rail, and where each menu opens.
HEADER_ZOOMS = (1.0, 1.1, 1.15, 1.25, 1.3, 1.5, 2.0)
_HEADER_AT_ZOOM = r"""
  await until(() => Math.abs(innerWidth * zoom - window.unzoomedWidth) < 8, "the zoom");
  await sleep(100);
  const rail = document.querySelector(".nami-task-rail"), edge = rail.getBoundingClientRect();
  const right = edge.right - parseFloat(getComputedStyle(rail).paddingRight) + 0.5;
  const within = (box) => box.left >= edge.left - 0.5 && box.right <= right && box.bottom <= innerHeight;
  const [actions, filter, create] = ['[data-action="action-menu"]', '[data-action="filter-menu"]', ".nami-task-rail__create"]
    .map((selector) => rail.querySelector(selector));
  filter.querySelector(".nami-filter-count").textContent = "127/127";
  const row = [actions, filter, create].map((control) => control.getBoundingClientRect());
  const menus = [actions, filter].map((trigger) => {
    trigger.click();
    const popup = trigger.nextElementSibling, box = popup.getBoundingClientRect();
    const facts = {within: within(box), gap: Math.round(box.top - trigger.getBoundingClientRect().bottom),
      fits: [...popup.children].every((item) => item.scrollWidth <= item.clientWidth)};
    trigger.click();
    return {...facts, closed: popup.hidden};
  });
  return {within: row.map(within), whole: [actions, filter].every((trigger) => trigger.scrollWidth <= trigger.clientWidth),
    apart: row.every((box, index) => row.every((other, at) => index === at
      || box.right <= other.left || other.right <= box.left || box.bottom <= other.top || other.bottom <= box.top)),
    create_top_right: Math.abs(row[2].right + 0.5 - right) <= 1 && Math.abs(row[2].top - row[0].top) <= 1,
    filter_below: row[1].top >= row[0].bottom, menus};
"""
_COMMITMENT_STEPS = (
    ("queued", r"""
  (await until(card, "the planned task")).click();
  (await until(() => usable(action("execute")) && action("execute"), "Execute")).click();
  await until(() => title() === "Execution waiting to start" && settled(), "the queued execution");
  return facts();
""", None),
    ("held", r"""
  document.querySelector('.nami-task-rail [data-action="pause-all"]').click();
  await until(() => title() === "Execution paused, not started" && settled(), "the held execution");
  return facts();
""", COMMITMENT_SCREENSHOTS[0]),
    ("canceled", r"""
  control("cancel").click();
  const armed = facts();
  control("cancel").click();
  await until(() => usable(action("retry")) && settled(), "Retry");
  return {...facts(), armed};
""", COMMITMENT_SCREENSHOTS[1]),
    ("replaced", r"""
  action("edit-setup").click();
  const start = await until(() => [...document.querySelectorAll(".nami-setup__actions button")]
    .find((button) => button.textContent === "Create plan" && usable(button)), "the draft, ready to start");
  const additive = document.querySelector(".nami-setup__additive-row input");
  const before = additive.checked;
  additive.click();
  start.click();
  await until(() => review() !== null && title() === "Waiting to start", "the new task");
  return {...facts(), additive: [before, additive.checked]};
""", None),
    # The rail's filter by keyboard, in the smallest window.
    ("smallest", 'return {resize: [1024, 640]};', None),
    ("reach_filter", r"""
  await until(() => innerWidth <= 1024 && innerHeight <= 640, "the smallest window");
  document.querySelector('.nami-task-rail [data-action="filter-menu"]').focus();
  return {key: "ArrowUp"};
""", None),
    ("last_group", 'return {key: "ArrowUp"};', None),
    ("choose_group", 'return {key: "Enter"};', None),
    ("filter_open", r"""
  const menu = document.querySelector(".nami-task-rail .nami-filter-menu__popup");
  const rail = document.querySelector(".nami-task-rail").getBoundingClientRect();
  const bounds = menu.getBoundingClientRect();
  const items = [...menu.querySelectorAll("[data-filter]")];
  return {focused: document.activeElement.dataset.filter, items: items.map((item) => item.ariaLabel),
    name: document.querySelector('.nami-task-rail [data-action="filter-menu"]').ariaLabel,
    window: [innerWidth, innerHeight],
    unclipped: bounds.left >= rail.left && bounds.right <= rail.right && bounds.bottom <= innerHeight,
    one_line: items.every((item) => item.scrollWidth <= item.clientWidth
      && item.children[1].getBoundingClientRect().height < 24),
    shown: cards().filter(shown).map((value) => value.dataset.taskLabel)};
""", COMMITMENT_SCREENSHOTS[2]),
    ("escape_filter", 'return {key: "Escape"};', None),
    ("filter_closed", r"""
  const menu = document.querySelector(".nami-task-rail .nami-filter-menu__popup");
  const closed = {hidden: menu.hidden, focused: document.activeElement.dataset.action};
  document.querySelector('.nami-task-rail [data-filter="all"]').click();
  return closed;
""", None),
    ("unzoomed", "window.unzoomedWidth = innerWidth; return {width: innerWidth};", None),
    *((f"header_{round(zoom * 100)}", f"const zoom = {zoom};" + _HEADER_AT_ZOOM, f"rail-header-{round(zoom * 100)}")
      for zoom in HEADER_ZOOMS),
    ("zoom_reset", "const zoom = 1.0; await until(() => innerWidth === window.unzoomedWidth, \"no zoom\"); return {};", None),
    # The host lets the held scan go before this one (step_script).
    ("planned", r"""
  await until(() => title() === "Plan ready" && usable(action("execute")), "the new plan");
  return {...facts(), additive: review().innerText.includes("Additive")};
""", None),
)


def _drive_commitment(window: object, queue: _Queue, recorder: StepRecorder, retained: list[object],
                      screenshots: Path) -> None:
    def step_script(body: str, _paths: dict[str, object]) -> str:
        if body == _COMMITMENT_STEPS[-1][1]:
            queue.release.set()
        zoom = re.match(r"const zoom = ([\d.]+);", body)
        if zoom is not None:
            window.native.browser.webview.ZoomFactor = float(zoom[1])
        return ("(async () => {" + _COMMITMENT_HELPERS + "\ntry {" + body
                + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")

    drive_page_steps(window, _COMMITMENT_STEPS, step_script, {}, recorder, retained, screenshots)


BURST_FOLDERS = tuple(f"scan-{index:02}" for index in range(12))
BURST_REFUSED = 3
_BURST_HELPERS = r"""
const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const facts = () => [...document.querySelectorAll(".nami-task-rail__items .nami-task-card[data-task-label]")].map((card) => {
  const recovery = card.parentElement.querySelector(".nami-task-rail__retry");
  const text = (selector) => card.querySelector(selector)?.textContent ?? null;
  return {title: text(".nami-task-card__title"), status: text(".nami-task-card__status"),
    paths: text(".nami-task-card__paths"), recovery: recovery?.checkVisibility() ? recovery.textContent : null};
});
async function until(condition, label) {
  for (let attempt = 0; attempt < 1200; attempt += 1) {
    if (condition(facts())) return {cards: facts(), seen: [...(window.burstSeen ?? [])]};
    await sleep(25);
  }
  throw new Error(`timed out waiting for ${label}: ${JSON.stringify(facts())}`);
}
"""
# Each step, and what the host does just before it.
_BURST_STEPS = (
    ("waiting", r"""
  // Every recovery offered and status shown from here on, however briefly.
  window.burstSeen = new Set();
  setInterval(() => { for (const {status, recovery} of facts()) window.burstSeen.add(status).add(recovery); }, 10);
  return until((cards) => cards.length === 12 && cards.filter(({title}) => title === "Waiting to start").length === 11,
    "the queued scans");
""", None),
    ("canceled", r"""
  return until((cards) => cards.filter(({title}) => title === "Inventory scan canceled").length === 11
    && cards.some(({recovery}) => recovery === "Check outcome"), "the held release to be late");
""", None),
    ("settled", r"""
  return until((cards) => cards.every(({title, recovery}) => title === "Inventory scan canceled" && recovery === null),
    "the held release to settle");
""", None),
)


class _Burst:
    """Cancels every scan at one moment, refuses the first releases and holds one."""

    def __init__(self, queue: _Queue) -> None:
        self.queue = queue
        self.let_go = threading.Event()
        self.refused: list[str] = []
        self.released: list[str] = []

    def bind(self, registry: object) -> None:
        self.cancel_all = registry._lifecycle._dispatcher.cancel_all
        self.held = self.queue.sessions[-1]["session_id"]
        release = registry.release_terminal_session

        def observed(task_id: str, session_id: str, *arguments: object) -> object:
            with self.queue.lock:
                self.released.append(session_id)
            if session_id == self.held and not self.let_go.wait(60):
                raise RuntimeError("held release timed out")
            return release(task_id, session_id, *arguments)

        registry.release_terminal_session = observed

    def dispatch(self, original: object) -> object:
        def observed(dispatcher: object, command_json: str, **custody: object) -> object:
            request = json.loads(command_json)
            if request["command"] == "release_terminal_session":
                session_id = request["payload"]["session_id"]
                with self.queue.lock:
                    refuse = (len(self.refused) < BURST_REFUSED and session_id != self.held
                              and session_id not in self.refused)
                    if refuse:
                        self.refused.append(session_id)
                if refuse:
                    # As a host with every handler taken refuses it: before it is read.
                    return dispatcher._failure(None, None, "bridge_busy")
            return original(dispatcher, command_json, **custody)
        return observed

    def before(self, step: str) -> None:
        if step == "canceled":
            self.cancel_all()
            self.queue.release.set()
        elif step == "settled":
            self.let_go.set()

    def drive(self, window: object, recorder: StepRecorder, retained: list[object], screenshots: Path) -> None:
        names = {body: name for name, body, _capture in _BURST_STEPS}

        def step_script(body: str, _paths: dict[str, object]) -> str:
            self.before(names[body])
            return ("(async () => {" + _BURST_HELPERS + "\ntry {" + body.replace("return until", "return await until")
                    + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")

        drive_page_steps(window, _BURST_STEPS, step_script, {}, recorder, retained, screenshots)


STOP_ALL_SCANS = ("scan-1", "scan-2")
STOP_ALL_COPIES = ("copy-1", "copy-2", "copy-3")
STOP_ALL_FILES = 6
STOP_ALL_SCREENSHOTS = ("stop-all-count", "stop-all-smallest", "stop-all-canceled", "rail-actions")
_STOP_ALL_HELPERS = r"""
const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const shown = (element) => element instanceof Element && element.checkVisibility();
const usable = (element) => shown(element) && !element.disabled && element.ariaDisabled !== "true";
const cards = () => [...document.querySelectorAll(".nami-task-rail__items .nami-task-card[data-task-label]")];
const card = (label) => cards().find((value) => value.dataset.taskLabel === label);
const titles = () => Object.fromEntries(cards().map((value) =>
  [value.dataset.taskLabel, value.querySelector(".nami-task-card__title")?.textContent ?? null]));
const review = () => [...document.querySelectorAll(".nami-plan-review")].find(shown) ?? null;
const menu = document.querySelector('.nami-task-rail [data-action="action-menu"]');
const bulk = (label) => document.querySelector(`.nami-task-rail [data-action="${label.toLowerCase().replace(" ", "-")}"]`);
const offered = (label) => bulk(label).ariaDisabled !== "true";
const notice = () => document.querySelector(".nami-task-rail__notice").textContent;
const dialog = document.querySelector("#stop-all-confirmation");
const count = () => dialog.querySelector("#stop-all-confirmation-count").textContent;
const keep = dialog.querySelector("[data-cancel-execution]");
const stop = dialog.querySelector("[data-confirm-execution]");
const facts = () => ({titles: titles(), notice: notice(), open: dialog.open, count: count(), ready: usable(stop),
  dismiss: keep.textContent, notes: [...dialog.querySelectorAll("#stop-all-confirmation-notes p")].map((line) => line.textContent),
  focused: document.activeElement?.ariaLabel ?? document.activeElement?.textContent ?? null,
  hidden: document.querySelector(".nami-task-rail__hidden").textContent,
  bulk: Object.fromEntries(["Pause all", "Resume all", "Stop all"].map((label) => [label, offered(label)]))});
const point = (element) => {
  const rect = element.getBoundingClientRect();
  return {click: {x: (rect.left + rect.right) / 2, y: (rect.top + rect.bottom) / 2}};
};
async function until(condition, label) {
  for (let attempt = 0; attempt < 1600; attempt += 1) {
    const value = condition();
    if (value) return value;
    await sleep(25);
  }
  throw new Error(`timed out waiting for ${label}: ${JSON.stringify(facts())}`);
}
async function execute(label) {
  card(label).click();
  (await until(() => {
    const button = review()?.querySelector('[data-action="execute"]');
    return card(label).ariaCurrent === "page" && usable(button) && button;
  }, `Execute for ${label}`)).click();
  await until(() => titles()[label] === "Waiting to start", `${label} waiting`);
}
"""
_STOP_ALL_STEPS = (
    ("waiting", r"""
  await until(() => cards().length === 5, "the tasks");
  for (const label of ["Task 1", "Task 2", "Task 3"]) await execute(label);
  return facts();
""", None),
    ("open_first", 'await until(() => offered("Stop all"), "Stop all"); return point(menu);', None),
    ("press_first", 'return point(await until(() => usable(bulk("Stop all")) && bulk("Stop all"), "the menu"));', None),
    ("counted", r"""
  await until(() => stop.disabled === false, "Pause all's answer");
  return facts();
""", STOP_ALL_SCREENSHOTS[0]),
    # The host lets the running scan finish before this one.
    ("dropped", r"""
  await until(() => count() === "4 tasks can be stopped." && titles()["Task 4"] === "Inventory scan completed", "the count to drop");
  return facts();
""", None),
    ("leave", 'return {key: "Escape"};', None),
    ("kept", r"""
  await until(() => !dialog.open, "the dialog to close");
  await sleep(500);
  return facts();
""", None),
    ("open_resume", "return point(menu);", None),
    ("press_resume", 'return point(await until(() => usable(bulk("Resume all")) && bulk("Resume all"), "the menu"));', None),
    # The host waits for the first execution to be inside its copy before the next.
    ("resumed", r"""
  await until(() => titles()["Task 5"] === "Inventory scan completed" && /^Execut/.test(titles()["Task 1"]), "the copy");
  return facts();
""", None),
    ("smallest", 'return {resize: [1024, 640]};', None),
    ("open_second", r"""
  await until(() => innerWidth <= 1024 && innerHeight <= 640, "the smallest window");
  document.querySelector('.nami-task-rail [data-filter="finished"]').click();
  window.stopAllSeen = [];
  setInterval(() => {
    const now = JSON.stringify([notice(), titles()]);
    if (window.stopAllSeen.at(-1) !== now) window.stopAllSeen.push(now);
  }, 5);
  return point(menu);
""", None),
    # The menu in the smallest window, one entry of it with nothing to act on.
    ("menu_smallest", r"""
  await until(() => shown(bulk("Stop all")), "the menu");
  const rail = document.querySelector(".nami-task-rail").getBoundingClientRect();
  const popup = bulk("Stop all").parentElement, bounds = popup.getBoundingClientRect();
  const items = [...popup.children];
  const reached = (item) => { const rect = item.getBoundingClientRect(); return [rect.left + 2, rect.right - 2].every((x) =>
    document.elementFromPoint(x, (rect.top + rect.bottom) / 2)?.closest("[data-action]") === item); };
  return {items: items.map((item) => [item.ariaLabel, item.ariaDisabled]), focused: document.activeElement.dataset.action,
    reason: bulk("Resume all").lastElementChild.innerText, left: bounds.left - menu.getBoundingClientRect().left,
    unclipped: bounds.left >= rail.left && bounds.right <= rail.right && bounds.bottom <= innerHeight,
    reached: items.every(reached), fits: items.every((item) => item.scrollWidth <= item.clientWidth)};
""", STOP_ALL_SCREENSHOTS[3]),
    ("press_second", 'return point(bulk("Stop all"));', None),
    ("counted_smallest", r"""
  await until(() => stop.disabled === false, "Pause all's answer");
  await sleep(400);
  const rail = document.querySelector(".nami-task-rail").getBoundingClientRect();
  const within = (inner, outer) => inner.left >= outer.left - 0.5 && inner.right <= outer.right + 0.5
    && inner.top >= outer.top - 0.5 && inner.bottom <= outer.bottom + 0.5;
  const header = [menu, document.querySelector('.nami-task-rail [data-action="filter-menu"]'), document.querySelector(".nami-task-rail__create")];
  const box = dialog.getBoundingClientRect();
  return {...facts(), window: [innerWidth, innerHeight],
    header_within: header.map((button) => within(button.getBoundingClientRect(), rail)),
    header_row: new Set(header.map((button) => Math.round(button.getBoundingClientRect().top))).size,
    dialog_within: within(box, {left: 0, top: 0, right: innerWidth, bottom: innerHeight}),
    text_within: [...dialog.querySelectorAll("h2, p, button")].filter(shown).every((element) =>
      within(element.getBoundingClientRect(), box) && element.scrollWidth <= element.clientWidth + 1),
    scrolls: dialog.scrollHeight > dialog.clientHeight};
""", STOP_ALL_SCREENSHOTS[1]),
    ("confirm", "return point(stop);", None),
    ("canceled", r"""
  await until(() => !dialog.open && ["Task 1", "Task 2", "Task 3"].every((label) => /canceled/i.test(titles()[label])),
    "the canceled executions");
  await until(() => /^Cancel requested/.test(notice()), "the answer");
  return {...facts(), seen: window.stopAllSeen.map((value) => JSON.parse(value))};
""", STOP_ALL_SCREENSHOTS[2]),
)


class _StopAll(_Queue):
    """Two scans, the first gated, ahead of three planned copies; the first copy stops inside a file."""

    def __init__(self, source: Path, targets: Path) -> None:
        super().__init__(source, STOP_ALL_SCANS)
        self.targets = targets
        self.copying = threading.Event()
        self.copied: list[str] = []

    def bind(self, registry: object) -> None:
        for number, name in enumerate(STOP_ALL_COPIES, 1):
            folder = self.source.with_name("copies") / name
            folder.mkdir(parents=True)
            for index in range(STOP_ALL_FILES):
                (folder / f"file-{index}.txt").write_bytes(_BYTES)
            (self.targets / name).mkdir(parents=True)
            self._plan(registry, str(folder), self.targets / name, number)
        runtime = registry._lifecycle._runtime
        execute = runtime._deps.executor

        def gated(*args: object, **kwargs: object) -> object:
            from namisync.core.events import Progress
            from namisync.core.session import RunContext

            context = args[1]
            items: set[object] = set()

            def emit(body: object) -> None:
                if type(body) is Progress and body.item_id is not None:
                    items.add(body.item_id)
                    if len(items) == 3 and not self.copying.is_set():
                        self.copied = self.published(STOP_ALL_COPIES[0])
                        self.copying.set()
                        while True:  # Until Pause all stops it here.
                            context.checkpoint()
                            time.sleep(0.01)
                context.emit(body)

            policies = replace(args[3], progress_interval_seconds=0)
            return execute(args[0], RunContext(emit, context.checkpoint), args[2], policies, *args[4:], **kwargs)

        runtime._deps = replace(runtime._deps, executor=gated)
        super().bind(registry)

    def published(self, name: str) -> list[str]:
        return sorted(path.name for path in (self.targets / name).rglob("*") if path.name.startswith("file-"))

    def drive(self, window: object, recorder: StepRecorder, retained: list[object], screenshots: Path) -> None:
        names = {body: name for name, body, _capture in _STOP_ALL_STEPS}

        def step_script(body: str, _paths: dict[str, object]) -> str:
            if names[body] == "dropped":
                self.release.set()
            elif names[body] == "smallest" and not self.copying.wait(30):
                raise RuntimeError("the first copy did not reach its third file")
            return ("(async () => {" + _STOP_ALL_HELPERS + "\ntry {" + body
                    + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")

        drive_page_steps(window, _STOP_ALL_STEPS, step_script, {}, recorder, retained, screenshots)


CLOSE_SCANS = ("scan-1", "scan-2", "scan-3", "scan-4")
CLOSE_SCREENSHOTS = ("close-finished-open", "close-finished-notes", "close-finished-kept", "close-finished-nothing")
_CLOSE_HELPERS = _STOP_ALL_HELPERS.replace("stop-all-confirmation", "close-finished-confirmation").replace(
    'const dialog = document.querySelector("#close-finished-confirmation");',
    # Built when it is first asked for.
    'const built = document.querySelector("#close-finished-confirmation"), dialog = built ?? document.createElement("dialog");') + r"""
const entry = bulk("Close finished"), boxes = () => [...dialog.querySelectorAll("input")].filter(shown);
const box = (name) => dialog.querySelector(`[data-choice="${name}"]`);
const selected = () => cards().find((value) => value.ariaCurrent === "page")?.dataset.taskLabel ?? null;
const within = (inner, outer) => inner.left >= outer.left - 0.5 && inner.right <= outer.right + 0.5
  && inner.top >= outer.top - 0.5 && inner.bottom <= outer.bottom + 0.5;
const shows = () => {
  const area = dialog.getBoundingClientRect();
  return {count: count(), ready: !stop.disabled, selected: selected(), focused: document.activeElement?.dataset?.choice ?? document.activeElement?.textContent,
    boxes: boxes().map((value) => [value.parentElement.textContent, value.checked]),
    notes: [...dialog.querySelectorAll("#close-finished-confirmation-notes p")].map((line) => line.textContent),
    window: [innerWidth, innerHeight], scrolls: dialog.scrollHeight > dialog.clientHeight,
    dialog_within: within(area, {left: 0, top: 0, right: innerWidth, bottom: innerHeight}),
    text_within: [...dialog.querySelectorAll("h2, p, label, button")].filter(shown).every((element) =>
      within(element.getBoundingClientRect(), area) && element.scrollWidth <= element.clientWidth + 1)};
};
"""
# Task 1 is a plan to review, Tasks 2 to 5 are scans that finished and Task 6 has not started.
_CLOSE_STEPS = (
    ("smallest", 'return {resize: [1024, 640]};', None),
    ("finished", r"""
  await until(() => innerWidth <= 1024 && innerHeight <= 640, "the smallest window");
  // A card names its folder once its session is released.
  await until(() => cards().length === 6 && ["Task 2", "Task 3", "Task 4", "Task 5"].every((label) =>
    titles()[label] === "Inventory scan completed" && card(label).querySelector(".nami-task-card__paths").textContent.includes("scan-"))
    && titles()["Task 1"] === "Plan ready", "the finished and released scans");
  card("Task 3").click();
  await until(() => selected() === "Task 3" && offered("Close finished"), "the current task");
  document.querySelector('.nami-task-rail [data-filter="ready"]').click();
  return {titles: titles(), hidden: document.querySelector(".nami-task-rail__hidden").textContent};
""", None),
    ("open_first", "return point(menu);", None),
    ("press_first", 'return point(await until(() => usable(entry) && entry, "the menu"));', None),
    ("opened", 'await until(() => dialog.open, "the dialog"); await sleep(400); return shows();', CLOSE_SCREENSHOTS[0]),
    # By keyboard: from Cancel the focus goes to Close tasks, and round to the boxes.
    ("tab_1", 'return {key: "Tab"};', None),
    ("tabbed_1", "return shows();", None),
    ("focus_box", 'box("finished").focus(); return {key: "Tab"};', None),
    ("tabbed_2", "return shows();", None),
    ("space", 'return {key: " "};', None),
    ("noted", "await sleep(100); return shows();", CLOSE_SCREENSHOTS[1]),
    ("tab_3", 'return {key: "Tab"};', None),
    ("tabbed_3", "return shows();", None),
    ("tab_4", 'return {key: "Tab"};', None),
    ("tabbed_4", "return shows();", None),
    # The host keeps Task 4 (step_script).
    ("confirm", "const kept = \"Task 4\"; return point(stop);", None),
    ("kept", r"""
  await until(() => !dialog.open && notice().startsWith("Closed"), "the answer");
  await sleep(300);
  document.querySelector('.nami-task-rail [data-filter="all"]').click();
  const line = document.querySelector(".nami-task-rail__notice"), rail = document.querySelector(".nami-task-rail").getBoundingClientRect();
  return {titles: titles(), notice: notice(), selected: selected(), focused: document.activeElement.dataset.action,
    within: within(line.getBoundingClientRect(), rail)};
""", CLOSE_SCREENSHOTS[2]),
    ("open_second", "return point(menu);", None),
    ("press_second", 'return point(await until(() => usable(entry) && entry, "the menu"));', None),
    ("all_ticked", r"""
  await until(() => dialog.open, "the dialog");
  await sleep(400);
  box("keep").click();
  return shows();
""", None),
    # The host lets Task 4 go.
    ("confirm_all", "return point(stop);", None),
    ("closed", r"""
  await until(() => !dialog.open && cards().length === 1, "the answer");
  await until(() => selected() !== null, "the selection");
  return {titles: titles(), notice: notice(), selected: selected()};
""", None),
    ("open_third", "return point(menu);", None),
    ("nothing", r"""
  await until(() => shown(entry), "the menu");
  return {name: entry.ariaLabel, disabled: entry.ariaDisabled};
""", CLOSE_SCREENSHOTS[3]),
)


class _CloseFinished(_Queue):
    """A plan and four scans that finished, and a task that has not started; the host keeps Task 4 once."""

    def __init__(self, source: Path, target: Path) -> None:
        super().__init__(source, CLOSE_SCANS, target)
        self.release.set()
        self.closes: list[dict[str, object]] = []

    def bind(self, registry: object) -> None:
        super().bind(registry)
        registry.create_task_shell(f"{len(CLOSE_SCANS) + 1:032x}")
        self.task = registry._tasks[self.sessions[2]["task_id"]]
        close = registry.close_tasks

        def observed(proposed: tuple[tuple[str, str | None], ...]) -> object:
            result = close(proposed)
            with self.lock:
                self.closes.append({"proposed": [list(item) for item in proposed],
                                    "answered": [item.disposition for item in result.tasks]})
            return result

        registry.close_tasks = observed

    def drive(self, window: object, recorder: StepRecorder, retained: list[object], screenshots: Path) -> None:
        keep, let_go = (next(body for name, body, _capture in _CLOSE_STEPS if name == step) for step in ("confirm", "confirm_all"))

        def step_script(body: str, _paths: dict[str, object]) -> str:
            # As a start that has attached to the task holds it, which the page cannot see yet.
            if body in (keep, let_go):
                with self.task.condition:
                    self.task.transition = body == keep
            return ("(async () => {" + _CLOSE_HELPERS + "\ntry {" + body
                    + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")

        drive_page_steps(window, _CLOSE_STEPS, step_script, {}, recorder, retained, screenshots)


def _write_timeout(screenshot: Path, step: str, value: object, queue: dict[str, object]) -> None:
    facts = value.get("facts") if type(value) is dict else None
    screenshot.with_name("rail-bulk-timeout.json").write_text(
        json.dumps({"step": step, "facts": facts, "controls": queue["controls"],
                    "scanner_calls": queue["scanner_calls"]}, sort_keys=True), encoding="utf-8",
    )


def _run(arguments: argparse.Namespace, recorder: _Recorder | StepRecorder) -> int:
    from namisync.interfaces.web import bridge, host
    from namisync.interfaces.web.host import DesktopInstanceIdentity
    from namisync.interfaces.web.paths import AppPaths

    commitment = arguments.commitment is not None
    stop_all = _StopAll(arguments.source, arguments.stop_all) if arguments.stop_all is not None else None
    close = _CloseFinished(arguments.source, arguments.close_finished) if arguments.close_finished is not None else None
    queue = stop_all or close or (_Queue(arguments.source, _FOLDERS[:1], arguments.commitment) if commitment
             else _Queue(arguments.source, BURST_FOLDERS if arguments.burst else _FOLDERS))
    burst = _Burst(queue) if arguments.burst else None
    retained: list[object] = []

    def drive(window: object) -> None:
        if stop_all is not None or close is not None:
            (stop_all or close).drive(window, recorder, retained, arguments.screenshot.parent)
        elif burst is not None:
            burst.drive(window, recorder, retained, arguments.screenshot.parent)
        elif commitment:
            _drive_commitment(window, queue, recorder, retained, arguments.screenshot.parent)
        else:
            _drive(window, queue, recorder, retained, arguments.screenshot)

    def extension(_document: object, registry: object) -> dict[str, object]:
        queue.bind(registry)
        if burst is not None:
            burst.bind(registry)
        return {}

    try:
        with ExitStack() as stack:
            if burst is not None:
                stack.enter_context(patch.object(
                    bridge.BridgeDispatcher, "_dispatch", burst.dispatch(bridge.BridgeDispatcher._dispatch)))
            stack.enter_context(headed_command_extension(host, extension))
            stack.enter_context(recorder.attach(host, retained, drive))
            code = host.run_desktop(
                AppPaths.from_root(arguments.data_dir),
                DesktopInstanceIdentity(arguments.mutex, arguments.title),
                startup_error=lambda _message: recorder.fail("startup", "DesktopStartupError"),
            )
    finally:
        queue.release.set()
        if burst is not None:
            burst.let_go.set()
    if burst is not None:
        arguments.screenshot.with_name("burst.json").write_text(json.dumps({
            "sessions": [session["session_id"] for session in queue.sessions], "held": burst.held,
            "refused": burst.refused, "released": burst.released}), encoding="utf-8")
    if stop_all is not None:
        arguments.screenshot.with_name("stop-all.json").write_text(json.dumps({
            **stop_all.snapshot(), "copied": stop_all.copied}), encoding="utf-8")
    if close is not None:
        arguments.screenshot.with_name("close-finished.json").write_text(json.dumps({
            "sessions": close.sessions, "closes": close.closes}), encoding="utf-8")
    recorder.finish(code, True)
    return code


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--screenshot", required=True, type=Path)
    parser.add_argument("--mutex", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--commitment", type=Path, help="the target of the commitment journey")
    parser.add_argument("--burst", action="store_true", help="run the journey of many scans canceled together")
    parser.add_argument("--stop-all", type=Path, help="the folder of targets of the Stop all journey")
    parser.add_argument("--close-finished", type=Path, help="the target of the Close finished tasks journey")
    arguments = parser.parse_args()
    steps = arguments.burst or any(
        value is not None for value in (arguments.commitment, arguments.stop_all, arguments.close_finished))
    recorder = (StepRecorder if steps else _Recorder)(
        EvidencePaths(arguments.evidence_dir.resolve()))
    try:
        return _run(arguments, recorder)
    except BaseException as error:
        recorder.fail("child", type(error).__name__)
        recorder.finish(1, False)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
