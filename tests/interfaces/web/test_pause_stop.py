"""Stop all withdraws other work before opening a saved continuation."""

import json
from time import monotonic, sleep

import pytest

from _child_process import Child
from namisync.db.claims import DatabaseInUse, acquire_database_claim
from namisync.db.recovery import saved_work_blocks
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.paths import AppPaths
from namisync.workflows import RecoveryRefused
from tests.interfaces.web._drain_fixtures import _open_saved_tasks, _recovery_desktop, _wait_terminal_snapshot
from tests.interfaces.web._recovery_child import _await_pause, _pause_execution, _pause_integrity


@pytest.mark.parametrize("reopen", [False, True])
def test_resume_all_leaves_only_offline_pause_and_explains_it(tmp_path, reopen):
    def resume(service, registry, store):
        (tmp_path / "first").rename(tmp_path / "unmounted")
        assert registry.control_all_tasks("resume").resumed == 2
        done = _wait_terminal_snapshot(registry, ready.task_id, ready.session_id)
        assert done["session_state"] == "completed"
        blocked = _await_pause(service, offline.session_id)
        assert blocked.started_at == original.started_at
        assert [t.session_id for t in store.read() if t.queue] == [offline.session_id]
        revision = None
        deadline = monotonic() + 5
        while monotonic() < deadline:
            snapshot = registry.read_task_snapshot(offline.task_id, offline.session_id, after_revision=revision)
            if snapshot.get("resume_notice"):
                break
            revision = snapshot["revision"]
        assert "Reconnect" in snapshot["resume_notice"]
        assert snapshot["session_progress"] == "continuation" and snapshot["can_resume"]
        (tmp_path / "unmounted").rename(tmp_path / "first")
        assert service.get_session(offline.session_id).state == "paused"
        assert registry.control_execution(offline.task_id, offline.session_id, "resume").accepted
        assert _wait_terminal_snapshot(registry, offline.task_id, offline.session_id)["session_state"] == "completed"

    for folder in ("first", "second", "out1", "out2"):
        (tmp_path / folder).mkdir()
    with _recovery_desktop(tmp_path) as (service, registry, store):
        offline = _pause_execution(service, registry, tmp_path / "first", tmp_path / "out1")
        original = _await_pause(service, offline.session_id)
        ready = _pause_execution(service, registry, tmp_path / "second", tmp_path / "out2",
                                 plan_id="5" * 32, command_id="9" * 32)
        _await_pause(service, ready.session_id)
        if not reopen:
            resume(service, registry, store)
            return
    with _recovery_desktop(tmp_path) as opened:
        resume(*opened)


@pytest.mark.parametrize("single", [True, False])
def test_stop_unopened_integrity_preserves_results_and_settles_before_next_load(tmp_path, single):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("one")
    with _recovery_desktop(tmp_path) as (service, registry, store):
        check = _pause_integrity(service, registry, source)
        _await_pause(service, check.session_id)
        prefix = service.get_history_items(check.request_id)
        assert len(prefix.items) == 1
        if not single:
            execution = _pause_execution(service, registry, source, target)
            _await_pause(service, execution.session_id)

    with _recovery_desktop(tmp_path) as (service, registry, store):
        load = service._runtime.load_input
        opened = []

        def observe(saved, checkpoint):
            if opened:
                assert service.get_session(check.session_id).result.disposition == "ran"
            opened.append(saved.session_id)
            return load(saved, checkpoint)

        service._runtime.load_input = observe
        if single:
            assert registry.control_integrity(check.task_id, check.session_id, "cancel").accepted
            assert opened == [check.session_id]
        else:
            assert registry.control_all_tasks("cancel").canceling == 2
            assert opened == [check.session_id, execution.session_id]
        ended = _wait_terminal_snapshot(registry, check.task_id, check.session_id)
        assert ended["session_state"] == "canceled"
        assert ended["terminal_result"]["disposition"] == "ran"
        assert service.get_history_items(check.request_id) == prefix
        assert all(task.queue is None for task in store.read())


