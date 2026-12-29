"""M2-B10a: Stop for scans and planning, from the desktop command to volume custody."""

from __future__ import annotations

import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

import namisync.workflows.runtime as runtime_module
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_port import TaskUnavailableError
from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
from namisync.interfaces.web.commands import production_command_specs
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext
from namisync.interfaces.web.slots import FolderSlotTable
from namisync.modules.scanner import WalkingScanner
from namisync.workflows import LocationCandidate

from tests.interfaces.web._drain_fixtures import (
    _publish_terminal, _registry, _release_terminal, _start, _wait_terminal_snapshot,
)


WAIT_SECONDS = 20.0


def _dispatcher(registry: TaskRegistry) -> BridgeDispatcher:
    return BridgeDispatcher(
        document=SimpleNamespace(require_trusted=lambda: None),
        commands=production_command_specs(
            picker=lambda: None, slots=FolderSlotTable(), service=object(), registry=registry, cosmetics=object(),
            shell_ready=lambda _generation: None,
            readiness_echo=lambda _generation, _challenge: False,
        ),
        admit=lambda _name: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 7)),
    )


def _call(dispatcher: BridgeDispatcher, command: str, payload: object) -> dict[str, object]:
    """One real request through envelope admission, ingress, handler and projection."""

    response = dispatcher.dispatch(json.dumps({
        "schema_version": 1, "request_id": "a1" * 16, "command": command, "payload": payload,
    }))
    return response["result"] if response["ok"] else {"error": response["error"]["code"]}


class _Gate:
    """Holds one call of a step until the test lets it go."""

    def __init__(self) -> None:
        self.entered, self.go = Event(), Event()
        self.armed = True

    def hold(self) -> None:
        if self.armed:
            self.armed = False
            self.entered.set()
            assert self.go.wait(WAIT_SECONDS)


class _Desktop:
    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
        self.source, self.target = folder / "source", folder / "target"
        self.source.mkdir()
        self.target.mkdir()
        (self.source / "a.txt").write_text("alpha", encoding="utf-8")
        self.gate = gate = _Gate()
        self.released: list[str] = []

        def held(call, *, when=lambda *_args: True, after=False):
            def run(*args, **kwargs):
                if not after and when(*args):
                    gate.hold()
                result = call(*args, **kwargs)
                if after and when(*args):
                    gate.hold()
                return result
            return run

        if step in {"source", "target"}:
            root = str(getattr(self, step)).casefold()
            monkeypatch.setattr(WalkingScanner, "scan", held(
                WalkingScanner.scan, when=lambda _self, scanned, *_rest: scanned.path.casefold().endswith(root[2:])))
        elif step == "planner":
            monkeypatch.setattr(runtime_module, "plan", held(runtime_module.plan))
        elif step == "before-save":
            monkeypatch.setattr(runtime_module, "preflight", held(runtime_module.preflight, after=True))
        else:
            assert step == "save"
            save = runtime_module.LocalWorkflowRuntime.save_plan
            monkeypatch.setattr(runtime_module.LocalWorkflowRuntime, "save_plan", held(save))
        self.service = NamiSyncService(folder / "ledger.db", folder / "history.db")
        self.registry = TaskRegistry(self.service)
        self.bridge = _dispatcher(self.registry)
        dispatcher = self.service._dispatcher
        release = dispatcher._release_custody

        def count(key, resources):
            if key in dispatcher._leases:
                self.released.append(str(key.session_id))
            return release(key, resources)

        monkeypatch.setattr(dispatcher, "_release_custody", count)

    def plan(self, command_id: str):
        return _start(self.registry, command_id, source=str(self.source), target=str(self.target))

    def stop(self, start) -> dict[str, object]:
        return _call(self.bridge, "cancel_task_session", {
            "task_id": start.task_id, "session_id": start.session_id})

    def ended(self, start) -> str:
        return _wait_terminal_snapshot(self.registry, start.task_id, start.session_id)["session_state"]


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest):
    value = _Desktop(tmp_path, monkeypatch, request.param)
    try:
        yield value
    finally:
        value.gate.go.set()
        value.service.close()


@pytest.mark.parametrize("desktop", ("source", "target", "planner", "before-save"), indirect=True)
def test_a_stop_cancels_the_session_publishes_no_plan_and_frees_the_folders(desktop: _Desktop) -> None:
    start = desktop.plan("4" * 32)
    assert desktop.gate.entered.wait(WAIT_SECONDS)

    assert desktop.stop(start) == {
        "code": "accepted", "session_id": start.session_id, "before": "running", "after": "canceling",
        "detail": "cancellation requested", "accepted": True,
    }
    # A replay finds the stop already under way.
    again = desktop.stop(start)
    assert (again["accepted"], again["before"], again["after"]) == (False, "canceling", "canceling")
    # The folders stay held while the stopped work still runs: the next start on them waits.
    following = desktop.plan("5" * 32)
    assert desktop.released == []
    assert desktop.service._dispatcher.get(following.session_id).state.value == "pending"

    desktop.gate.go.set()
    assert desktop.ended(start) == "canceled"
    assert desktop.ended(following) == "completed"
    assert desktop.released.count(start.session_id) == 1

    _release_terminal(desktop.registry, start.task_id, start.session_id)
    assert "error" in _call(desktop.bridge, "open_plan_view", {"task_id": start.task_id})
    with pytest.raises(KeyError):
        desktop.service._runtime.get_plan(start.request_id)
    # The task keeps the Setup it was started with; a plan session writes no History, stopped or not.
    setup = desktop.registry.read_task_setup(start.task_id)
    assert (setup.setup_state, setup.source.display, setup.target.display) == (
        "frozen", str(desktop.source), str(desktop.target))
    assert desktop.service.list_history() == ()
    # The folders are free again: the plan that waited can be reviewed.
    _release_terminal(desktop.registry, following.task_id, following.session_id)
    assert _call(desktop.bridge, "open_plan_view", {"task_id": following.task_id})["disposition"] == "opened"


