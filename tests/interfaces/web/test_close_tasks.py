"""A bulk close: the registry rechecks every proposed task and closes the settled ones.

A single Close against a start of the same blank task is here too."""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import os
from dataclasses import replace
from datetime import datetime, timezone
import sqlite3
import subprocess
from pathlib import Path
from threading import Barrier, Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
import _winapi

import pytest

from namisync.core.evidence import RecordingStatus
from namisync.core.integrity import IntegrityMode
from namisync.core.recovery import RecoveryRefused
from namisync.core.session import Disposition, OperationResult, RunContext, SessionState
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_port import (
    TASK_EFFECT_CAPACITY, TaskCloseRequestView, TaskCloseView, TaskStartOutcome, TaskStartView,
    TaskUnavailableError,
)
from namisync.interfaces.web import drain
from namisync.interfaces.web.drain import TaskRegistry
from namisync.modules.scanner import WalkingScanner
from namisync.workflows import (
    EXECUTION_KIND, PLAN_KIND, LocationCandidate, execution_review, inventory,
)
from namisync.workflows.views import UnansweredFiles, operation_result_view
from tests.interfaces.web._drain_fixtures import (
    REQUEST, SESSION, SETUP_OPTIONS, _make_registry, _open_saved_tasks, _publish_terminal, _record, _release_terminal, _Service,
    _setup_folders, _start, _wait_terminal_snapshot,
)


WAIT_SECONDS = 20.0
CANCELED = OperationResult(SessionState.CANCELED, canceled=True)
COMPLETED = OperationResult(SessionState.COMPLETED)
FAILED = OperationResult(SessionState.FAILED)


