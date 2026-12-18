"""Installed page journeys. The child reports observations, the parent judges them."""

from __future__ import annotations

import importlib.metadata
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterator
from unittest.mock import patch

from _headed_cdp import NativeCdp, on_background_page_loaded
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
