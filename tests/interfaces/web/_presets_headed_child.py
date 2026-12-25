"""Installed-wheel child for one launch of the three-launch Presets journey (M2-B13b).

Each launch runs the production host on the shared data folder and drives the
page through its own controls in order: launch A saves two presets, B lists,
applies, plans, then renames and deletes them in a new task's edit mode, C
recovers a damaged file. The
page reads frozen Setup through the bridge, never the presets file.
"""

from __future__ import annotations

import argparse
import json
from contextlib import ExitStack
from pathlib import Path

from _headed_cdp import decode_png
from _headed_evidence import EvidencePaths
from _page_journey import PageCdp, PageRecorder


PHASES = ("a", "b", "c")
SCREENSHOTS = {"b": ("listed", "applied", "edit-rename", "edit-delete"), "c": ("damaged", "recovered")}
SYNC_DAMAGED = ("Saved presets could not be read. Recent pairs and Create still work. "
                "Set the damaged file aside to start a new list; it is kept, not deleted.")
GONE = "'Gone' was not applied: its source folder is missing."
FILTER = "*.tmp"

# Page helpers shared by every step. Each step returns an object, or
# {error} with the page's own message for the failure evidence.
_HELPERS = r"""
const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
const shown = (element) => element instanceof Element && element.checkVisibility();
const text = (element) => shown(element) ? element.textContent : "";
const paths = __PATHS__;
const journey = (window.__presetsJourney ??= {});
const setup = () => [...document.querySelectorAll(".nami-setup")].find(shown) ?? null;
function form() {
  const root = setup();
  const input = (purpose) => root?.querySelector(`#setup-${purpose}-path`) ?? null;
  const location = (purpose) => ({value: input(purpose)?.value ?? null, state: input(purpose)?.dataset.state ?? null});
  const checked = (key) => root?.querySelector(`[data-option="${key}"]`)?.checked ?? null;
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
    more_open: root?.querySelector(".nami-setup__more-summary")?.getAttribute("aria-expanded") === "true"
      && shown(root?.querySelector("#setup-advanced-options")),
  };
}
function presetCard() {
  const card = setup()?.querySelector(".nami-presets") ?? null;
  return {
    visible: shown(card),
    state: text(card?.querySelector(".nami-presets__state")),
    status: text(card?.querySelector(".nami-presets__status")),
    recover: shown(card?.querySelector(".nami-presets__recover")),
    save_enabled: setup()?.querySelector(".nami-presets__save-as")?.disabled === false,
    editing: card?.querySelector(".nami-presets__edit")?.getAttribute("aria-pressed") === "true",
    rows: [...(card?.querySelectorAll(".nami-presets__row") ?? [])].filter(shown).map((row) => {
      const select = row.querySelector(".nami-presets__select");
      return {
        name: row.querySelector(".nami-presets__name-value")?.textContent ?? null,
        flags: row.querySelector(".nami-presets__flags")?.title,
        availability: [...row.querySelectorAll(".nami-setup__availability")].map((item) => item.dataset.availability),
        labels: [...row.querySelectorAll(".nami-setup__availability")].map((item) => item.textContent),
        title: row.title,
        row_disabled: row.getAttribute("aria-disabled"),
        select_disabled: select?.disabled ?? null,
        select_aria_disabled: select?.getAttribute("aria-disabled") ?? null,
      };
    }),
    edit_rows: [...(card?.querySelectorAll(".nami-presets__edit-row") ?? [])].filter(shown).map((row) => {
      const input = row.querySelector(".nami-presets__new-name");
      return {
        name: row.querySelector(".nami-presets__name-value")?.textContent ?? null,
        flags: row.querySelector(".nami-presets__flags")?.title,
        renaming: shown(input) ? input.value : null,
        question: text(row.querySelector(".nami-presets__question")),
        actions: [...(row.querySelector(".nami-presets__edit-actions")?.children ?? [])].filter(shown)
          .map((control) => control.getAttribute("aria-label") ?? control.textContent),
      };
    }),
  };
}
function recentPairs() {
  return [...(setup()?.querySelectorAll(".nami-setup__recent-pair") ?? [])].filter(shown).map((row) => ({
    disabled: row.getAttribute("aria-disabled"),
    availability: [...row.querySelectorAll(".nami-setup__availability")]
      .map((item) => [item.dataset.endpoint ?? null, item.dataset.availability ?? null, item.textContent]),
  }));
}
const facts = () => ({form: form(), card: presetCard(),
  review: shown(document.querySelector(".nami-plan-review"))});
async function until(predicate, label, polls = 2400) {
  for (let attempt = 0; attempt < polls; attempt += 1) {
    const value = predicate();
    if (value) return value;
    await sleep(25);
  }
  throw new Error(`timed out waiting for ${label}: ${JSON.stringify(facts()).slice(0, 1500)}`);
}
const settled = (card) => card.visible && (card.save_enabled || card.editing || card.state)
  && card.rows.every((row) => row.availability.every((value) => value !== "checking"));
async function setupReady() {
  await until(() => form().visible && form().mode === "sync-plan" && settled(presetCard()), "an editable Sync Setup");
}
async function setPath(purpose, value) {
  const input = setup().querySelector(`#setup-${purpose}-path`);
  input.focus();
  input.value = value;
  input.dispatchEvent(new Event("input", {bubbles: true}));
  input.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}));
  await until(() => input.dataset.state === "resolved", `${purpose} admission`);
}
function toggle(key) {
  setup().querySelector(`[data-option="${key}"]`).click();
}
function openMore() {
  if (!form().more_open) setup().querySelector(".nami-setup__more-summary").click();
}
async function addFilter(value) {
  const input = setup().querySelector("#setup-filter");
  input.value = value;
  input.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}));
  await until(() => form().options.filters.includes(value), "the exclude filter");
}
async function savePreset(name) {
  const card = setup().querySelector(".nami-presets");
  const trigger = setup().querySelector(".nami-setup__actions .nami-presets__save-as");
  const add = setup().querySelector(".nami-setup__add-pair");
  if (trigger.getBoundingClientRect().right > add.getBoundingClientRect().left) throw new Error("Save preset placement");
  trigger.click();
  const input = await until(() => {
    const value = card.querySelector(".nami-presets__name");
    return shown(value) ? value : null;
  }, "the preset name row");
  const draft = input.closest('[role="row"]');
  const body = draft.closest(".nami-table__body");
  if (document.activeElement !== input || body.children[presetCard().rows.length] !== draft) throw new Error("Inline naming");
  const overflowing = body.scrollHeight > body.clientHeight + 1;
  if (overflowing) {
    await until(() => body.scrollTop + body.clientHeight >= body.scrollHeight - 1, "draft scrolled into view", 100);
  } else if (body.scrollTop > 1) throw new Error("Short list scrolled");
  await until(() => draft.getBoundingClientRect().bottom <= innerHeight + 1, "draft visible in Setup", 100);
  const top = draft.getBoundingClientRect().top - body.getBoundingClientRect().top;
  input.value = name;
  card.querySelector(".nami-presets__name-save").click();
  await until(() => settled(presetCard()) && presetCard().rows.some((row) => row.name === name), `${name} listed`);
  if (document.activeElement !== row(name).querySelector(".nami-presets__select")
      || Math.abs(top - (row(name).getBoundingClientRect().top - body.getBoundingClientRect().top)) > 1) {
    throw new Error(`Saved row moved: ${name}`);
  }
  return overflowing;
}
async function draftTask() {
  const bridge = await import("./bridge.js");
  const drafts = [];
  for (const task of (await bridge.listTasks()).tasks) {
    if ((await bridge.readSetup(task.task_id)).snapshot.setup_state === "default") drafts.push(task.task_id);
  }
  if (drafts.length !== 1) throw new Error(`expected one draft task, found ${drafts.length}`);
  return drafts[0];
}
// Create plan from the shown Setup; returns the task id and its frozen Setup.
async function createPlan() {
  const bridge = await import("./bridge.js");
  const taskId = await draftTask();
  const create = await until(() => {
    const value = [...setup().querySelectorAll(".nami-setup__actions .nami-button--primary")].find(shown);
    return value instanceof HTMLButtonElement && !value.disabled ? value : null;
  }, "Create plan");
  create.click();
  await until(() => shown(document.querySelector(".nami-plan-review")), "the Plan review");
  let frozen = null;
  for (let attempt = 0; attempt < 240 && frozen?.setup_state !== "frozen"; attempt += 1) {
    if (attempt > 0) await sleep(25);
    frozen = (await bridge.readSetup(taskId)).snapshot;
  }
  return {taskId, frozen};
}
async function newTask() {
  const before = setup();
  document.querySelector(".nami-task-rail__create").click();
  await until(() => setup() !== null && setup() !== before && form().source.value === "", "a new task's Setup");
  await setupReady();
}
const point = (element) => {
  element.scrollIntoView({block: "center"});
  const rect = element.getBoundingClientRect();
  return {x: (rect.left + rect.right) / 2, y: (rect.top + rect.bottom) / 2};
};
const row = (name) => [...setup().querySelectorAll(".nami-presets__row")]
  .find((item) => item.querySelector(".nami-presets__name-value")?.textContent === name);
const editRow = (name) => [...setup().querySelectorAll(".nami-presets__edit-row")]
  .find((item) => item.querySelector(".nami-presets__name-value")?.textContent === name);
"""

