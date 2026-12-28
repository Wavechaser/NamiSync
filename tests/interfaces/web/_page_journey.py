"""Installed page journeys. The child reports observations, the parent judges them."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterator
from unittest.mock import patch

from _headed_cdp import NativeCdp, decode_png, on_background_page_loaded
from _headed_evidence import EvidencePaths, EvidencePublisher, EvidenceReader, require_host_final
from _headed_native import (
    ScenarioDeadline, clean_child_environment, close_window, start_headed_process,
    terminate_process_tree, wait_for_initial_evidence, wait_for_process, wait_for_window,
)

if TYPE_CHECKING:
    from tests.conftest import HeadedInstalledWheel


@contextmanager
def installed_page(
    installed: HeadedInstalledWheel, args: tuple[object, ...], title: str,
    evidence: Path, deadline: ScenarioDeadline,
) -> Iterator[tuple[int, dict[str, object]]]:
    reader = EvidenceReader(EvidencePaths(evidence))
    process = start_headed_process(args, cwd=installed.root, environment=clean_child_environment(), deadline=deadline)
    window = None
    closed = False
    primary: BaseException | None = None
    try:
        window = wait_for_window(process, title, deadline=deadline)
        milestone, initial = wait_for_initial_evidence(reader, process, deadline=deadline)
        if milestone == "failure":
            primary = AssertionError(f"{title} child failed: {initial}")
        else:
            if milestone != "ready":
                raise AssertionError(f"Unexpected page milestone: {milestone}")
            runtime = initial["runtime"]
            if Path(runtime["executable"]) != installed.python.resolve():
                raise AssertionError(f"Wrong installed interpreter: {runtime}")
            package = installed.root / "Lib/site-packages/namisync/__init__.py"
            if Path(runtime["namisync_file"]) != package.resolve():
                raise AssertionError(f"Wrong installed package: {runtime}")
            yield window, initial
        close_window(window)
        closed = True
        completed = wait_for_process(process, deadline=deadline)
        final = reader.read_final()
        if final is None or not require_host_final(final, exit_code=completed.returncode):
            raise AssertionError(f"{title} did not return from the host: {final}")
        reader.assert_consistent(require_final=True)
        if completed.returncode != 0:
            raise AssertionError(f"{title} exited with {completed.returncode}")
    except BaseException as error:
        if primary is not None:
            raise primary from error
        primary = error
        raise
    finally:
        try:
            try:
                if window is not None and not closed and process.poll() is None:
                    close_window(window)
            finally:
                terminate_process_tree(process, deadline=deadline)
        except BaseException as cleanup:
            if primary is None:
                raise
            primary.add_note(f"Page journey cleanup also failed: {type(cleanup).__name__}")
    if primary is not None:
        raise primary


class PageRecorder:
    def __init__(self, paths: EvidencePaths) -> None:
        self.publisher = EvidencePublisher(paths)
        self.lock = threading.Lock()
        self.settled = False

    def complete(self, report: dict[str, object]) -> None:
        with self.lock:
            if self.settled:
                return
            import namisync
            self.publisher.publish_ready({"report": report, "runtime": {
                "executable": str(Path(sys.executable).resolve()),
                "namisync_file": str(Path(namisync.__file__).resolve()),
                "versions": {name: importlib.metadata.version(name)
                             for name in ("namisync", "pywebview", "pythonnet")},
            }})
            self.settled = True

    def failure(self, payload: dict[str, object]) -> bool:
        with self.lock:
            if self.settled:
                return False
            self.publisher.publish_failure(payload)
            self.settled = True
            return True

    def fail(self, stage: str, reason: str) -> None:
        self.failure({"stage": stage, "reason": reason})

    def finish(self, code: int, returned: bool) -> None:
        if not self.settled:
            self.fail("child", "HostReturned")
        self.publisher.publish_final({"exit_code": code, "host_returned": returned})

    def attach(self, host: object, retained: list[object], drive: Callable[[object], None]):
        original = host._configure_window_appearance

        def configure(window: object, *args: object, **kwargs: object) -> object:
            controller = original(window, *args, **kwargs)
            def begin() -> None:
                if not self.settled:
                    drive(window)
            on_background_page_loaded(window, retained, begin,
                                      lambda error: self.fail("startup", type(error).__name__))
            return controller

        return patch.object(host, "_configure_window_appearance", configure)


class PageCdp(NativeCdp):
    """Stop queued page continuations even while failure diagnostics are pending."""

    def __init__(
        self, window: object, retained: list[object], recorder: PageRecorder,
        fail: Callable[[BaseException, object | None, str, str], None],
    ) -> None:
        native = window.native
        self.recorder = recorder
        self.failed = False

        def stop(*args: object) -> None:
            if not self.failed and not recorder.settled:
                self.failed = True
                fail(*args)

        super().__init__(native, native.browser.webview.CoreWebView2, retained, stop)

    def call(
        self, method: str, parameters: dict[str, object], then: Callable[[object], None], step: str,
    ) -> None:
        def proceed(result: object) -> None:
            if not self.failed and not self.recorder.settled:
                then(result)

        if not self.failed and not self.recorder.settled:
            super().call(method, parameters, proceed, step)


# --- a journey as a list of steps, each one script in the page ----------------


class StepRecorder(PageRecorder):
    def fail(self, stage: str, reason: str, detail: str = "") -> None:
        self.failure({"failure": {"stage": stage, "type": reason, "detail": detail[:2000]}})


# A step: its name in the report, its script and the screenshot to take after it.
# Its script reports an object, or asks the host for one thing only the host can
# do and reports nothing: {"click": {x, y}} or {"double": {x, y}}, trusted input
# there, {"key": key} for a trusted keystroke, or {"resize": [width, height]}
# for the window's logical outer size (owner_scale uses the form's sizing
# scale), or {"forced_colors": true} for high contrast.
PageStep = tuple[str, str, "str | None"]


def drive_page_steps(
    window: object, steps: tuple[PageStep, ...], script: Callable[[str, dict[str, object]], str],
    paths: dict[str, object], recorder: StepRecorder, retained: list[object], screenshots: Path,
) -> None:
    def fail(error: BaseException, _task: object | None, step: str, _method: str) -> None:
        recorder.fail(step, type(error).__name__, str(error))

    cdp = PageCdp(window, retained, recorder, fail)
    report: dict[str, object] = {"screenshots": {}, "window": []}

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
            for request, count in (("click", 1), ("double", 2)):
                if request in value:
                    click(value[request], count, lambda: run(index + 1), name)
                    return
            if "drag" in value:
                x, y = value["drag"]
                data = {"items": [], "files": [paths[key] for key in value["files"]], "dragOperationsMask": 1}

                def send(events: tuple[str, ...]) -> None:
                    if not events:
                        run(index + 1)
                        return
                    cdp.call("Input.dispatchDragEvent", {
                        "type": events[0], "x": x, "y": y, "data": data,
                    }, lambda _v: send(events[1:]), name + "-" + events[0])

                send(("dragEnter", "dragOver", "drop"))
                return
            if "resize" in value:
                resize(value["resize"], value.get("owner_scale") is True)
                run(index + 1)
                return
            if value.get("forced_colors") is True:
                cdp.call("Emulation.setEmulatedMedia", {
                    "features": [{"name": "forced-colors", "value": "active"}],
                }, lambda _v: run(index + 1), name)
                return
            if "key" in value:
                key = value["key"]
                code = {"Tab": 9, "Enter": 13, "Escape": 27, " ": 32, "End": 35, "Home": 36, "ArrowUp": 38, "ArrowDown": 40}[key]
                shared = {"key": key, "code": "Space" if key == " " else key,
                          "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code}
                down = {"type": "keyDown", "text": "\r"} if key == "Enter" else {"type": "rawKeyDown"}
                cdp.dispatch({**down, **shared}, lambda: cdp.dispatch(
                    {"type": "keyUp", **shared}, lambda: run(index + 1), name + "-up"), name + "-down")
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

        cdp.evaluate(script(body, paths), received, name)

    def resize(size: object, owner_scale: bool) -> None:
        # On the UI thread: CDP completions arrive there (NativeCdp).
        native = window.native
        scale = float(native._scale) if owner_scale else native.DeviceDpi / 96
        native.Width = int(size[0] * scale)
        native.Height = int(size[1] * scale)
        report["window"].append({"requested": list(size), "scale": scale,
                                 "outer": [int(native.Width), int(native.Height)]})

    def click(point: object, count: int, then: Callable[[], None], step: str) -> None:
        if type(point) is not dict or set(point) != {"x", "y"}:
            raise RuntimeError(f"{step} target is unavailable")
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


def run_page_steps(steps: tuple[PageStep, ...], script: Callable[[str, dict[str, object]], str]) -> int:
    """The child's whole run: the production host on the parent's data folder, driven by ``steps``."""

    parser = argparse.ArgumentParser()
    for name in ("--data-dir", "--evidence-dir", "--screenshot-dir"):
        parser.add_argument(name, required=True, type=Path)
    for name in ("--paths", "--mutex", "--title"):
        parser.add_argument(name, required=True)
    arguments = parser.parse_args()
    recorder = StepRecorder(EvidencePaths(arguments.evidence_dir.resolve()))
    try:
        from namisync.interfaces.web import host
        from namisync.interfaces.web.host import DesktopInstanceIdentity
        from namisync.interfaces.web.paths import AppPaths

        retained: list[object] = []
        with recorder.attach(host, retained, lambda window: drive_page_steps(
            window, steps, script, json.loads(arguments.paths), recorder, retained, arguments.screenshot_dir,
        )):
            code = host.run_desktop(
                AppPaths.from_root(arguments.data_dir),
                DesktopInstanceIdentity(arguments.mutex, arguments.title),
                startup_error=lambda _message: recorder.fail("startup", "DesktopStartupError"),
            )
        recorder.finish(code, True)
        return code
    except BaseException as error:
        recorder.fail("child", type(error).__name__, str(error))
        recorder.finish(1, False)
        return 1