def test_only_explicit_close_retires_reopened_setup_and_reconciles_its_commit(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    paths = tmp_path / "ledger.db", tmp_path / "history.db"
    recovery = tmp_path / "recovery.db"
    with NamiSyncService(*paths) as service:
        service.initialize_database_contracts()
        registry = TaskRegistry(service)
        _open_saved_tasks(service, registry, recovery)
        start = _start(registry, source=str(source), target=str(target))
        _wait_terminal_snapshot(registry, start.task_id, start.session_id)
        _release_terminal(registry, start.task_id, start.session_id)
    with NamiSyncService(*paths) as service:
        registry = TaskRegistry(service)
        store = _open_saved_tasks(service, registry, recovery)
        task_id = start.task_id
        before = store.read()
        for session in (None, start.session_id):
            assert registry.close_tasks(((task_id, session),)).tasks[0].disposition == "kept"
        with pytest.raises(TaskUnavailableError):
            registry.request_task_close(task_id, start.session_id)
        with pytest.raises(TaskUnavailableError):
            service.close_task_shell(task_id, lambda: pytest.fail("restored task treated as a shell"))
        commits = []

        def lose_ack(conn):
            commits.append(True)
            if len(commits) == 2:
                conn.commit()
            raise OSError("save interrupted")

        monkeypatch.setattr(store, "_commit", lose_ack)
        with pytest.raises(RecoveryRefused):
            registry.request_task_close(task_id, None)
        assert task_id in service._lifecycle._tasks and store.read() == before
        assert registry.read_task_setup(task_id).can_edit
        for _ in range(2):
            assert registry.request_task_close(task_id, None).disposition == "closed"
        assert len(commits) == 2 and not store.read()
        assert not service._lifecycle._tasks and not registry.list_tasks().tasks


def _ended_record(result: OperationResult, session_id: str = SESSION, kind: str = PLAN_KIND):
    return replace(
        _record(kind=kind), session_id=session_id, result=operation_result_view(result),
        state="canceled" if result.canceled else result.status.value)


class _Fake:
    """The registry over a scripted lifecycle, with a distinct id for every task."""

    def __init__(self, service: type[_Service] = _Service) -> None:
        tokens = iter(f"{value:032x}" for value in range(1, 1000))
        self.service = service(task_token=lambda: next(tokens))
        self.registry = _make_registry(self.service)
        self.commands = iter(f"{value:032x}" for value in range(0x1000, 0x9000))

    def shell(self) -> str:
        return self.registry.create_task_shell(next(self.commands)).task_id

    def started(self):
        return _start(self.registry, next(self.commands))

    def ended(self, result: OperationResult = CANCELED):
        """A planning task that ended so, and was released by the page."""

        start = self.started()
        _publish_terminal(self.registry, start, _ended_record(result))
        _release_terminal(self.registry, start.task_id, start.session_id)
        return start

    def close(self, *tasks) -> list[str]:
        """Close them together, and return what the bulk close did with each."""

        proposed = tuple(task if type(task) is tuple else (task, None) if type(task) is str
                         else (task.task_id, task.session_id) for task in tasks)
        result = self.registry.close_tasks(proposed)
        assert tuple((item.task_id, item.session_id) for item in result.tasks) == proposed
        return [item.disposition for item in result.tasks]

    def calls(self, name: str) -> list[str]:
        """The tasks this lifecycle operation was asked for, in order."""

        return [call[1] for call in self.service.lifecycle_calls if call[0] == name]

    def listed(self) -> set[str]:
        return {task.task_id for task in self.registry.list_tasks().tasks}


@contextmanager
def _thread(target):
    """Run it beside the block, and re-raise here what it raised."""

    outcome: list[object] = []

    def run() -> None:
        try:
            outcome.append(target())
        except BaseException as error:
            outcome.append(error)

    worker = Thread(target=run)
    worker.start()
    try:
        yield outcome
    finally:
        worker.join(WAIT_SECONDS)
        assert not worker.is_alive()


def test_one_command_closes_the_settled_tasks_and_keeps_the_rest_in_the_order_proposed() -> None:
    fake = _Fake()
    canceled, reviewed, failed = fake.ended(), fake.ended(COMPLETED), fake.ended(FAILED)
    running, shell, stale = fake.started(), fake.shell(), fake.ended()
    gone = fake.ended()
    fake.registry.request_task_close(gone.task_id, gone.session_id)
    fake.service.lifecycle_calls.clear()

    assert fake.close(
        reviewed, canceled, running, shell, failed, (stale.task_id, "9" * 32), (stale.task_id, None),
        gone, "task-" + "f" * 32, (shell, "9" * 32),
    ) == ["kept", "closed", "kept", "closed", "kept", "kept", "kept", "closed", "closed", "closed"]

    # What it kept it left alone: nothing was canceled, and each still closes by itself.
    assert [call[0] for call in fake.service.lifecycle_calls] == ["close_task", "close_task_shell"]
    assert fake.listed() == {start.task_id for start in (reviewed, running, failed, stale)}
    assert fake.registry.request_task_close(
        reviewed.task_id, reviewed.session_id).disposition == "closed"
    # A closed task leaves the tombstone a repeated Close reads.
    assert fake.registry.request_task_close(
        canceled.task_id, canceled.session_id) == TaskCloseRequestView(canceled.task_id, SESSION, "closed")
    assert fake.registry.request_task_close(shell, None).disposition == "closed"
    assert fake.calls("close_task") == [canceled.task_id, reviewed.task_id]


def test_an_ended_session_the_page_has_not_released_is_kept_and_not_canceled() -> None:
    fake = _Fake()
    start = fake.started()
    _publish_terminal(fake.registry, start, _ended_record(CANCELED))
    assert fake.close(start) == ["kept"]
    assert fake.service.lifecycle_calls == []


@pytest.mark.parametrize("execution,settled", [
    (COMPLETED, True), (CANCELED, True),
    (replace(CANCELED, disposition=Disposition.UNRUN), True),
    # Undecided for the page: a later Refresh does not settle these.
    (FAILED, False), (OperationResult(SessionState.REFUSED, disposition=Disposition.UNRUN), False),
    (replace(COMPLETED, audit=RecordingStatus.DEGRADED), False),
])
def test_a_retained_execution_has_to_be_settled_too(execution, settled) -> None:
    fake = _Fake()
    start = fake.ended()
    task = fake.registry._tasks[start.task_id]
    task.execution_terminal_record = _ended_record(execution, "b" * 32, EXECUTION_KIND)
    assert fake.close(start) == ["closed" if settled else "kept"]


@pytest.mark.parametrize("fact,value", [
    ("lost_inventory_audit", "scan"), ("scan_unread", True), ("terminal_record", None),
    ("unanswered", UnansweredFiles(differing={"A.TXT": None})),
    ("unanswered", UnansweredFiles(unjudged={"A.TXT": None})),
])
def test_a_doubt_keeps_a_task_whose_last_outcome_was_settled(fact, value) -> None:
    fake = _Fake()
    start = fake.ended()
    setattr(fake.registry._tasks[start.task_id], fact, value)
    assert fake.close(start) == ["kept"]


def test_a_task_that_a_start_or_replacement_holds_is_kept_without_waiting() -> None:
    fake = _Fake()
    ended, shell = fake.ended(), fake.shell()
    for task_id in (ended.task_id, shell):
        fake.registry._tasks[task_id].transition = True
    began = monotonic()
    assert fake.close(ended, shell) == ["kept", "kept"]
    assert monotonic() - began < 1
    for task_id in (ended.task_id, shell):
        fake.registry._tasks[task_id].transition = False
    fake.registry._tasks[ended.task_id].retiring = True
    fake.registry._tasks[shell].closing = True
    assert fake.close(ended, shell) == ["kept", "kept"]


def test_one_failed_close_leaves_the_others_and_only_its_own_close_retries_it(caplog) -> None:
    class Failing(_Service):
        failing: tuple[str, ...] = ()

        def close_task(self, task_id, session_id, delivery, detach):
            if task_id in self.failing:
                raise OSError("secret")
            return super().close_task(task_id, session_id, delivery, detach)

        def close_task_shell(self, task_id, detach):
            if task_id in self.failing:
                raise OSError("secret")
            return super().close_task_shell(task_id, detach)

    fake = _Fake(Failing)
    first, broken, shell, last = fake.ended(), fake.ended(), fake.shell(), fake.ended()
    fake.service.failing = (broken.task_id, shell)
    assert fake.close(first, broken, shell, last) == ["closed", "failed", "failed", "closed"]
    assert fake.listed() == {broken.task_id, shell}
    assert "secret" not in caplog.text

    fake.service.failing = ()
    # As after a failed single Close, the ended task is left only its own Close.
    assert fake.close(broken, shell) == ["kept", "closed"]
    assert fake.registry.request_task_close(broken.task_id, broken.session_id).disposition == "closed"


def test_shutdown_midway_keeps_the_rest() -> None:
    class Closing(_Service):
        def close_task(self, task_id, session_id, delivery, detach):
            result = super().close_task(task_id, session_id, delivery, detach)
            if len([call for call in self.lifecycle_calls if call[0] == "close_task"]) == 2:
                registry.begin_close()
            return result

    fake = _Fake(Closing)
    registry = fake.registry
    tasks = [fake.ended() for _ in range(4)]
    shell = fake.shell()
    assert fake.close(*tasks, shell) == ["closed", "closed", "kept", "kept", "kept"]
    assert len(fake.calls("close_task")) == 2 and fake.calls("close_task_shell") == []
    assert not any(registry._tasks[task.task_id].retiring for task in tasks[2:])


def test_a_task_is_claimed_in_the_same_hold_that_found_it_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    class Watched:
        def __init__(self, condition) -> None:
            self._condition = condition

        def __enter__(self):
            return self._condition.__enter__()

        def __exit__(self, *error):
            events.append("let go")
            return self._condition.__exit__(*error)

        def __getattr__(self, name: str):
            return getattr(self._condition, name)

    fake = _Fake()

    def watch(name: str, event: str) -> None:
        step = getattr(fake.registry, name)

        def run(*args):
            events.append(event)
            return step(*args)

        monkeypatch.setattr(fake.registry, name, run)

    ended, shell = fake.ended(), fake.shell()
    for task_id in (ended.task_id, shell):
        task = fake.registry._tasks[task_id]
        task.condition = Watched(task.condition)
    watch("_safe_to_close_locked", "judged")
    watch("_retire_task_locked", "claimed")
    watch("_claim_shell_locked", "claimed")
    for task in (ended, shell):
        events.clear()
        assert fake.close(task) == ["closed"]
        assert events[:2] == ["judged", "claimed"]


def test_a_start_and_a_bulk_close_of_one_blank_task_never_both_win() -> None:
    class Held(_Service):
        def __init__(self, **kwargs) -> None:
            super().__init__(**kwargs)
            self.closing, self.finish = Event(), Event()

        def close_task_shell(self, task_id, detach):
            self.closing.set()
            assert self.finish.wait(WAIT_SECONDS)
            return super().close_task_shell(task_id, detach)

    def begin(fake: _Fake, shell: str):
        return fake.registry.start_setup_plan(
            shell, LocationCandidate.literal("source"), LocationCandidate.literal("target"),
            SETUP_OPTIONS, command_id=next(fake.commands), wire_intent=("start-plan", shell))

    # Start first: the close keeps the task while the start is still at work.
    fake = _Fake(Held)
    shell = fake.shell()
    fake.service.release_start.clear()
    fake.service.start_entered.clear()
    with _thread(lambda: begin(fake, shell)) as outcome:
        assert fake.service.start_entered.wait(WAIT_SECONDS)
        assert fake.close(shell) == ["kept"]
        fake.service.release_start.set()
    assert outcome == [TaskStartView(shell, REQUEST, SESSION)]
    assert not fake.service.closing.is_set() and fake.listed() == {shell}

    # Close first: the start is refused and submits nothing.
    fake = _Fake(Held)
    shell = fake.shell()
    with _thread(lambda: fake.close(shell)) as outcome:
        assert fake.service.closing.wait(WAIT_SECONDS)
        with pytest.raises(TaskUnavailableError):
            begin(fake, shell)
        fake.service.finish.set()
    assert outcome == [["closed"]] and fake.service.start_calls == [] and fake.listed() == set()


def test_a_replacement_and_a_bulk_close_of_one_task_never_both_win() -> None:
    child = "task-" + "c" * 32

    class Held(_Service):
        def __init__(self, **kwargs) -> None:
            super().__init__(**kwargs)
            self.replacing, self.replace = Event(), Event()
            self.closing, self.finish = Event(), Event()
            self.finish.set()

        def start_task_replacement(self, *_args, delivery_factory, **_kwargs):
            self.replacing.set()
            assert self.replace.wait(WAIT_SECONDS)
            delivery_factory(child)
            return TaskStartOutcome(
                TaskStartView(child, REQUEST, SESSION), PLAN_KIND, _setup_folders("source", "target"))

        def close_task(self, task_id, session_id, delivery, detach):
            self.closing.set()
            assert self.finish.wait(WAIT_SECONDS)
            return super().close_task(task_id, session_id, delivery, detach)

    def begin(fake: _Fake, start):
        return fake.registry.start_replacement(
            start.task_id, start.session_id, None, None, accept_loss=False,
            command_id=next(fake.commands), wire_intent=("replace", start.task_id))

    # Replacement first: the bulk close keeps the task, and the replacement closes it.
    fake = _Fake(Held)
    start = fake.ended()
    with _thread(lambda: begin(fake, start)) as outcome:
        assert fake.service.replacing.wait(WAIT_SECONDS)
        assert fake.close(start) == ["kept"]
        fake.service.replace.set()
    assert outcome == [TaskStartView(child, REQUEST, SESSION)]
    assert fake.calls("close_task") == [start.task_id] and fake.listed() == {child}

    # Close first: the replacement is refused and starts nothing.
    fake = _Fake(Held)
    start = fake.ended()
    fake.service.finish.clear()
    with _thread(lambda: fake.close(start)) as outcome:
        assert fake.service.closing.wait(WAIT_SECONDS)
        with pytest.raises(TaskUnavailableError):
            begin(fake, start)
        fake.service.finish.set()
    assert outcome == [["closed"]] and not fake.service.replacing.is_set() and fake.listed() == set()


def test_a_bulk_and_a_single_close_of_one_task_close_it_once() -> None:
    class Held(_Service):
        def __init__(self, **kwargs) -> None:
            super().__init__(**kwargs)
            self.before, self.detached = Event(), Event()
            self.detach_now, self.finish = Event(), Event()

        def close_task(self, task_id, session_id, delivery, detach):
            self.before.set()
            assert self.detach_now.wait(WAIT_SECONDS)
            result = super().close_task(task_id, session_id, delivery, detach)
            self.detached.set()
            assert self.finish.wait(WAIT_SECONDS)
            return result

    def single(fake: _Fake, start) -> TaskCloseView:
        return fake.registry.close_task(start.task_id, start.session_id)

    # Single first: kept while it is at work, closed once its slot is free.
    fake = _Fake(Held)
    start = fake.ended()
    with _thread(lambda: single(fake, start)) as first:
        assert fake.service.before.wait(WAIT_SECONDS)
        assert fake.close(start) == ["kept"]
        fake.service.detach_now.set()
        assert fake.service.detached.wait(WAIT_SECONDS)
        with _thread(lambda: fake.close(start)) as second:
            sleep(0.1)
            assert second == []
            fake.service.finish.set()
    assert first == [TaskCloseView(start.task_id, SESSION)] and second == [["closed"]]
    assert fake.calls("close_task") == [start.task_id]

    # Bulk first: the single Close waits for it and answers closed.
    fake = _Fake(Held)
    start = fake.ended()
    with _thread(lambda: fake.close(start)) as first:
        assert fake.service.before.wait(WAIT_SECONDS)
        with _thread(lambda: single(fake, start)) as second:
            fake.service.detach_now.set()
            fake.service.finish.set()
    assert first == [["closed"]] and second == [TaskCloseView(start.task_id, SESSION)]
    assert fake.calls("close_task") == [start.task_id]


def test_unordered_closes_of_the_same_tasks_detach_each_once() -> None:
    fake = _Fake()
    for _ in range(40):
        ended, shell = fake.ended(), fake.shell()
        gate = Barrier(3)

        def bulk():
            gate.wait(WAIT_SECONDS)
            return fake.close(ended, shell)

        def single():
            gate.wait(WAIT_SECONDS)
            return fake.registry.request_task_close(ended.task_id, ended.session_id).disposition

        with _thread(bulk) as first, _thread(bulk) as second, _thread(single) as third:
            pass
        assert third == ["closed"]
        for outcome in (*first, *second):
            assert set(outcome) <= {"closed", "kept"}
        assert fake.listed() == set()
    assert set(Counter(fake.calls("close_task")).values()) == {1}
    assert set(Counter(fake.calls("close_task_shell")).values()) == {1}


class _Real:
    """The registry over the real service and databases."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.folder = folder
        self.ids = iter(f"{value:032x}" for value in range(0x1000, 0x100000))
        self.entered, self.go = Event(), Event()
        # Whose scans wait for ``go``, and whose fail.
        self.held, self.broken = "held", "broken"
        scan = WalkingScanner.scan

        def scanned(scanner, root, *args, **kwargs):
            name = Path(root.path).name
            if name == self.broken:
                raise OSError("injected")
            if name == self.held:
                self.entered.set()
                assert self.go.wait(WAIT_SECONDS)
            return scan(scanner, root, *args, **kwargs)

        monkeypatch.setattr(WalkingScanner, "scan", scanned)
        for name in ("source", "target", "other", "broken", "held"):
            (folder / name).mkdir()
        (folder / "source" / "a.txt").write_text("a", encoding="utf-8")
        self.service = NamiSyncService(folder / "ledger.db", folder / "history.db")
        self.service.initialize_database_contracts()
        self.registry = TaskRegistry(self.service)
        # Whether History now loses every event of the sessions that start.
        self.degraded = False
        history = self.service._dispatcher._audit_factory

        def audit(record):
            observer = history(record)
            if not self.degraded:
                return observer

            def lose(_envelope):
                raise OSError("history write failed")

            return SimpleNamespace(**{
                name: getattr(observer, name) for name in dir(observer) if not name.startswith("_")
            } | {"on_event": lose})

        self.service._dispatcher._audit_factory = audit

    def occupied(self) -> int:
        lifecycle = self.service._lifecycle
        return len(lifecycle._tasks) + len(lifecycle._retired_slots)

    def shell(self) -> str:
        return self.registry.create_task_shell(next(self.ids)).task_id

    def begin_scan(self, name: str = "source", shell: str | None = None):
        shell = shell or self.shell()
        return self.registry.start_setup_inventory(
            shell, LocationCandidate.literal(str(self.folder / name)),
            command_id=next(self.ids), wire_intent=("start-inventory", shell))

    def ended(self, start, state: str = "completed"):
        assert _wait_terminal_snapshot(
            self.registry, start.task_id, start.session_id)["session_state"] == state
        _release_terminal(self.registry, start.task_id, start.session_id)
        return start

    def scanned(self):
        return self.ended(self.begin_scan())

    def scanned_target(self):
        """A new task of the target, which has it view."""

        start = self.ended(self.begin_scan("target"))
        self.registry.open_inventory_view(start.task_id)
        return start

    def planned(self, target: str = "target"):
        return self.ended(_start(
            self.registry, next(self.ids), source=str(self.folder / "source"), target=str(self.folder / target)))

    def begin_execution(self, plan):
        return self.registry.start_execution(
            plan.task_id, request_id=plan.request_id, expected_revision=0, destructive_acknowledged=False,
            command_id=next(self.ids), wire_intent=("execute", plan.task_id))

    def executed(self, plan, state: str = "completed"):
        return self.ended(self.begin_execution(plan), state)

    def refreshed(self, start, name: str | None = None):
        """Scan the location again, or only the file or folder of this name."""

        return self.ended(self.begin_refresh(start, name))

    def begin_refresh(self, start, name: str | None = None):
        view = self.registry.open_inventory_view(start.task_id)
        return self.registry.refresh_inventory(
            start.task_id, view["request_id"], expected_revision=view["view_revision"],
            node_id=None if name is None else next(
                node.node_id for node in self.registry._inventory_views[start.task_id].projection.nodes
                if node.rel_path == name),
            command_id=next(self.ids), wire_intent=("refresh", start.task_id))

    def begin_check(self, start, mode: str, name: str | None = None, scope: str = "selected"):
        """Check every file of the task, or only the file of this name."""

        view = self.registry.open_inventory_view(start.task_id)
        root = self.registry.set_inventory_selection(
            start.task_id, view["request_id"], expected_revision=view["view_revision"], node_id=None,
            selected=name is None)
        view = root if name is None else self.registry.set_inventory_selection(
            start.task_id, view["request_id"], expected_revision=root["view_revision"], node_id=next(
                node.node_id for node in self.registry._inventory_views[start.task_id].projection.nodes
                if node.rel_path == name), selected=True)
        return self.registry.start_inventory_integrity(
            start.task_id, view["request_id"], expected_revision=view["view_revision"], mode=mode, scope=scope,
            accept_current_evidence=mode == "rebaseline", command_id=next(self.ids),
            wire_intent=(mode, start.task_id))

    def verified(self, start, name: str | None = None, scope: str = "selected"):
        return self.ended(self.begin_check(start, "verify", name, scope))

    def result(self, start):
        return self.registry._tasks[start.task_id].terminal_record.result

    def released(self, start):
        """End it as ``ended`` does, and return what its release told the page."""

        assert _wait_terminal_snapshot(
            self.registry, start.task_id, start.session_id)["session_state"] == "completed"
        view = _release_terminal(self.registry, start.task_id, start.session_id)
        listed, = (task for task in self.registry.list_tasks().tasks if task.task_id == start.task_id)
        # A repeated release repeats the fact.
        assert view == self.registry.release_terminal_session(
            start.task_id, start.session_id,
            self.registry._tasks[start.task_id].presentation_state.revision)
        assert (view.scan_unread, view.check_unanswered, view.mismatch_cleared) == (
            listed.scan_unread, listed.check_unanswered, listed.mismatch_cleared)
        return view

    def unanswered(self, start) -> bool:
        """What the page's task list says of it."""

        listed, = (task for task in self.registry.list_tasks().tasks if task.task_id == start.task_id)
        return listed.check_unanswered

    def baselined(self):
        """A task that has taken a baseline of the target's a.txt and b.txt."""

        for name in ("a.txt", "b.txt"):
            (self.folder / "target" / name).write_text(name[0], encoding="utf-8")
        return self.ended(self.begin_check(self.ended(self.begin_scan("target")), "baseline"))

    def spoil(self, finding: str, name: str = "a.txt"):
        """Make a Verify find this of the target's file; return what puts it right."""

        file, away = self.folder / "target" / name, self.folder / f"away-{name}"
        if finding == "mismatched":
            self.rewrite(name, "x")
            return lambda: self.rewrite(name, name[0])
        if finding == "modified":
            stat = file.stat()
            file.write_text("longer", encoding="utf-8")

            def restore() -> None:
                file.write_text(name[0], encoding="utf-8")
                os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))

            return restore
        if finding == "missing":
            file.rename(away)
            return lambda: away.rename(file)
        # Held open by something that shares it with no one, so a scan still sees it.
        handle = _winapi.CreateFile(str(file), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
        return lambda: _winapi.CloseHandle(handle)

    def found(self, start, finding: str, name: str = "a.txt"):
        """A Verify of only this file finds this; return the check and what puts the file right."""

        restore = self.spoil(finding, name)
        check = self.verified(start, name)
        task = self.registry._tasks[check.task_id]
        assert [item["result"] for item in task.ordinary_integrity.items.values()] == [
            "error" if finding == "unreadable" else finding]
        assert self.close(check) == ["kept"] and self.unanswered(check)
        return check, restore

    def canceled_in_the_queue(self, start, mode: str, name: str | None = None):
        self.entered.clear()
        self.go.clear()
        held = self.begin_scan("held")
        assert self.entered.wait(WAIT_SECONDS)
        check = self.begin_check(start, mode, name)
        assert self.registry.control_integrity(check.task_id, check.session_id, "cancel").accepted
        self.ended(check, "canceled")
        self.go.set()
        self.ended(held)
        return check

    @contextmanager
    def runner(self, mode: str, wrap):
        """Checks of this mode run through ``wrap`` meanwhile."""

        runners, key = self.service._runtime._integrity_deps.runners, IntegrityMode(mode)
        runner = runners[key]
        runners[key] = lambda *args: wrap(runner, *args)
        try:
            yield
        finally:
            runners[key] = runner

    def change_visibility(self, start, action: str, name: str):
        view = self.registry.open_inventory_view(start.task_id)
        return self.registry.change_inventory_visibility(
            start.task_id, view["request_id"], action=action, expected_revision=view["view_revision"],
            node_id=next(node.node_id for node in self.registry._inventory_views[start.task_id].projection.nodes
                         if node.rel_path == name),
            command_id=next(self.ids), wire_intent=(action, start.task_id, name))

    def execution(self, start) -> dict[str, object]:
        return self.registry.open_plan_view(start.task_id)["execution"]

    def junction(self, name: str = "link") -> Path:
        outside = self.folder / "outside"
        outside.mkdir(exist_ok=True)
        _winapi.CreateJunction(str(outside), str(self.folder / "source" / name))
        return self.folder / "source" / name

    @contextmanager
    def denied(self, name: str = "denied"):
        """A folder of the source that this user may not list."""

        folder, user = self.folder / "source" / name, os.environ["USERNAME"]
        folder.mkdir()

        def icacls(*arguments: str) -> None:
            subprocess.run(["icacls", str(folder), *arguments], check=True, capture_output=True, timeout=30)

        icacls("/deny", f"{user}:(RD)")
        try:
            yield folder
        finally:
            icacls("/remove:d", user)

    def rewrite(self, name: str, text: str) -> None:
        """Change a target file's bytes, and nothing a scan reads."""

        file = self.folder / "target" / name
        stat = file.stat()
        file.write_text(text, encoding="utf-8")
        os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    def synced(self, *wrong: str, copying=lambda: None, before=lambda: None,
               after=lambda context: None, state: str = "completed"):
        """A sync of a.txt and b.txt whose own check found a.txt, or these, mismatched; they are then put right.

        ``copying`` runs before the first copy, ``before`` and ``after`` around the check.
        """

        wrong = wrong or ("a.txt",)
        (self.folder / "source" / "b.txt").write_text("b", encoding="utf-8")
        plan = self.ended(_start(
            self.registry, next(self.ids), source=str(self.folder / "source"), target=str(self.folder / "target"),
            options=replace(SETUP_OPTIONS, verify_after_execute=True)))
        dependencies = self.service._runtime._deps

        def executor(*args, **kwargs):
            copying()
            return dependencies.executor(*args, **kwargs)

        def verifier(selection, context, recorder):
            for name in wrong:
                self.rewrite(name, "x")
            before()
            result = dependencies.verifier(selection, context, recorder)
            after(context.run)
            return result

        self.service._runtime._deps = replace(dependencies, executor=executor, verifier=verifier)
        try:
            start = self.executed(plan, state)
        finally:
            self.service._runtime._deps = dependencies
        for name in wrong:
            self.rewrite(name, name[0])
        return start

    def close(self, *starts) -> list[str]:
        return [item.disposition for item in self.registry.close_tasks(tuple(
            (start.task_id, start.session_id) for start in starts)).tasks]


@pytest.fixture
def real(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    value = _Real(tmp_path, monkeypatch)
    try:
        yield value
    finally:
        value.go.set()
        value.registry.begin_close()
        value.service.close()


def test_only_settled_tasks_of_a_real_service_close(real: _Real) -> None:
    scans = [real.scanned() for _ in range(10)]
    plans = [real.planned() for _ in range(3)]
    executed = real.executed(real.planned("other"))
    broken = real.ended(real.begin_scan("broken"), "failed")
    everything = [plans[0], *scans[:5], broken, plans[1], executed, *scans[5:], plans[2]]

    kept = {start.task_id for start in (*plans, broken)}
    assert real.close(*everything) == [
        "kept" if start.task_id in kept else "closed" for start in everything]
    assert {task.task_id for task in real.registry.list_tasks().tasks} == kept
    assert real.occupied() == len(kept)
    # A kept plan is still there to review and to run.
    assert real.close(real.executed(plans[0])) == ["closed"]


def test_a_failed_execution_is_kept_after_a_later_refresh_completes(real: _Real, monkeypatch) -> None:
    plan = real.planned()

    def fail(*_args, **_kwargs):
        raise OSError("injected")

    dependencies = real.service._runtime._deps
    real.service._runtime._deps = replace(dependencies, executor=fail)
    failed = real.executed(plan, "failed")
    real.service._runtime._deps = dependencies
    refreshed = real.refreshed(failed)
    assert real.registry.list_tasks().tasks[0].session_state == "completed"
    assert real.close(refreshed) == ["kept"]


def test_a_mismatch_is_kept_after_a_refresh_until_a_later_verify_answers_it(real: _Real, monkeypatch) -> None:
    file = real.folder / "source" / "a.txt"
    stat = file.stat()

    def written(text: str) -> None:
        file.write_text(text, encoding="utf-8")
        os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))

    def headline(start) -> str:
        return real.registry._tasks[start.task_id].terminal_record.result.headline

    baseline = real.ended(real.begin_check(real.scanned(), "baseline"))
    written("b")
    mismatch = real.ended(real.begin_check(baseline, "verify"))
    assert headline(mismatch) == "mismatch" and real.close(mismatch) == ["kept"]
    refreshed = real.refreshed(mismatch)
    assert headline(refreshed) == "success" and real.close(refreshed) == ["kept"]

    # A check that is refused before it starts answers nothing.
    def refuse(*_args, **_kwargs):
        raise TaskUnavailableError("refused")

    with monkeypatch.context() as patch:
        patch.setattr(real.service, "start_task_inventory_integrity", refuse)
        with pytest.raises(TaskUnavailableError):
            real.begin_check(refreshed, "verify")
    assert real.close(refreshed) == ["kept"]

    written("a")
    clean = real.ended(real.begin_check(refreshed, "verify"))
    assert headline(clean) == "success"
    assert real.close(real.refreshed(clean)) == ["closed"]


