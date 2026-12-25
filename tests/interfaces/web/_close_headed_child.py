"""Installed-wheel child for Close during a restore or with active tasks.

The page has no maintenance control yet, so one test command restores the ledger
through the real bridge. The restore is held between two copy steps, its
transaction open, for longer than the bridge lets any handler hold a close; the
window is closed twice, and the page's status line is read. The parent's own
close request, the third, lets the restore finish.

With --target, queue an execution behind a scan instead. Answer the native
dialog twice, first to stay open and then to accept the parent's close.
"""

from __future__ import annotations

import argparse
import os
import time
from contextlib import ExitStack
from pathlib import Path
from threading import Event, Thread

import _headed_native as native
from _headed_cdp import decode_png
from _headed_evidence import EvidencePaths
from _page_journey import PageCdp, StepRecorder
from _startup_test_support import headed_command_extension
from _task_rail_bulk_headed_child import _COMMITMENT_HELPERS, _COMMITMENT_STEPS, _Queue


_WAIT_SECONDS = 90.0
_REQUEST = r"""(async () => {
  const opened = () => [...document.querySelectorAll(".nami-setup")].some((item) => item.checkVisibility());
  for (let attempt = 0; !opened(); attempt += 1) {
    if (attempt === 1600) throw new Error("the page never opened");
    await new Promise((resolve) => setTimeout(resolve, 25));
  }
  void window.pywebview.api.dispatch(JSON.stringify({
    schema_version: 1, request_id: "5".repeat(32), command: "test_restore", payload: {},
  }));
  return true;
})()"""
# The line once it says more than that closing began, then again past the
# handler bound, with the frames the page drew meanwhile and New task clicked.
_STATUS = r"""(async () => {
  const pause = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
  const line = document.querySelector("#host-status");
  for (let attempt = 0; attempt < 2400; attempt += 1) {
    if (line.checkVisibility() && /^(NamiSync closes|Close did)/.test(line.textContent)) break;
    await pause(25);
  }
  const first = line.textContent;
  document.querySelector('#app button[title="New task"]').click();
  let frames = 0, counting = true;
  const count = () => { frames += 1; if (counting) requestAnimationFrame(count); };
  requestAnimationFrame(count);
  await pause(__PAUSE__);
  counting = false;
  const rect = line.getBoundingClientRect();
  return {first, later: line.textContent, shown: line.checkVisibility(), frames,
    in_view: rect.left >= 0 && rect.top >= 0 && rect.right <= innerWidth && rect.bottom <= innerHeight
      && line.scrollWidth <= line.clientWidth + 1};
})()"""


class _HeldRestore:
    def __init__(self, backup: Path) -> None:
        self.backup = backup
        self.reached, self.release = Event(), Event()
        self.closes = 0

    def extension(self, _document: object, registry: object) -> dict[str, object]:
        import namisync.db.maintenance as maintenance
        from namisync.interfaces.web.commands import (
            CommandAccess, CommandResponsePolicy, CommandRetry, CommandSpec, FieldRequirement,
        )

        service = registry._lifecycle
        checked = maintenance._copy_progress

        def progress(status: int, remaining: int, total: int) -> None:
            checked(status, remaining, total)
            if remaining and not self.reached.is_set():
                self.reached.set()
                if not self.release.wait(_WAIT_SECONDS):
                    raise RuntimeError("the held restore was never released")

        maintenance._COPY_PAGES = 1
        maintenance._copy_progress = progress

        def restore(_payload: object) -> object:
            return {"reason": service.restore_database("ledger", self.backup).contract.reason}

        return {"test_restore": CommandSpec(
            validate_payload=lambda payload: payload, handler=restore,
            access=CommandAccess.MUTATING, command_id=FieldRequirement.FORBIDDEN,
            revision=FieldRequirement.FORBIDDEN,
            response_policy=CommandResponsePolicy.FEEDBACK_ONLY, retry=CommandRetry.NONE,
        )}

    def closing(self) -> None:
        self.closes += 1
        if self.closes == 3:
            self.release.set()


def _drive(window: object, held: _HeldRestore, recorder: StepRecorder, retained: list[object],
           bound: float, screenshot: Path) -> None:
    from namisync.interfaces.web import host

    cdp = PageCdp(window, retained, recorder,
                  lambda error, _task, step, _method: recorder.fail(step, type(error).__name__, str(error)))
    report: dict[str, object] = {}
    window.events.closing += held.closing
    status = _STATUS.replace("__PAUSE__", str(int(bound * 2500)))

    def close_when_held() -> None:
        if held.reached.wait(_WAIT_SECONDS):
            host._post_native_window_close(window)
        else:
            recorder.fail("restore", "NeverHeld")

    def requested(_value: object) -> None:
        Thread(target=close_when_held, daemon=True).start()
        cdp.evaluate(status, waited, "waiting")

    def waited(value: object) -> None:
        report["waiting"] = value
        host._post_native_window_close(window)
        cdp.evaluate(status.replace(str(int(bound * 2500)), "200"), asked_again, "asked-again")

    def asked_again(value: object) -> None:
        report["asked_again"] = value
        cdp.capture(screenshot, captured, "capture")

    def captured() -> None:
        report["capture"] = list(decode_png(screenshot))
        report["restoring"] = held.reached.is_set() and not held.release.is_set()
        recorder.complete(report)

    cdp.evaluate(_REQUEST, requested, "request")