@pytest.mark.parametrize("desktop", ("save",), indirect=True)
def test_a_late_stop_leaves_the_finished_plan_as_it_was(desktop: _Desktop) -> None:
    start = desktop.plan("4" * 32)
    assert desktop.gate.entered.wait(WAIT_SECONDS)
    # Accepted, but the save had begun: the plan wins.
    assert desktop.stop(start)["accepted"] is True
    desktop.gate.go.set()
    assert desktop.ended(start) == "completed"
    assert desktop.released.count(start.session_id) == 1

    finished = desktop.stop(start)
    assert (finished["accepted"], finished["before"], finished["after"]) == (False, "completed", "completed")
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    gone = {"code": "not-found", "session_id": start.session_id, "before": None, "after": None,
            "detail": "This task has already finished.", "accepted": False}
    assert desktop.stop(start) == gone
    assert desktop.stop(start) == gone
    assert _call(desktop.bridge, "open_plan_view", {"task_id": start.task_id})["disposition"] == "opened"

    assert desktop.registry.request_task_close(start.task_id, start.session_id).disposition == "closed"
    assert desktop.stop(start) == gone


@pytest.mark.parametrize("desktop", ("planner",), indirect=True)
@pytest.mark.parametrize("close_first", (False, True), ids=("stop-then-close", "close-then-stop"))
def test_stop_and_close_share_one_cancellation(desktop: _Desktop, close_first: bool) -> None:
    start = desktop.plan("4" * 32)
    assert desktop.gate.entered.wait(WAIT_SECONDS)
    close = lambda: desktop.registry.request_task_close(start.task_id, start.session_id).disposition
    if close_first:
        assert close() == "pending"
        assert desktop.stop(start)["accepted"] is False
    else:
        assert desktop.stop(start)["accepted"] is True
        assert close() == "pending"
    desktop.gate.go.set()
    assert desktop.ended(start) == "canceled"
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    assert close() == "closed"
    assert desktop.released.count(start.session_id) == 1


@pytest.mark.parametrize("desktop", ("source",), indirect=True)
def test_a_stopped_inventory_scan_records_a_canceled_run(desktop: _Desktop) -> None:
    root = str(desktop.source)

    def scan(command_id: str):
        shell = desktop.registry.create_task_shell(f"e{command_id[1:]}")
        return desktop.registry.start_setup_inventory(
            shell.task_id, LocationCandidate.literal(root), command_id=command_id, wire_intent=("start-inventory", root))

    start = scan("4" * 32)
    assert desktop.gate.entered.wait(WAIT_SECONDS)
    assert desktop.stop(start)["accepted"] is True
    desktop.gate.go.set()
    assert desktop.ended(start) == "canceled"
    assert desktop.released.count(start.session_id) == 1
    assert [(run.activity_kind, run.current_state) for run in desktop.service.list_history()] == [("inventory", "canceled")]
    _release_terminal(desktop.registry, start.task_id, start.session_id)
    assert _call(desktop.bridge, "open_inventory_view", {"task_id": start.task_id}) == {"error": "task_unavailable"}
    assert desktop.ended(scan("5" * 32)) == "completed"


def test_the_stop_reaches_only_the_current_scan_or_planning_session() -> None:
    registry, service = _registry()
    start = _start(registry)
    stops = lambda: [call for call in service.lifecycle_calls if call[0] == "cancel_task_session"]
    for task_id, session_id in (("task-" + "f" * 32, start.session_id), (start.task_id, "f" * 32)):
        assert registry.cancel_task_session(task_id, session_id) is None
    assert stops() == []
    assert registry.cancel_task_session(start.task_id, start.session_id).accepted is True
    assert stops() == [("cancel_task_session", start.task_id, start.session_id)]

    _publish_terminal(registry, start)
    _release_terminal(registry, start.task_id, start.session_id)
    assert registry.cancel_task_session(start.task_id, start.session_id) is None
    execution = registry.start_execution(
        start.task_id, request_id=start.request_id, expected_revision=0, destructive_acknowledged=False,
        command_id="5" * 32, wire_intent=(start.task_id, start.request_id, 0, False),
    )
    # An execution keeps its own controls.
    with pytest.raises(TaskUnavailableError):
        registry.cancel_task_session(start.task_id, execution.session_id)
    assert len(stops()) == 1


@pytest.mark.parametrize("finished", (True, False))
def test_a_session_gone_under_the_stop_is_late_only_once_it_finished(finished: bool) -> None:
    registry, service = _registry()
    start = _start(registry)

    def gone(task_id: str, session_id: str) -> object:
        if finished:
            _publish_terminal(registry, start)
        raise TaskUnavailableError("task is unavailable")

    service.cancel_task_session = gone
    if finished:
        assert registry.cancel_task_session(start.task_id, start.session_id) is None
    else:
        with pytest.raises(TaskUnavailableError):
            registry.cancel_task_session(start.task_id, start.session_id)