@pytest.mark.parametrize("name,scope", [("a.txt", "selected"), (None, "selected"), (None, "copied")])
def test_a_sync_mismatch_is_kept_until_a_clean_verify_covers_it(real: _Real, name, scope) -> None:
    run = real.synced()
    assert (real.result(run).headline, real.result(run).integrity) == ("mismatch", "mismatch")
    assert real.close(run) == ["kept"]
    refreshed = real.refreshed(run)
    assert real.result(refreshed).headline == "success" and real.close(refreshed) == ["kept"]
    assert real.close(real.verified(refreshed, name, scope)) == ["closed"]


def test_a_sync_mismatch_stays_cleared_after_a_refresh(real: _Real) -> None:
    assert real.close(real.refreshed(real.verified(real.synced(), "a.txt"))) == ["closed"]


def test_a_clean_verify_of_other_files_does_not_clear_a_sync_mismatch(real: _Real, monkeypatch) -> None:
    # The host reads what the sync found in parts; here every file is one.
    for module in (drain, execution_review):
        monkeypatch.setattr(module, "RETAINED_EXECUTION_READ_LIMIT", 1)
    other = real.verified(real.synced("b.txt"), "a.txt")
    assert (real.result(other).headline, real.result(other).integrity) == ("success", "verified")
    assert real.close(other) == ["kept"]
    refreshed = real.refreshed(other)
    assert real.close(refreshed) == ["kept"]
    assert real.close(real.verified(refreshed, "b.txt")) == ["closed"]