_STOP = """
import sys
from pathlib import Path
from threading import Event
from time import sleep

from namisync.core.session import Canceled
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.drain import TaskRegistry
from namisync.interfaces.web.paths import AppPaths
from tests.interfaces.web._drain_fixtures import (
    _open_saved_tasks, _start, _wait_terminal_snapshot, _release_terminal,
)

root = Path(sys.argv[1])
paths = AppPaths.from_root(root / "app")
service = NamiSyncService(paths.ledger, paths.history)
registry = TaskRegistry(service)
store = _open_saved_tasks(service, registry, paths.recovery)
(root / "other").mkdir()
plan = _start(registry, source=str(root / "source"), target=str(root / "other"))
_wait_terminal_snapshot(registry, plan.task_id, plan.session_id)
_release_terminal(registry, plan.task_id, plan.session_id)
entered = Event()

class Busy:
    def acquire(self, resources, canceled, on_external_wait=None):
        entered.set()
        while not canceled():
            sleep(0.01)
        raise Canceled()

service._dispatcher._lock_provider = Busy()
other = registry.start_execution(
    plan.task_id, request_id=plan.request_id, expected_revision=0,
    destructive_acknowledged=False, command_id="8" * 32, wire_intent=("execute",),
)
assert entered.wait(5)
assert registry.control_all_tasks("pause").held == 1

def die_while_loading(saved, checkpoint):
    assert saved.queue.started_at and saved.queue.opening
    assert service.get_session(other.session_id).state in ("canceling", "canceled")
    assert next(t for t in store.read() if t.session_id == other.session_id).queue is None
    print(saved.session_id, flush=True)
    sys.stdin.read()

service._runtime.load_input = die_while_loading
registry.control_all_tasks("cancel")
raise AssertionError("did not open the saved pause")
"""


@pytest.mark.parametrize("integrity", [False, True])
def test_kill_opening_pause_during_stop_all_keeps_only_that_pause(tmp_path, integrity):
    if integrity:
        source = tmp_path / "source"
        source.mkdir()
        (source / "one.txt").write_text("one")
        with _recovery_desktop(tmp_path) as (service, registry, store):
            check = _pause_integrity(service, registry, source)
            _await_pause(service, check.session_id)
            saved_id = check.session_id
    else:
        child = Child("from tests.interfaces.web._recovery_child import run; run()",
                      str(tmp_path), "pause", "kill")
        try:
            [saved], _ = json.loads(child.read())
            saved_id = saved["session_id"]
        finally:
            child.kill()
    stopping = Child(_STOP, str(tmp_path))
    try:
        assert stopping.read() == saved_id
    finally:
        stopping.kill()

    paths = AppPaths.from_root(tmp_path / "app")
    for main in (paths.ledger, paths.history):
        deadline = monotonic() + 5
        while True:
            try:
                with acquire_database_claim(main, exclusive=True) as claim:
                    assert saved_work_blocks(main, claim)
                break
            except DatabaseInUse:
                if monotonic() >= deadline:
                    raise
                sleep(0.02)
    for launch in range(2):
        with NamiSyncService(paths.ledger, paths.history) as service:
            registry = TaskRegistry(service)
            store = _open_saved_tasks(service, registry, paths.recovery)
            [task] = [t for t in registry.list_tasks().tasks if t.session_id]
            assert task.session_id == saved_id and task.restore_state == "opening"
            assert registry.control_all_tasks("cancel").canceling == 0
            assert registry.control_all_tasks("resume").resumed == 0
            with pytest.raises(RecoveryRefused, match="Open anyway"):
                control = registry.control_integrity if integrity else registry.control_execution
                control(task.task_id, task.session_id, "cancel")
            assert service.get_session(task.session_id).state == "paused"
            assert [t.session_id for t in store.read() if t.queue] == [task.session_id]
            if launch:
                registry.open_saved_task(task.task_id, task.session_id)
                assert registry.control_all_tasks("cancel").canceling == 1
                ended = _wait_terminal_snapshot(registry, task.task_id, task.session_id)
                assert ended["session_state"] == "canceled"
                assert ended["terminal_result"]["disposition"] == "ran"
                assert all(t.queue is None for t in store.read())
            registry.begin_close()
    assert not list((tmp_path / "other").iterdir())