_STEPS: dict[str, tuple[tuple[str, str, str | None], ...]] = {
    "a": (
        ("save", r"""
  await setupReady();
  const initial = {form: form(), card: presetCard()};
  await setPath("source", paths.nightly_source);
  await setPath("target", paths.nightly_target);
  openMore();
  for (const key of ["deletion_policy", "preserve_created", "propagate_source_casing"]) toggle(key);
  await addFilter(__FILTER__);
  const nightly = form();
  await savePreset("Nightly");
  await setPath("source", paths.gone_source);
  await setPath("target", paths.gone_target);
  const gone = form();
  await savePreset("Gone");
  return {initial, nightly, gone, card: presetCard()};
""", None),
        ("drag", r"""
  setup().querySelector(".nami-presets__edit").click();
  const start = point(editRow("Nightly").querySelector(".nami-presets__handle"));
  return {drag: start, end: {x: start.x, y: editRow("Gone").getBoundingClientRect().bottom - 5}};
""", None),
        ("insertion", r"""
  const item = editRow("Gone");
  if (item.dataset.insert !== "after" || getComputedStyle(item, "::after").borderTopWidth === "0px") {
    throw new Error("missing insertion marker");
  }
  return {release: true};
""", None),
        ("reordered", r"""
  await until(() => presetCard().edit_rows[0]?.name === "Gone", "the move to be saved");
  return {card: presetCard()};
""", None),
    ),
    "b": (
        ("listed", r"""
  await setupReady();
  await until(() => presetCard().rows.length === 2, "both presets listed");
  const order = presetCard().rows.map(item => item.name);
  setup().querySelector(".nami-presets__edit").click();
  editRow("Nightly").querySelector(".nami-presets__handle")
    .dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowUp"}));
  await until(() => presetCard().edit_rows[0]?.name === "Nightly", "keyboard reorder");
  setup().querySelector(".nami-presets__edit").click();
  setup().querySelector(".nami-presets").scrollIntoView({block: "center"});
  return {order, card: presetCard(), form: form()};
""", "listed"),
        ("gone_point", r"""
  journey.beforeGone = {form: form(), status: presetCard().status};
  return {click: point(row("Gone").querySelector(".nami-presets__select"))};
""", None),
        ("gone_clicked", r"""
  await until(() => presetCard().status === __GONE__, "Gone checked at Apply");
  return {before: journey.beforeGone, after: {form: form(), status: presetCard().status}, card: presetCard()};
""", None),
        ("apply_point", r"""
  await setPath("source", paths.other_source);
  toggle("verify_after_execute");
  // Leaving the typed field admits it again; let that settle before counting.
  document.activeElement?.blur();
  await sleep(300);
  await until(() => form().source.state === "resolved", "the changed source after blur");
  journey.changed = form();
  await until(() => settled(presetCard()) && row("Nightly")?.querySelector(".nami-presets__select")?.disabled === false,
    "Nightly selectable after the change");
  // Every bridge command from the click until Nightly is applied.
  const api = window.pywebview.api;
  const dispatch = api.dispatch;
  journey.commands = [];
  journey.restore = () => { api.dispatch = dispatch; };
  api.dispatch = function(request) {
    try {
      if (typeof request === "string" && !request.startsWith("ack:")) journey.commands.push(JSON.parse(request).command);
    } catch (_error) {}
    return dispatch.apply(api, arguments);
  };
  return {click: point(row("Nightly").querySelector(".nami-presets__select"))};
""", None),
        ("apply", r"""
  try {
    await until(() => form().source.value !== journey.changed.source.value && form().more_open, "Nightly applied");
  } finally {
    journey.restore();
  }
  setup().querySelector(".nami-setup__options").scrollIntoView({block: "center"});
  return {changed: journey.changed, applied: form(), card: presetCard(), commands: journey.commands};
""", "applied"),
        ("plan", r"""
  const bridge = await import("./bridge.js");
  const {taskId, frozen} = await createPlan();
  const execute = await until(() => {
    const value = [...document.querySelectorAll('.nami-plan-review [data-action="execute"]')].find(shown);
    return value instanceof HTMLButtonElement && !value.disabled ? value : null;
  }, "Execute");
  // A copy-only plan starts without the destructive confirmation.
  execute.click();
  let task = null;
  for (let attempt = 0; attempt < 480; attempt += 1) {
    const dialog = document.querySelector("#execution-confirmation");
    if (dialog?.open) throw new Error("a copy-only plan asked for destructive confirmation");
    task = (await bridge.listTasks()).tasks.find((item) => item.task_id === taskId) ?? null;
    if (task?.session_kind === "sync-execution" && task.session_state !== "active") break;
    await sleep(250);
  }
  return {frozen, execution: task === null ? null : {kind: task.session_kind, state: task.session_state}};
""", None),
        ("edit_rename", r"""
  await newTask();
  await until(() => presetCard().rows.length === 2, "both presets in a new task");
  const listed = presetCard();
  const card = setup().querySelector(".nami-presets");
  const width = () => [...card.querySelectorAll(".nami-presets__heading:last-child")]
    .find(shown).getBoundingClientRect().width;
  const availability = width();
  const textLeft = element => {
    const range = document.createRange();
    range.selectNodeContents(element);
    return range.getBoundingClientRect().left;
  };
  const headingLeft = () => textLeft([...card.querySelectorAll(".nami-presets__heading:first-child")].find(shown));
  const nameLeft = textLeft(row("Nightly").querySelector(".nami-presets__name-value"));
  if (nameLeft !== headingLeft()) throw new Error("Name heading misaligned");
  if (card.querySelector('[role="separator"]')) throw new Error("Unexpected preset resizer");
  setup().querySelector(".nami-presets__edit").click();
  const editing = await until(() => {
    const value = presetCard();
    return value.editing && value.edit_rows.length === 2 ? value : null;
  }, "edit mode");
  if (width() !== availability || !card.querySelector(".nami-icon--edit-filled")) throw new Error("Edit mode layout");
  const nightly = editRow("Nightly");
  if (nameLeft !== headingLeft() || nameLeft !== textLeft(nightly.querySelector(".nami-presets__name-value"))
      || nightly.querySelector(".nami-presets__handle").getBoundingClientRect().width !== 16) {
    throw new Error("Edit mode shifted names or changed the handle width");
  }
  editRow("Nightly").querySelector(".nami-presets__rename").click();
  const input = await until(() => {
    const value = editRow("Nightly")?.querySelector(".nami-presets__new-name");
    return shown(value) ? value : null;
  }, "the rename row");
  for (const selector of [".nami-presets__rename-save", ".nami-presets__edit-cancel"]) {
    const style = getComputedStyle(nightly.querySelector(selector));
    if (style.backgroundColor !== "rgba(0, 0, 0, 0)" || style.borderTopColor !== "rgba(0, 0, 0, 0)") {
      throw new Error("Expected a transparent rename action: " + selector);
    }
  }
  const focused = document.activeElement === input;
  input.value = "Nightly 2";
  setup().querySelector(".nami-presets").scrollIntoView({block: "center"});
  return {listed, editing, renaming: presetCard(), focused};
""", "edit-rename"),
        ("edit_delete", r"""
  editRow("Nightly").querySelector(".nami-presets__new-name")
    .dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true}));
  await until(() => editRow("Nightly 2") !== undefined, "the rename");
  const renamed = presetCard();
  const renamedFocus = document.activeElement === editRow("Nightly 2").querySelector(".nami-presets__rename");
  editRow("Gone").querySelector(".nami-presets__delete").click();
  const confirming = await until(() => {
    const value = presetCard();
    return value.edit_rows.some((item) => item.name === "Gone" && item.question === "Delete 'Gone'?") ? value : null;
  }, "the delete confirmation");
  const armed = editRow("Gone").querySelector(".nami-presets__delete");
  const deleteFocus = document.activeElement === armed && armed.ariaPressed === "true"
    && !!armed.querySelector(".nami-icon--delete-filled");
  setup().querySelector(".nami-presets").scrollIntoView({block: "center"});
  return {renamed, renamed_focus: renamedFocus, confirming, delete_focus: deleteFocus};
""", "edit-delete"),
        ("edit_confirm", r"""
  editRow("Gone").querySelector(".nami-presets__delete").click();
  await until(() => presetCard().edit_rows.length === 1, "the delete");
  const deleted = presetCard();
  setup().querySelector(".nami-presets__edit").click();
  await until(() => !presetCard().editing && presetCard().rows.length === 1 && settled(presetCard())
    && presetCard().rows[0].availability.every((value) => value !== "unknown"), "Setup's renamed preset");
  return {deleted, after: presetCard()};
""", None),
    ),
    "c": (
        ("damaged", r"""
  await until(() => document.querySelector(".nami-task-card"), "the reopened Sync task");
  document.querySelector(".nami-task-rail__create").click();
  await setupReady();
  await until(() => presetCard().state === __DAMAGED__, "the damaged notice");
  await until(() => recentPairs().length === 1 && recentPairs()[0].availability.every((item) => item[1] === "online"),
    "the recent pair Online");
  setup().querySelector(".nami-presets").scrollIntoView({block: "center"});
  return {card: presetCard(), recent: recentPairs(), form: form()};
""", "damaged"),
        ("recent_plan", r"""
  setup().querySelector('.nami-setup__recent-pair[aria-disabled="false"] .nami-setup__pair-select').click();
  await until(() => form().source.state === "resolved" && form().target.state === "resolved", "the recent pair's folders");
  const selected = form();
  const card = presetCard();
  const {frozen} = await createPlan();
  return {selected, card, frozen};
""", None),
        ("recover", r"""
  await newTask();
  await until(() => presetCard().state === __DAMAGED__, "the damaged notice on a new task");
  setup().querySelector(".nami-presets__recover").click();
  await until(() => presetCard().status.startsWith("Kept as ") && presetCard().save_enabled, "the recovery");
  setup().querySelector(".nami-presets").scrollIntoView({block: "center"});
  return {card: presetCard()};
""", "recovered"),
        ("save_after", r"""
  await setPath("source", paths.nightly_source);
  await setPath("target", paths.nightly_target);
  await savePreset("After recovery");
  const card = presetCard();
  for (let i = 2; i <= 5; i++) await savePreset(`Saved ${i}`);
  if (!await savePreset("Sixth")) throw new Error("No overflowing draft exercised");
  setup().querySelector(".nami-presets__edit").click();
  const fifth = editRow("Saved 5");
  const handle = fifth.querySelector(".nami-presets__handle");
  const body = fifth.parentElement;
  body.scrollTop = 0;
  handle.focus();
  handle.dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowDown"}));
  await until(() => body.children[5] === fifth, "move past the visible rows");
  if (document.activeElement !== handle || fifth.getBoundingClientRect().bottom > body.getBoundingClientRect().bottom + 1) {
    throw new Error("Keyboard move lost the focused row");
  }
  return {card};
""", None),
    ),
}