def test_every_file_a_sync_found_mismatched_has_to_be_verified_by_one_check(real: _Real) -> None:
    one = real.verified(real.synced("a.txt", "b.txt"), "a.txt")
    assert real.result(one).integrity == "verified" and real.close(one) == ["kept"]
    other = real.verified(one, "b.txt")
    assert real.result(other).integrity == "verified" and real.close(other) == ["kept"]
    assert real.close(real.verified(other)) == ["closed"]


def test_a_new_mismatch_reopens_one_that_a_verify_had_cleared(real: _Real) -> None:
    cleared = real.verified(real.synced(), "a.txt")
    real.rewrite("a.txt", "x")
    again = real.verified(cleared, "a.txt")
    assert real.result(again).headline == "mismatch" and real.close(again) == ["kept"]
    # A clean check of another file answers nothing, though a.txt is still wrong.
    other = real.verified(real.refreshed(again), "b.txt")
    assert real.result(other).integrity == "verified" and real.close(other) == ["kept"]
    real.rewrite("a.txt", "a")
    assert real.close(real.verified(other, "a.txt")) == ["closed"]


@pytest.mark.parametrize("later", ["check-found-a-file-missing", "audit-lost"])
def test_a_cleared_mismatch_hides_no_later_doubt(real: _Real, later: str) -> None:
    run = real.verified(real.synced(), "a.txt")
    if later == "audit-lost":
        real.degraded = True
        run = real.refreshed(run)
        real.degraded = False
        assert real.result(run).audit == "degraded"
    else:
        (real.folder / "target" / "b.txt").unlink()
        run = real.verified(run, "b.txt")
        assert real.result(run).integrity == "missing"
    sound = real.refreshed(run)
    assert real.registry._tasks[sound.task_id].execution_mismatch_cleared
    assert real.result(sound).headline == "success"
    assert real.close(sound) == ["closed" if later == "audit-lost" else "kept"]


def test_a_verify_covers_a_mismatched_file_whose_name_changed_case(real: _Real) -> None:
    run = real.synced()
    target = real.folder / "target"
    (target / "a.txt").rename(target / "between")
    (target / "between").rename(target / "A.TXT")
    renamed = real.verified(real.refreshed(run), "A.TXT")
    assert real.result(renamed).integrity == "verified" and real.close(renamed) == ["closed"]


def test_a_rebaseline_clears_a_sync_mismatch_only_with_a_verify_after_it(real: _Real) -> None:
    accepted = real.ended(real.begin_check(real.synced(), "rebaseline", "a.txt"))
    assert (real.result(accepted).headline, real.result(accepted).integrity) == ("success", "baselined")
    assert real.close(accepted) == ["kept"]
    assert real.close(real.verified(accepted, "a.txt")) == ["closed"]


def test_a_verify_that_also_found_something_does_not_clear_a_sync_mismatch(real: _Real) -> None:
    run = real.synced()
    real.rewrite("b.txt", "x")
    found = real.verified(run)
    assert real.result(found).headline == "mismatch" and real.close(found) == ["kept"]
    real.rewrite("b.txt", "b")
    # This answers what that check found, but covers only its own file.
    answered = real.verified(found, "b.txt")
    assert not real.unanswered(answered) and real.close(answered) == ["kept"]


@pytest.mark.parametrize("canceled", ["in-the-queue", "after-it-verified-the-file"])
def test_a_canceled_verify_does_not_clear_a_sync_mismatch(real: _Real, canceled: str) -> None:
    run = real.synced()
    if canceled == "in-the-queue":
        held = real.begin_scan("held")
        assert real.entered.wait(WAIT_SECONDS)
        check = real.begin_check(run, "verify")
    else:
        runners = real.service._runtime._integrity_deps.runners
        verify = runners[IntegrityMode.VERIFY]
        reached = Event()

        def paused_after_one(selection, context, recorder):
            def checkpoint() -> None:
                if selection.completed_count == 1:
                    reached.set()
                    assert real.go.wait(WAIT_SECONDS)
                context.run.checkpoint()

            return verify(selection, replace(context, run=RunContext(context.run.emit, checkpoint)), recorder)

        runners[IntegrityMode.VERIFY] = paused_after_one
        check = real.begin_check(run, "verify")
        assert reached.wait(WAIT_SECONDS)
        assert real.registry.control_integrity(check.task_id, check.session_id, "pause").accepted
        real.go.set()
        deadline = monotonic() + WAIT_SECONDS
        while real.service._dispatcher.get(check.session_id).state is not SessionState.PAUSED:
            assert monotonic() < deadline
            sleep(0.01)
    assert real.registry.control_integrity(check.task_id, check.session_id, "cancel").accepted
    real.ended(check, "canceled")
    if canceled == "in-the-queue":
        real.go.set()
        real.ended(held)
    assert (real.result(check).headline, real.result(check).integrity) == (
        "canceled", "not-run" if canceled == "in-the-queue" else "verified")
    assert real.close(check) == ["kept"]