class _ExitQueue(_Queue):
    def wait_for_scan(self, context: object) -> None:
        # Keep the scan running until the real shutdown requests cancellation.
        deadline = time.monotonic() + _WAIT_SECONDS
        while time.monotonic() < deadline:
            context.checkpoint()
            time.sleep(0.01)
        raise TimeoutError("scan not canceled on exit")


def _answer(owner: int, button_id: int, evidence: Path) -> None:
    user32 = native._user32()
    deadline = native.scenario_deadline(40)
    while True:
        time.sleep(min(0.025, deadline.remaining()))
        for hwnd in native._enumerate_windows():
            if (native._window_process_id(hwnd) != os.getpid()
                    or native._window_owner(hwnd) != owner
                    or native._window_class(hwnd) != "#32770"
                    or not native._is_window_visible(hwnd)):
                continue
            text = native.dialog_text(hwnd)
            evidence.write_text(text, encoding="utf-8")
            button = user32.GetDlgItem(hwnd, button_id)
            if ("Close NamiSync?" not in text or not button
                    or native._window_process_id(button) != os.getpid()):
                raise AssertionError("unexpected native prompt")
            if not user32.PostMessageW(button, native._BM_CLICK, 0, 0):
                raise RuntimeError("could not answer the close prompt")
            while native._is_window(hwnd):
                time.sleep(min(0.025, deadline.remaining()))
            return


def _drive_exit(window: object, queue: _ExitQueue, recorder: StepRecorder,
                retained: list[object], evidence: Path) -> None:
    from System import Action

    cdp = PageCdp(window, retained, recorder,
                  lambda error, _task, step, _method: recorder.fail(step, type(error).__name__, str(error)))
    handle = int(window.native.Handle.ToInt64())
    page = int(window.native.browser.webview.Handle.ToInt64())

    def script(body: str) -> str:
        return "(async () => {" + _COMMITMENT_HELPERS + body + "})()"

    def stayed() -> None:
        cdp.evaluate(script(r"""
  await until(() => title() === "Execution paused, not started" && settled()
    && usable(control("pause-resume")), "held execution after Stay");
  const {listTasks} = await import("./bridge.js");
  const [execution] = (await listTasks()).tasks;
  return {...facts(), session: execution.session_id};
"""), lambda value: recorder.complete({"held": value, "scan": queue.sessions[0]}), "held")

    def close() -> None:
        try:
            if native._window_process_id(handle) != os.getpid():
                raise RuntimeError("close target is not the host window")
            native.close_window(handle)
            native.close_window(handle)
            _answer(handle, 7, evidence / "stay.txt")  # IDNO
            deadline = native.scenario_deadline(30)
            user32 = native._user32()
            while not user32.IsWindowEnabled(page):
                time.sleep(min(0.025, deadline.remaining()))
            show = Action(stayed)
            retained.append(show)
            window.native.BeginInvoke(show)
            _answer(handle, 6, evidence / "confirm.txt")  # IDYES
        except Exception as error:
            recorder.fail("dialog", type(error).__name__, str(error))

    cdp.evaluate(script(_COMMITMENT_STEPS[0][1]),
                 lambda _: Thread(target=close, daemon=True).start(), "queue")


def main() -> int:
    parser = argparse.ArgumentParser()
    for name in ("--data-dir", "--evidence-dir"):
        parser.add_argument(name, required=True, type=Path)
    parser.add_argument("--target", type=Path)
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--handler-bound", type=float)
    parser.add_argument("--mutex", required=True)
    parser.add_argument("--title", required=True)
    arguments = parser.parse_args()
    recorder = StepRecorder(EvidencePaths(arguments.evidence_dir.resolve()))
    try:
        from namisync.interfaces.web import host
        from namisync.interfaces.web.bridge import BridgeDispatcher
        from namisync.interfaces.web.host import DesktopInstanceIdentity
        from namisync.interfaces.web.paths import AppPaths

        retained: list[object] = []
        with ExitStack() as stack:
            if arguments.target:
                queue = _ExitQueue(arguments.target.with_name("source"), ("first",), arguments.target)
                stack.enter_context(headed_command_extension(host, lambda *_: {}, seed_tasks=queue.bind))
                stack.enter_context(recorder.attach(host, retained, lambda window: _drive_exit(
                    window, queue, recorder, retained, arguments.evidence_dir,
                )))
            else:
                BridgeDispatcher.wait_for_handlers.__defaults__ = (arguments.handler_bound,)
                held = _HeldRestore(arguments.backup)
                stack.enter_context(headed_command_extension(host, held.extension))
                stack.enter_context(recorder.attach(host, retained, lambda window: _drive(
                    window, held, recorder, retained, arguments.handler_bound, arguments.screenshot,
                )))
            code = host.run_desktop(
                AppPaths.from_root(arguments.data_dir),
                DesktopInstanceIdentity(arguments.mutex, arguments.title),
                startup_error=lambda message: recorder.fail("startup", "DesktopStartupError", message),
            )
        recorder.finish(code, True)
        return code
    except BaseException as error:
        recorder.fail("child", type(error).__name__, str(error))
        recorder.finish(1, False)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