def step_script(body: str, paths: dict[str, str]) -> str:
    helpers = _HELPERS.replace("__PATHS__", json.dumps(paths))
    body = (body.replace("__FILTER__", json.dumps(FILTER))
            .replace("__GONE__", json.dumps(GONE))
            .replace("__DAMAGED__", json.dumps(SYNC_DAMAGED)))
    return ("(async () => {" + helpers + "\ntry {" + body
            + "} catch (error) { return {error: String(error?.message ?? error).slice(0, 2000)}; }\n})()")


class _Recorder(PageRecorder):
    def fail(self, stage: str, reason: str, detail: str = "") -> None:
        self.failure({"failure": {"stage": stage, "type": reason, "detail": detail[:2000]}})


def _drive(window: object, phase: str, paths: dict[str, str], recorder: _Recorder,
           retained: list[object], screenshots: Path) -> None:

    def fail(error: BaseException, _task: object | None, step: str, _method: str) -> None:
        recorder.fail(step, type(error).__name__, str(error))

    cdp = PageCdp(window, retained, recorder, fail)
    steps = _STEPS[phase]
    report: dict[str, object] = {"screenshots": {}}

    def run(index: int) -> None:
        if index == len(steps):
            recorder.complete(report)
            return
        name, body, capture = steps[index]

        def received(value: object) -> None:
            if type(value) is not dict or "error" in value:
                detail = value.get("error") if type(value) is dict else repr(value)
                recorder.fail(name, "PageStepFailed", str(detail))
                return
            if "click" in value:
                click(value["click"], lambda: run(index + 1), name)
                return
            if "drag" in value:
                report["end"] = value["end"]
                down = {"type": "mousePressed", "button": "left", "buttons": 1, **value["drag"]}
                move = {"type": "mouseMoved", "button": "left", "buttons": 1, **value["end"]}
                cdp.call("Input.dispatchMouseEvent", down, lambda _: cdp.call(
                    "Input.dispatchMouseEvent", move, lambda _: run(index + 1), "drag-move"), "drag-down")
                return
            if "release" in value:
                up = {"type": "mouseReleased", "button": "left", "buttons": 0, **report.pop("end")}
                cdp.call("Input.dispatchMouseEvent", up, lambda _: run(index + 1), "drag-up")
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

    def click(point: object, then: object, step: str) -> None:
        if type(point) is not dict or set(point) != {"x", "y"}:
            raise RuntimeError(f"presets {step} target is unavailable")
        down = {"type": "mousePressed", "button": "left", "buttons": 1, "clickCount": 1, **point}
        up = {"type": "mouseReleased", "button": "left", "buttons": 0, "clickCount": 1, **point}
        cdp.call("Input.dispatchMouseEvent", down,
                 lambda _v: cdp.call("Input.dispatchMouseEvent", up, lambda _u: then(), step + "-up"),
                 step + "-down")

    run(0)


def _run(arguments: argparse.Namespace, recorder: _Recorder) -> int:
    from namisync.interfaces.web import host
    from namisync.interfaces.web.host import DesktopInstanceIdentity
    from namisync.interfaces.web.paths import AppPaths

    paths = json.loads(arguments.paths)
    retained: list[object] = []

    with ExitStack() as stack:
        stack.enter_context(recorder.attach(
            host, retained, lambda window: _drive(window, arguments.phase, paths, recorder, retained, arguments.screenshot_dir),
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
    parser.add_argument("--phase", required=True, choices=PHASES)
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