@pytest.mark.parametrize("ending,headline", [
    ("failed", "failed"), ("partial", "partial"), ("refused", "refused"),
    ("recording-lost", "mismatch"), ("audit-lost", "mismatch"), ("another-file-missing", "mismatch"),
    ("verification-failed", "mismatch"), ("verification-canceled", "mismatch"),
])
def test_a_clean_verify_clears_nothing_else_of_a_sync(real: _Real, monkeypatch, ending: str, headline: str) -> None:
    source, target, away = real.folder / "source", real.folder / "target", real.folder / "away"

    def fail(*_args, **_kwargs):
        raise OSError("injected")

    if ending == "failed":
        (source / "c.txt").write_text("c", encoding="utf-8")
        run = real.synced(copying=(source / "c.txt").unlink, state="failed")
    elif ending == "partial":
        # A folder stands where this file would go.
        (source / "c.txt").write_text("c", encoding="utf-8")
        (target / "c.txt").mkdir()
        run = real.synced()
    elif ending == "refused":
        # An earlier sync copied what the Verify then finds clean.
        real.executed(real.planned())
        (source / "c.txt").write_text("c", encoding="utf-8")
        plan = real.planned()
        held = real.begin_scan("held")
        assert real.entered.wait(WAIT_SECONDS)
        run = real.begin_execution(plan)
        target.rename(away)
        real.go.set()
        real.ended(held)
        real.ended(run, "refused")
        away.rename(target)
    elif ending == "recording-lost":
        close = inventory.LedgerRecorder.close

        def lose(recorder) -> None:
            close(recorder)
            fail()

        with monkeypatch.context() as patched:
            run = real.synced(before=lambda: patched.setattr(inventory.LedgerRecorder, "close", lose))
        assert real.result(run).recording == "degraded"
    elif ending == "audit-lost":
        real.degraded = True
        run = real.synced()
        real.degraded = False
        assert real.result(run).audit == "degraded"
    elif ending == "another-file-missing":
        run = real.synced(before=(target / "b.txt").unlink)
        (target / "b.txt").write_text("b", encoding="utf-8")
    elif ending == "verification-failed":
        run = real.synced(after=fail)
    else:
        def cancel(context) -> None:
            task = next(iter(real.registry._tasks.values()))
            assert real.registry.control_execution(task.task_id, task.execution_session_id, "cancel").accepted
            context.checkpoint()

        run = real.synced(after=cancel, state="canceled")
    assert real.result(run).headline == headline
    assert ending == "refused" or real.result(run).integrity == "mismatch"
    clean = real.verified(run, "a.txt")
    assert (real.result(clean).headline, real.result(clean).integrity) == ("success", "verified")
    assert real.execution(clean)["mismatch_cleared"] is False
    assert real.close(clean) == ["kept"]
    assert real.close(real.refreshed(clean)) == ["kept"]


@pytest.mark.parametrize("canceled", ["in-the-queue", "before-it-reached-a-file"])
def test_a_check_that_reached_no_file_does_not_answer_the_mismatch(real: _Real, canceled: str) -> None:
    file = real.folder / "source" / "a.txt"
    stat = file.stat()
    baseline = real.ended(real.begin_check(real.scanned(), "baseline"))
    file.write_text("b", encoding="utf-8")
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    mismatch = real.ended(real.begin_check(baseline, "verify"))

    if canceled == "in-the-queue":
        held = real.begin_scan("held")
        assert real.entered.wait(WAIT_SECONDS)
        check = real.begin_check(mismatch, "verify")
    else:
        real.held = "source"
        check = real.begin_check(mismatch, "verify")
        assert real.entered.wait(WAIT_SECONDS)
    assert real.registry.control_integrity(check.task_id, check.session_id, "cancel").accepted
    if canceled == "in-the-queue":
        real.ended(check, "canceled")
        real.go.set()
        real.ended(held)
    else:
        real.go.set()
        real.ended(check, "canceled")
    result = real.registry._tasks[check.task_id].terminal_record.result
    assert (result.headline, result.integrity, result.disposition) == (
        "canceled", "not-run", "unrun" if canceled == "in-the-queue" else "ran")
    assert real.close(check) == ["kept"]


