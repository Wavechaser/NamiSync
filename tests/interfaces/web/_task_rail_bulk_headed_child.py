"""Installed-wheel child for the rail's Pause all and Resume all journey.

With --commitment it runs another: an execution queued behind the same held
scan is held by Pause all and canceled, and its edited Setup replaces the task
(M2-B9d).

With --burst twelve queued scans are canceled together, the host refuses the
first releases as busy and holds another one (M2-B10c).
"""

from __future__ import annotations

import argparse
import json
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
            self._plan(registry)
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

    def _plan(self, registry: object) -> None:
        from namisync.workflows import LocationCandidate
        from namisync.workflows.views import PreservationSettingsView, SetupOptionsView

        shell = registry.create_task_shell("a" * 32)
        started = registry.start_setup_plan(
            shell.task_id, LocationCandidate.literal(str(self.source / self.folders[0])),
            LocationCandidate.literal(str(self.target)),
            SetupOptionsView((), "trash", True, PreservationSettingsView(False, True, False), False, False),
            command_id="b" * 32, wire_intent=("headed-commitment", str(self.target)),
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


# The rail facts every wait reads: card titles in rail order, the two bulk
# buttons' effective availability and names, and the header notice.
_RAIL_FACTS = r"""
const railFacts = () => {
  const cards = [...document.querySelectorAll('.nami-task-rail__items .nami-task-card[data-task-label]')];
  const button = (index) => document.querySelectorAll('.nami-task-rail__bulk')[index] ?? null;
  const usable = (value) => value instanceof HTMLButtonElement && !value.disabled
    && value.getAttribute('aria-disabled') !== 'true';
  const point = (value) => {
    if (!usable(value)) return null;
    const rect = value.getBoundingClientRect();
    const center = {x: (rect.left + rect.right) / 2, y: (rect.top + rect.bottom) / 2};
    return document.elementFromPoint(center.x, center.y)?.closest('button') === value ? center : null;
  };
  const pause = button(0), resume = button(1);
  return {
    titles: cards.map((card) => card.querySelector('.nami-task-card__title')?.textContent ?? null),
    statuses: cards.map((card) => card.querySelector('.nami-task-card__status')?.textContent ?? null),
    shown: cards.map((card) => card.checkVisibility()),
    hiddenLine: document.querySelector('.nami-task-rail__hidden')?.textContent ?? null,
    pauseEnabled: usable(pause), resumeEnabled: usable(resume),
    pauseName: pause?.getAttribute('aria-label') ?? null, resumeName: resume?.getAttribute('aria-label') ?? null,
    pauseTooltip: pause?.title ?? null, resumeTooltip: resume?.title ?? null,
    notice: document.querySelector('.nami-task-rail__notice')?.textContent ?? null,
    noticeRole: document.querySelector('.nami-task-rail__notice')?.getAttribute('role') ?? null,
    pausePoint: point(pause), resumePoint: point(resume),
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

    def queued(facts: dict[str, object]) -> None:
        report["queued"] = facts
        click(facts["pausePoint"], lambda: cdp.evaluate(_wait(
            f"facts.notice === {json.dumps(_HELD_NOTICE)}"
            f" && facts.titles.filter((title) => title === {json.dumps(_HELD_TITLE)}).length === 2"
            " && facts.resumeEnabled"), checked("held", held), "held"), "pause-all")

    def held(facts: dict[str, object]) -> None:
        report["held"] = facts
        cdp.capture(screenshot, lambda: captured(facts), "capture")

    def captured(facts: dict[str, object]) -> None:
        report["capture_dimensions"] = list(decode_png(screenshot))
        click(facts["resumePoint"], lambda: cdp.evaluate(_wait(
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
_COMMITMENT_STEPS = (
    ("queued", r"""
  (await until(card, "the planned task")).click();
  (await until(() => usable(action("execute")) && action("execute"), "Execute")).click();
  await until(() => title() === "Execution waiting to start", "the queued execution");
  return facts();
""", None),
    ("held", r"""
  document.querySelector(".nami-task-rail__bulk").click();
  await until(() => title() === "Execution paused, not started", "the held execution");
  return facts();
""", COMMITMENT_SCREENSHOTS[0]),
    ("canceled", r"""
  control("cancel").click();
  const armed = facts();
  control("cancel").click();
  await until(() => usable(action("retry")), "Retry");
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
    queue = (_Queue(arguments.source, _FOLDERS[:1], arguments.commitment) if commitment
             else _Queue(arguments.source, BURST_FOLDERS if arguments.burst else _FOLDERS))
    burst = _Burst(queue) if arguments.burst else None
    retained: list[object] = []

    def drive(window: object) -> None:
        if burst is not None:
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
    arguments = parser.parse_args()
    recorder = (_Recorder if arguments.commitment is None and not arguments.burst else StepRecorder)(
        EvidencePaths(arguments.evidence_dir.resolve()))
    try:
        return _run(arguments, recorder)
    except BaseException as error:
        recorder.fail("child", type(error).__name__)
        recorder.finish(1, False)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