def test_a_baseline_with_nothing_to_baseline_does_not_answer_the_mismatch(real: _Real) -> None:
    file = real.folder / "source" / "a.txt"
    stat = file.stat()
    baseline = real.ended(real.begin_check(real.scanned(), "baseline"))
    file.write_text("b", encoding="utf-8")
    os.utime(file, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    mismatch = real.ended(real.begin_check(baseline, "verify"))
    empty = real.ended(real.begin_check(mismatch, "baseline"))
    result = real.registry._tasks[empty.task_id].terminal_record.result
    assert (result.headline, result.integrity, result.disposition) == ("success", "not-run", "ran")
    assert real.close(empty) == ["kept"]


def test_a_check_that_reached_no_file_but_lost_its_recording_still_counts(real: _Real, monkeypatch) -> None:
    sound = real.ended(real.begin_check(real.scanned(), "baseline"))
    close = inventory.LedgerRecorder.close

    def fail(recorder) -> None:
        close(recorder)
        raise OSError("injected")

    real.held = "source"
    with monkeypatch.context() as patched:
        patched.setattr(inventory.LedgerRecorder, "close", fail)
        check = real.begin_check(sound, "verify")
        assert real.entered.wait(WAIT_SECONDS)
        assert real.registry.control_integrity(check.task_id, check.session_id, "cancel").accepted
        real.go.set()
        real.ended(check, "canceled")
    result = real.registry._tasks[check.task_id].terminal_record.result
    assert (result.headline, result.integrity, result.recording) == ("canceled", "not-run", "degraded")
    assert real.close(check) == ["kept"]
    assert real.close(real.refreshed(check)) == ["kept"]


@pytest.mark.parametrize("lost_audit", [False, True])
def test_a_refused_check_leaves_earlier_audits_alone(real: _Real, lost_audit: bool) -> None:
    scan = real.scanned()
    real.degraded = lost_audit
    baseline = real.ended(real.begin_check(scan, "baseline"))
    real.degraded = False
    source, away = real.folder / "source", real.folder / "away"
    held = real.begin_scan("held")
    assert real.entered.wait(WAIT_SECONDS)
    refused = real.begin_check(baseline, "verify")
    source.rename(away)
    real.go.set()
    real.ended(held)
    real.ended(refused, "refused")
    away.rename(source)
    assert real.registry._tasks[refused.task_id].terminal_record.result.disposition == "unrun"
    assert real.close(refused) == ["kept"]
    assert not real.unanswered(refused)
    assert real.close(real.refreshed(refused)) == ["kept" if lost_audit else "closed"]


FINDINGS = ["mismatched", "modified", "missing", "unreadable"]


@pytest.mark.parametrize("later", [
    "verified", "others-verified", "found-again", "refreshed", "canceled", "baseline", "rebaselined",
    "rebaselined-then-verified",
])
@pytest.mark.parametrize("finding", FINDINGS)
def test_what_a_check_found_is_answered_only_by_a_later_check_of_that_file(
    real: _Real, finding: str, later: str,
) -> None:
    check, restore = real.found(real.baselined(), finding)
    if later != "found-again":
        restore()
    if later == "rebaselined-then-verified":
        check = real.ended(real.begin_check(check, "rebaseline", "a.txt"))
    check = {
        "verified": lambda: real.verified(check, "a.txt"),
        "others-verified": lambda: real.verified(check, "b.txt"),
        "found-again": lambda: real.verified(check, "a.txt"),
        "refreshed": lambda: real.refreshed(check),
        "canceled": lambda: real.canceled_in_the_queue(check, "verify", "a.txt"),
        "baseline": lambda: real.ended(real.begin_check(check, "baseline")),
        "rebaselined": lambda: real.ended(real.begin_check(check, "rebaseline", "a.txt")),
        "rebaselined-then-verified": lambda: real.verified(check, "a.txt"),
    }[later]()
    closes = later in {"verified", "rebaselined-then-verified"} or (
        # Nothing had compared a file that could not be read, so any sound check of it will do.
        finding == "unreadable" and later == "rebaselined")
    assert real.unanswered(check) is not closes
    if closes:
        assert real.close(check) == ["closed"]
        return
    assert real.close(check) == ["kept"]
    refreshed = real.refreshed(check)
    assert real.result(refreshed).headline == "success" and real.close(refreshed) == ["kept"]
    if later == "found-again":
        restore()
    assert real.close(real.verified(refreshed, "a.txt")) == ["closed"]


def test_the_page_is_told_whether_a_check_left_a_file_unanswered(real: _Real) -> None:
    task = real.baselined()
    assert not real.unanswered(task)
    restore = real.spoil("mismatched")
    check = real.begin_check(task, "verify")
    assert real.released(check).check_unanswered
    restore()
    assert real.released(real.begin_check(check, "verify", "b.txt")).check_unanswered
    assert not real.released(real.begin_check(check, "verify", "a.txt")).check_unanswered


@pytest.mark.parametrize("finding", FINDINGS)
def test_a_clean_verify_of_another_file_hides_no_finding_after_a_cleared_sync_mismatch(
    real: _Real, finding: str,
) -> None:
    cleared = real.verified(real.synced(), "a.txt")
    assert not real.unanswered(cleared)
    check, restore = real.found(cleared, finding)
    # Only a new mismatch reopens the sync's own.
    assert real.registry._tasks[check.task_id].execution_mismatch_cleared is (finding != "mismatched")
    other = real.verified(check, "b.txt")
    assert real.result(other).integrity == "verified" and real.close(other) == ["kept"]
    restore()
    assert real.close(real.verified(other, "a.txt")) == ["closed"]


@pytest.mark.parametrize("mode", ["baseline", "rebaseline"])
def test_a_clean_baseline_of_another_file_does_not_answer_the_mismatch(real: _Real, mode: str) -> None:
    check, restore = real.found(real.baselined(), "mismatched")
    if mode == "baseline":
        (real.folder / "target" / "c.txt").write_text("c", encoding="utf-8")
        check = real.refreshed(check)
    other = real.ended(real.begin_check(check, mode, "c.txt" if mode == "baseline" else "b.txt"))
    assert (real.result(other).headline, real.result(other).integrity) == ("success", "baselined")
    assert real.close(other) == ["kept"]
    restore()
    assert real.close(real.verified(other, "a.txt")) == ["closed"]


def test_every_file_a_check_found_wrong_has_to_be_answered_by_one_check_or_several(real: _Real) -> None:
    task = real.baselined()
    restores = [real.spoil("mismatched", name) for name in ("a.txt", "b.txt")]
    check = real.verified(task)
    for restore in restores:
        restore()
    one = real.verified(check, "a.txt")
    assert real.result(one).integrity == "verified" and real.close(one) == ["kept"]
    both = real.verified(one, "b.txt")
    assert not real.unanswered(both)
    # A new finding after every earlier one was answered keeps it again.
    again, restore = real.found(both, "mismatched")
    assert real.close(real.verified(again, "b.txt")) == ["kept"]
    restore()
    assert real.close(real.verified(again, "a.txt")) == ["closed"]


def test_a_verify_answers_a_file_whose_name_changed_case(real: _Real) -> None:
    check, restore = real.found(real.baselined(), "mismatched")
    restore()
    target = real.folder / "target"
    (target / "a.txt").rename(target / "between")
    (target / "between").rename(target / "A.TXT")
    refreshed = real.refreshed(check)
    assert real.close(refreshed) == ["kept"]
    assert real.close(real.verified(refreshed, "A.TXT")) == ["closed"]


@pytest.mark.parametrize("lost_audit", [False, True])
def test_acknowledging_a_file_as_missing_answers_for_it(real: _Real, lost_audit: bool) -> None:
    task = real.baselined()
    if lost_audit:
        real.degraded = True
        task = real.verified(task)
        real.degraded = False
        assert real.result(task).audit == "degraded"
    # Finding a missing file still answers an earlier lost audit.
    (real.folder / "target" / "a.txt").unlink()
    refreshed = real.refreshed(real.verified(task))
    # That a scan finds it gone is no answer yet.
    assert real.unanswered(refreshed) and real.close(refreshed) == ["kept"]
    reply = real.change_visibility(refreshed, "acknowledge", "a.txt")
    assert (reply["applied"], reply["check_unanswered"]) == (1, False)
    assert not real.unanswered(refreshed)
    # Its answer stands though it is shown again.
    assert not real.change_visibility(refreshed, "restore", "a.txt")["check_unanswered"]
    assert real.close(refreshed) == ["closed"]


def test_acknowledging_one_file_answers_for_no_other(real: _Real) -> None:
    task = real.baselined()
    restore = real.spoil("mismatched", "b.txt")
    (real.folder / "target" / "a.txt").unlink()
    refreshed = real.refreshed(real.verified(task))
    assert real.change_visibility(refreshed, "acknowledge", "a.txt")["check_unanswered"]
    assert real.close(refreshed) == ["kept"]
    restore()
    assert real.close(real.verified(refreshed, "b.txt")) == ["closed"]


def _verified_as_ticked(real: _Real, start):
    """Verify what the task's view has selected, as the page's Verify does."""

    view = real.registry.open_inventory_view(start.task_id)
    return real.ended(real.registry.start_inventory_integrity(
        start.task_id, view["request_id"], expected_revision=view["view_revision"], mode="verify",
        accept_current_evidence=False, command_id=next(real.ids), wire_intent=("verify", start.task_id)))


def _ticked(real: _Real, start) -> tuple[set[str], int, str]:
    view = real.registry._inventory_views[start.task_id]
    summary = real.registry.open_inventory_view(start.task_id)
    paths = {view.projection.row_for_id(row_id).rel_path for row_id in view.selected_row_ids}
    assert summary["selected_file_count"] == len(paths)
    return paths, summary["hidden_selected_file_count"], summary["selection"]


def test_a_file_acknowledged_as_missing_spoils_no_later_check_of_the_selection(real: _Real) -> None:
    baseline = real.baselined()
    restore = real.spoil("mismatched", "b.txt")
    away = real.spoil("missing", "a.txt")
    # Its first scan ticks every file.
    task = real.scanned_target()
    assert _ticked(real, task) == ({"a.txt", "b.txt"}, 0, "all")
    task = _verified_as_ticked(real, task)
    before = real.registry.open_inventory_view(task.task_id)
    assert real.change_visibility(task, "acknowledge", "a.txt")["check_unanswered"]
    assert _ticked(real, task) == ({"b.txt"}, 0, "all")
    # What was confirmed on the older selection starts nothing.
    with pytest.raises(TaskUnavailableError):
        real.registry.start_inventory_integrity(
            task.task_id, before["request_id"], expected_revision=before["view_revision"], mode="verify",
            accept_current_evidence=False, command_id=next(real.ids), wire_intent=("verify", task.task_id))
    restore()
    task = _verified_as_ticked(real, task)
    assert real.result(task).headline == "success" and not real.unanswered(task)
    # Shown again it stays unticked, and so it does when a scan finds the file.
    real.change_visibility(task, "restore", "a.txt")
    assert _ticked(real, task) == ({"b.txt"}, 0, "partial")
    real.change_visibility(task, "acknowledge", "a.txt")
    away()
    task = real.refreshed(task)
    assert _ticked(real, task) == ({"b.txt"}, 0, "partial")
    assert real.close(task, baseline) == ["closed", "closed"]


def test_a_new_task_does_not_tick_a_file_acknowledged_before_it(real: _Real) -> None:
    task = real.baselined()
    away = real.spoil("missing", "a.txt")
    task = real.refreshed(task)
    real.change_visibility(task, "acknowledge", "a.txt")
    later = real.scanned_target()
    assert _ticked(real, later) == ({"b.txt"}, 0, "all")
    # A first scan that finds it ticks it as any other file.
    away()
    assert _ticked(real, real.scanned_target()) == ({"a.txt", "b.txt"}, 0, "all")


@pytest.mark.parametrize("became", ["acknowledged", "purged", "folder"])
def test_a_file_that_is_gone_is_answered_for_outside_its_task(real: _Real, became: str) -> None:
    task = real.baselined()
    file = real.folder / "target" / "a.txt"
    file.unlink()
    check = real.verified(task)
    if became == "folder":
        file.mkdir()
    else:
        location = real.registry._inventory_views[check.task_id].projection.location_id
        assert real.service.change_missing_visibility(
            "acknowledge", location, ("a.txt",), changed_at=datetime.now(timezone.utc)).applied == 1
        if became == "purged":
            # As another process may; this one refuses while the task is open.
            with sqlite3.connect(real.folder / "ledger.db") as ledger:
                ledger.execute("PRAGMA foreign_keys = ON")
                assert ledger.execute("DELETE FROM inventory WHERE acknowledged_at IS NOT NULL").rowcount == 1
            ledger.close()
    refreshed = real.refreshed(check)
    real.registry.open_inventory_view(refreshed.task_id)
    assert not real.unanswered(refreshed) and real.close(refreshed) == ["closed"]


def test_a_view_of_a_task_that_changed_meanwhile_answers_for_no_file(real: _Real, monkeypatch) -> None:
    task = real.baselined()
    (real.folder / "target" / "a.txt").unlink()
    refreshed = real.refreshed(real.verified(task))
    state, judge = real.registry._tasks[refreshed.task_id], drain.unanswered_in_inventory
    real.registry.open_inventory_view(refreshed.task_id)
    assert real.service.change_missing_visibility(
        "acknowledge", real.registry._inventory_views[refreshed.task_id].projection.location_id, ("a.txt",),
        changed_at=datetime.now(timezone.utc)).applied == 1

    def changed(*args):
        state.generation += 1  # As every start and release does.
        return judge(*args)

    state.inventory_view_dirty = True
    with monkeypatch.context() as patched:
        patched.setattr(drain, "unanswered_in_inventory", changed)
        with pytest.raises(TaskUnavailableError):
            real.registry.open_inventory_view(refreshed.task_id)
    assert real.unanswered(refreshed)
    real.registry.open_inventory_view(refreshed.task_id)
    assert not real.unanswered(refreshed)


@pytest.mark.parametrize("command", ["acknowledge", "refresh"])
def test_a_command_beside_a_loading_view_is_refused(real: _Real, monkeypatch, command: str) -> None:
    task = real.baselined()
    (real.folder / "target" / "a.txt").unlink()
    refreshed = real.refreshed(real.verified(task))
    view = real.registry.open_inventory_view(refreshed.task_id)
    state, judge = real.registry._tasks[refreshed.task_id], drain.unanswered_in_inventory
    inside, go = Event(), Event()

    def held(*args):
        inside.set()
        assert go.wait(WAIT_SECONDS)
        return judge(*args)

    def ask():
        shared = {"expected_revision": view["view_revision"], "node_id": None,
                  "command_id": next(real.ids), "wire_intent": (command,)}
        if command == "refresh":
            return real.registry.refresh_inventory(refreshed.task_id, view["request_id"], **shared)
        return real.registry.change_inventory_visibility(
            refreshed.task_id, view["request_id"], action=command, **shared)

    monkeypatch.setattr(drain, "unanswered_in_inventory", held)
    state.inventory_view_dirty = True
    with _thread(lambda: real.registry.open_inventory_view(refreshed.task_id)) as opened:
        assert inside.wait(WAIT_SECONDS)
        # That the view is loading has to be reason enough.
        state.inventory_view_dirty = False
        with _thread(ask) as answered:
            deadline = monotonic() + 1
            while not answered and monotonic() < deadline:
                sleep(0.01)
            go.set()
    assert type(answered[0]) is TaskUnavailableError
    assert opened[0]["disposition"] == "opened" and real.unanswered(refreshed)


@pytest.mark.parametrize("mode", ["verify", "baseline", "rebaseline"])
def test_a_check_that_failed_is_answered_by_one_of_all_it_was_asked(real: _Real, mode: str) -> None:
    task = real.baselined()
    (real.folder / "target" / "c.txt").write_text("c", encoding="utf-8")

    def fail(*_args):
        raise OSError("injected")

    with real.runner(mode, fail):
        failed = real.ended(real.begin_check(real.refreshed(task), mode), "failed")
    owed = real.registry._tasks[failed.task_id].unanswered
    # A Baseline leaves out what has one.
    assert (set(owed.differing), set(owed.unjudged)) == (
        set(), {"C.TXT"} if mode == "baseline" else {"A.TXT", "B.TXT", "C.TXT"})
    part = real.verified(failed, "b.txt")
    assert real.result(part).headline == "success" and real.close(part) == ["kept"]
    assert real.close(real.ended(real.begin_check(part, mode))) == ["closed"]


def test_a_failed_verify_of_the_copied_files_is_answered_by_one_of_them_all(real: _Real) -> None:
    (real.folder / "source" / "b.txt").write_text("b", encoding="utf-8")
    run = real.executed(real.planned())

    def fail(*_args):
        raise OSError("injected")

    with real.runner("verify", fail):
        failed = real.ended(real.begin_check(run, "verify", scope="copied"), "failed")
    one = real.verified(failed, "a.txt")
    assert real.unanswered(one) and real.close(one) == ["kept"]
    assert real.close(real.verified(one, "b.txt")) == ["closed"]


def test_a_check_canceled_between_files_owes_only_what_it_did_not_judge(real: _Real) -> None:
    task = real.baselined()

    def after_one(verify, selection, context, recorder):
        def checkpoint() -> None:
            if selection.completed_count == 1:
                real.registry.control_integrity(
                    task.task_id, real.registry._tasks[task.task_id].session_id, "cancel")
            context.run.checkpoint()

        return verify(selection, replace(context, run=RunContext(context.run.emit, checkpoint)), recorder)

    with real.runner("verify", after_one):
        canceled = real.ended(real.begin_check(task, "verify"), "canceled")
    results = [item["result"] for item in real.registry._tasks[canceled.task_id].ordinary_integrity.items.values()]
    assert results == ["verified", "canceled"]
    one = real.verified(canceled, "a.txt")
    assert real.unanswered(one) and real.close(one) == ["kept"]
    assert real.close(real.verified(one, "b.txt")) == ["closed"]


def test_a_check_that_lost_its_recording_is_answered_by_another_of_its_files(real: _Real) -> None:
    task = real.baselined()

    def fail(_command):
        raise OSError("injected")

    def unrecorded(verify, selection, context, recorder):
        return verify(selection, context, SimpleNamespace(**{
            name: getattr(recorder, name) for name in dir(recorder) if not name.startswith("_")
        } | {"record_integrity": fail}))

    with real.runner("verify", unrecorded):
        lost = real.verified(task, "a.txt")
    assert (real.result(lost).integrity, real.result(lost).recording) == ("verified", "degraded")
    assert real.close(real.verified(lost, "b.txt")) == ["kept"]
    assert real.close(real.verified(lost, "a.txt")) == ["closed"]


def test_a_link_that_a_check_could_not_judge_keeps_a_task_only_until_a_later_session(real: _Real) -> None:
    file = real.folder / "source" / "link"
    file.write_text("a file yet", encoding="utf-8")
    scan = real.scanned()
    file.unlink()
    real.junction()
    checked = real.ended(real.begin_check(scan, "baseline"))
    assert real.result(checked).headline == "verification-incomplete"
    assert real.unanswered(checked) and real.close(checked) == ["kept"]
    # The page reads the inventory after every run, and that says what it is now.
    real.registry.open_inventory_view(checked.task_id)
    assert not real.unanswered(checked) and real.close(checked) == ["kept"]
    assert real.close(real.refreshed(checked)) == ["closed"]


def test_a_sound_scan_answers_a_lost_scan_audit(real: _Real) -> None:
    real.degraded = True
    lost = real.scanned()
    canceled = real.begin_scan("held")
    assert real.entered.wait(WAIT_SECONDS)
    real.degraded = False
    assert real.registry.cancel_task_session(canceled.task_id, canceled.session_id).accepted
    real.go.set()
    real.ended(canceled, "canceled")

    def outcome(start) -> tuple[str, str]:
        result = real.registry._tasks[start.task_id].terminal_record.result
        return result.headline, result.audit

    assert outcome(lost) == ("degraded", "degraded") and outcome(canceled) == ("canceled", "degraded")
    assert real.close(lost, canceled) == ["kept", "kept"]
    sound = real.refreshed(lost)
    assert outcome(sound) == ("success", "ok") and real.close(sound) == ["closed"]


@pytest.mark.parametrize("lost_audit", [False, True])
def test_a_failed_scan_answers_no_lost_audit(real: _Real, lost_audit: bool) -> None:
    real.degraded = lost_audit
    scan = real.scanned()
    real.degraded, real.broken = False, "source"
    failed = real.ended(real.begin_refresh(scan), "failed")
    # A canceled scan is settled, and leaves only what was lost before it.
    real.broken, real.held = "broken", "source"
    canceled = real.registry.refresh_inventory(
        failed.task_id, failed.request_id, node_id=None,
        expected_revision=real.registry._inventory_views[failed.task_id].view_revision,
        command_id=next(real.ids), wire_intent=("refresh", failed.task_id))
    assert real.entered.wait(WAIT_SECONDS)
    assert real.registry.cancel_task_session(canceled.task_id, canceled.session_id).accepted
    real.go.set()
    real.ended(canceled, "canceled")
    assert real.close(canceled) == ["kept" if lost_audit else "closed"]


@pytest.mark.parametrize("mode,integrity", [("baseline", "not-run"), ("verify", "verified")])
def test_a_check_answers_a_lost_scan_audit_even_without_files(real: _Real, mode, integrity) -> None:
    task = real.baselined()
    real.degraded = True
    lost = real.refreshed(task)
    assert real.result(lost).audit == "degraded"
    real.degraded = False
    check = real.ended(real.begin_check(lost, mode))
    assert real.result(check).integrity == integrity and real.close(check) == ["closed"]


@pytest.mark.parametrize("sync", [False, True])
@pytest.mark.parametrize("losses", [("check",), ("scan", "check"), ("check", "scan"), ("check", "check")])
def test_only_a_check_of_files_answers_a_lost_check_audit(real: _Real, sync, losses) -> None:
    task = real.executed(real.planned()) if sync else real.baselined()
    real.degraded = True
    for loss in losses:
        task = real.refreshed(task) if loss == "scan" else real.verified(task)
        assert real.result(task).audit == "degraded"
    real.degraded = False
    scan = real.refreshed(task)
    assert not real.unanswered(scan) and real.close(scan) == ["kept"]
    empty = real.ended(real.begin_check(scan, "baseline"))
    assert real.result(empty).integrity == "not-run" and real.close(empty) == ["kept"]
    answer = real.ended(real.begin_check(empty, "rebaseline"))
    assert real.result(answer).integrity == "baselined" and real.close(answer) == ["closed"]


@pytest.mark.parametrize("state", ["canceled", "failed"])
def test_a_check_that_stopped_after_verifying_files_answers_no_audit(real: _Real, state) -> None:
    task = real.baselined()
    real.degraded = True
    lost = real.verified(task)
    real.degraded = False

    def stop(verify, selection, context, recorder):
        verify(selection, context, recorder)
        if state == "failed":
            raise OSError("injected")
        assert real.registry.control_integrity(
            task.task_id, real.registry._tasks[task.task_id].session_id, "cancel").accepted
        context.run.checkpoint()

    with real.runner("verify", stop):
        stopped = real.ended(real.begin_check(lost, "verify"), state)
    assert real.result(stopped).integrity == "verified" and not real.unanswered(stopped)
    assert real.close(real.refreshed(stopped)) == ["kept"]


def test_a_lost_execution_audit_stands_after_a_scan_and_a_check(real: _Real) -> None:
    plan = real.planned()
    real.degraded = True
    run = real.executed(plan)
    real.degraded = False
    assert real.result(run).audit == "degraded"
    assert real.registry._tasks[run.task_id].lost_inventory_audit is None
    scan = real.refreshed(run)
    assert real.close(scan) == ["kept"]
    check = real.verified(scan)
    assert not real.unanswered(check) and real.close(check) == ["kept"]


def test_replacement_still_keeps_the_task_after_a_check_answers_a_lost_audit(real: _Real) -> None:
    task = real.scanned()
    real.degraded = True
    lost = real.ended(real.begin_check(task, "baseline"))
    real.degraded = False
    answer = real.verified(lost)
    assert real.result(answer).integrity == "verified"
    child = real.registry.start_replacement(
        answer.task_id, answer.session_id, None, None, accept_loss=False,
        command_id=next(real.ids), wire_intent=("replace", answer.task_id))
    listed = {item.task_id: item for item in real.registry.list_tasks().tasks}
    assert answer.task_id in listed and listed[child.task_id].predecessor.kept == "audit-degraded"
    assert real.close(answer) == ["closed"]


def test_a_scan_that_only_left_out_a_junction_closes(real: _Real) -> None:
    real.junction()
    scan = real.begin_scan()
    assert not real.released(scan).scan_unread
    assert not real.service.read_task_scan_details(scan.task_id, scan.request_id).complete
    assert real.close(scan) == ["closed"]


@pytest.mark.parametrize("junction", [False, True])
def test_a_scan_that_could_not_read_a_folder_is_kept_until_the_whole_location_is_read(
    real: _Real, junction: bool,
) -> None:
    if junction:
        real.junction()
    (real.folder / "source" / "folder").mkdir()
    (real.folder / "source" / "folder" / "c.txt").write_text("c", encoding="utf-8")
    with real.denied():
        unread = real.begin_scan()
        assert real.released(unread).scan_unread
        assert real.result(unread).headline == "success" and real.close(unread) == ["kept"]
    one_file = real.refreshed(unread, "a.txt")
    assert real.registry.list_tasks().tasks[0].scan_unread and real.close(one_file) == ["kept"]
    one_folder = real.refreshed(one_file, "folder")
    details = real.service.read_task_scan_details(one_folder.task_id, one_folder.request_id)
    assert details.complete and details.subtree_roots == ("folder",)
    assert real.registry.list_tasks().tasks[0].scan_unread and real.close(one_folder) == ["kept"]
    checked = real.ended(real.begin_check(one_folder, "baseline"))
    assert real.registry.list_tasks().tasks[0].scan_unread and real.close(checked) == ["kept"]
    read = real.refreshed(checked)
    assert not real.registry.list_tasks().tasks[0].scan_unread and real.close(read) == ["closed"]


def test_a_refresh_of_a_deleted_file_reads_its_absence(real: _Real) -> None:
    scan = real.scanned()
    (real.folder / "source" / "a.txt").unlink()
    gone = real.refreshed(scan, "a.txt")
    assert not real.registry.list_tasks().tasks[0].scan_unread and real.close(gone) == ["closed"]


@pytest.mark.parametrize("lost_audit", [False, True])
def test_a_canceled_refresh_says_nothing_of_what_was_read(real: _Real, lost_audit: bool) -> None:
    real.degraded = lost_audit
    scan = real.scanned()
    real.degraded = False
    real.held = "source"
    canceled = real.begin_refresh(scan)
    assert real.entered.wait(WAIT_SECONDS)
    assert real.registry.cancel_task_session(canceled.task_id, canceled.session_id).accepted
    real.go.set()
    real.ended(canceled, "canceled")
    assert not real.registry.list_tasks().tasks[0].scan_unread
    assert real.close(canceled) == ["kept" if lost_audit else "closed"]


def test_what_the_own_scan_of_a_check_could_not_read_is_not_the_last_scan_s(real: _Real) -> None:
    folder = real.folder / "source" / "folder"
    folder.mkdir()
    (folder / "c.txt").write_text("c", encoding="utf-8")
    scan = real.scanned()
    (folder / "c.txt").unlink()
    folder.rmdir()
    folder.write_text("now a file", encoding="utf-8")
    checked = real.begin_check(scan, "baseline")
    assert not real.released(checked).scan_unread
    # The check itself reports the file it could not judge, and is kept for that.
    assert real.service.read_task_scan_details(checked.task_id, checked.request_id).unread
    assert real.result(checked).headline == "verification-incomplete" and real.close(checked) == ["kept"]


def test_a_scan_whose_details_are_gone_counts_as_unread(real: _Real, monkeypatch) -> None:
    monkeypatch.setattr(real.service, "read_task_scan_details", lambda *_args: None)
    scan = real.begin_scan()
    assert real.released(scan).scan_unread and real.close(scan) == ["kept"]


def test_the_page_is_told_when_a_sync_mismatch_is_cleared_and_reopened(real: _Real) -> None:
    plan = real.planned("other")
    assert real.execution(plan)["result"] is None and real.execution(plan)["mismatch_cleared"] is None
    clean = real.execution(real.executed(plan))
    assert clean["result"].headline == "success" and clean["mismatch_cleared"] is False

    run = real.synced()
    revision = real.execution(run)["execution_revision"]

    def step(start, cleared: bool, changed: bool) -> None:
        nonlocal revision
        execution = real.execution(start)
        assert execution["result"].headline == "mismatch" and execution["mismatch_cleared"] is cleared
        # The page takes a changed summary only at a later revision.
        assert (execution["execution_revision"] > revision) is changed
        revision = execution["execution_revision"]

    step(run, False, False)
    other = real.verified(run, "b.txt")
    step(other, False, False)
    cleared = real.verified(other, "a.txt")
    step(cleared, True, True)
    cleared = real.verified(real.refreshed(cleared), "a.txt")
    step(cleared, True, False)
    real.rewrite("a.txt", "x")
    step(real.verified(cleared, "a.txt"), False, True)


def test_a_release_tells_the_page_whether_a_sync_mismatch_is_cleared(real: _Real) -> None:
    def cleared(start) -> bool | None:
        released = real.released(start).mismatch_cleared
        # The Plan's own reading of it.
        assert released is real.execution(start)["mismatch_cleared"]
        return released

    scan = real.begin_scan()
    assert real.released(scan).mismatch_cleared is None
    plan = _start(real.registry, next(real.ids), source=str(real.folder / "source"), target=str(real.folder / "other"))
    assert cleared(plan) is None
    assert cleared(real.begin_execution(plan)) is False

    run = real.synced()
    listed = lambda: next(task.mismatch_cleared for task in real.registry.list_tasks().tasks
                          if task.task_id == run.task_id)
    assert listed() is False
    assert cleared(real.begin_check(run, "verify", "b.txt")) is False
    assert cleared(real.begin_check(run, "verify", "a.txt")) is True
    assert cleared(real.begin_refresh(run)) is True
    real.rewrite("a.txt", "x")
    check = real.begin_check(run, "verify", "a.txt")
    # It stands until the check that finds a new one is released.
    assert listed() is True
    assert cleared(check) is False


def test_a_bulk_close_neither_cancels_nor_closes_a_scan_that_pause_all_reaches(real: _Real) -> None:
    ended = [real.scanned() for _ in range(6)]
    held = real.begin_scan("held")
    assert real.entered.wait(WAIT_SECONDS)
    gate = Barrier(2)

    def pause():
        gate.wait(WAIT_SECONDS)
        return real.registry.control_all_tasks("pause")

    with _thread(pause) as paused:
        gate.wait(WAIT_SECONDS)
        assert real.close(*ended, held) == ["closed"] * 6 + ["kept"]
    assert paused[0].canceling == 0
    assert [task.task_id for task in real.registry.list_tasks().tasks] == [held.task_id]
    real.go.set()
    real.registry.control_all_tasks("resume")
    assert real.close(real.ended(held)) == ["closed"]


@pytest.mark.parametrize("held_at", ["attached", "admitted"])
def test_a_single_close_leaves_a_start_that_has_attached_alone(
    real: _Real, monkeypatch: pytest.MonkeyPatch, held_at: str,
) -> None:
    holding, finish = Event(), Event()
    service_start = real.service.start_task_setup_inventory

    def hold() -> None:
        holding.set()
        assert finish.wait(WAIT_SECONDS)

    def held(*args, delivery_factory, **kwargs):
        def attach(task_id: str):
            sink = delivery_factory(task_id)
            if held_at == "attached":
                hold()
            return sink

        result = service_start(*args, delivery_factory=attach, **kwargs)
        if held_at == "admitted":
            hold()
        return result

    monkeypatch.setattr(real.service, "start_task_setup_inventory", held)
    shell = real.shell()
    # The scan waits for ``go``, so nothing it did reached the task before the Close.
    with _thread(lambda: real.begin_scan("held", shell)) as outcome:
        assert holding.wait(WAIT_SECONDS)
        with pytest.raises(TaskUnavailableError):
            real.registry.request_task_close(shell, None)
        finish.set()
    real.go.set()
    start = real.ended(outcome[0])
    assert real.registry.request_task_close(shell, start.session_id).disposition == "closed"
    assert real.occupied() == 0


@pytest.mark.parametrize("winner", ["start", "close", "neither"])
def test_a_single_close_never_strands_a_task_whose_start_is_about_to_attach(
    real: _Real, monkeypatch: pytest.MonkeyPatch, winner: str,
) -> None:
    claimed, attach, refused, undo = Event(), Event(), Event(), Event()
    service_start, service_close = real.service.start_task_setup_inventory, real.service.close_task_shell

    def held(*args, delivery_factory, **kwargs):
        """Hold this start alone: before it attaches, then before the registry undoes it."""

        monkeypatch.setattr(real.service, "start_task_setup_inventory", service_start)

        def factory(task_id: str):
            claimed.set()
            assert attach.wait(WAIT_SECONDS)
            return delivery_factory(task_id)

        try:
            return service_start(*args, delivery_factory=factory, **kwargs)
        except TaskUnavailableError:
            refused.set()
            assert undo.wait(WAIT_SECONDS)
            raise

    def refuse_the_start() -> None:
        attach.set()
        assert refused.wait(WAIT_SECONDS)

    def closing(*args):
        """The start attaches while this Close has the task in the registry."""

        if winner == "close":
            refuse_the_start()
        try:
            return service_close(*args)
        except TaskUnavailableError:
            if winner == "neither":
                refuse_the_start()
            raise

    monkeypatch.setattr(real.service, "start_task_setup_inventory", held)
    monkeypatch.setattr(real.service, "close_task_shell", closing)
    shell = real.shell()
    with _thread(lambda: real.begin_scan("held", shell)) as outcome:
        assert claimed.wait(WAIT_SECONDS)
        if winner == "close":
            assert real.registry.request_task_close(shell, None).disposition == "closed"
        else:
            with pytest.raises(TaskUnavailableError):
                real.registry.request_task_close(shell, None)
        if winner == "neither":
            # The task is blank again, and its next start outlives the undoing of the first.
            again = real.begin_scan("held", shell)
        attach.set()
        undo.set()
    if winner != "start":
        assert type(outcome[0]) is TaskUnavailableError
    if winner != "close":
        real.go.set()
        start = real.ended(again if winner == "neither" else outcome[0])
        assert real.registry.request_task_close(shell, start.session_id).disposition == "closed"
    assert real.occupied() == 0


def test_every_listed_task_closes_in_one_command_and_frees_its_slot_only_after_detach(
    real: _Real, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The last slot is a replacement's: 127 blank tasks, and one that is not listed.
    tasks = [real.shell() for _ in range(TASK_EFFECT_CAPACITY - 1)]
    assert real.occupied() == len(tasks)
    drop = TaskRegistry._drop_task
    held_at_detach = []

    def dropped(registry, task, *args):
        held_at_detach.append(real.occupied())
        drop(registry, task, *args)
        assert task.task_id not in registry._tasks
        held_at_detach.append(real.occupied())

    monkeypatch.setattr(TaskRegistry, "_drop_task", dropped)
    result = real.registry.close_tasks((*((task_id, None) for task_id in tasks), ("task-" + "f" * 32, None)))

    assert [item.disposition for item in result.tasks] == ["closed"] * TASK_EFFECT_CAPACITY
    # Each slot is still counted when its task is detached, and right after.
    assert held_at_detach == [count for count in range(len(tasks), 0, -1) for _ in range(2)]
    assert real.occupied() == 0 and real.registry.list_tasks().tasks == ()
    assert real.shell()
