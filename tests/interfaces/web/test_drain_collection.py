"""Host observations under concurrent readers, lost replies and shutdown."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from namisync.interfaces.task_port import TaskUnavailableError
from namisync.interfaces.web.drain import ObservationConflictError
from tests.interfaces.web._drain_fixtures import (
    SESSION, _event, _record, _registry, _start,
)


@pytest.mark.parametrize("wait", [0, -1, False, None, float("nan"), float("inf"), 26])
def test_snapshot_wait_is_bounded(wait):
    with pytest.raises(ValueError):
        _registry(snapshot_wait=wait)


def test_no_change_and_repeated_reads_are_inert():
    registry, service = _registry(snapshot_wait=0.01)
    start = _start(registry)
    first = registry.read_task_snapshot(start.task_id, SESSION, after_revision=None)
    copy = registry.read_task_snapshot(start.task_id, SESSION, after_revision=first["revision"])
    assert first == copy and first is not copy
    assert not service.reobserve_calls
    for revision in (-1, True, 1.0, first["revision"] + 1):
        with pytest.raises(ValueError):
            registry.read_task_snapshot(start.task_id, SESSION, after_revision=revision)
    with pytest.raises(TaskUnavailableError):
        registry.read_task_snapshot(start.task_id, "b" * 32, after_revision=None)


@pytest.mark.parametrize("action", ["progress", "shutdown", "failure", "terminal"])
def test_concurrent_readers_wake_without_competing_for_delivery(monkeypatch, action):
    registry, service = _registry(snapshot_wait=5)
    start = _start(registry)
    task = registry._tasks[start.task_id]
    snapshot = registry.read_task_snapshot(start.task_id, SESSION, after_revision=None)
    waiting = Event()
    count = 0
    wait = task.condition.wait

    def entered(timeout):
        nonlocal count
        count += 1
        if count == 2:
            waiting.set()
        return wait(timeout)

    monkeypatch.setattr(task.condition, "wait", entered)
    with ThreadPoolExecutor(2) as pool:
        reads = [pool.submit(registry.read_task_snapshot, start.task_id, SESSION,
                             after_revision=snapshot["revision"]) for _ in range(2)]
        assert waiting.wait(1)
        if action == "shutdown":
            registry.begin_close()
        elif action == "failure":
            service.sink.fail(SESSION)
        elif action == "progress":
            service.sink(_event(2, "Progress"))
        else:
            service.sink(_record())
        if action in ("shutdown", "failure"):
            for read in reads:
                with pytest.raises(TaskUnavailableError if action == "shutdown" else ObservationConflictError):
                    read.result(1)
        else:
            accepted = reads[0].result(1)
            assert reads[1].result(1) == accepted
            assert accepted["revision"] == snapshot["revision"] + 1
            assert accepted["session_state"] == ("active" if action == "progress" else "completed")
    assert not service.reobserve_calls


def test_lost_terminal_response_first_attachment_and_close_hold():
    registry, service = _registry()
    start = _start(registry)
    service.sink(_event(2, "Terminal"))
    service.sink(_record())
    listed, = registry.list_tasks().tasks
    assert listed.session_state == "active" and not listed.session_released
    final = registry.read_task_snapshot(listed.task_id, SESSION, after_revision=None)
    revision = final["revision"]
    final["terminal_result"]["headline"] = "changed"
    for after in (None, revision - 1, revision):
        again = registry.read_task_snapshot(start.task_id, SESSION, after_revision=after)
        assert again["revision"] == revision
        assert again["terminal_result"]["headline"] == "success"
        assert registry.request_task_close(start.task_id, SESSION).disposition == "pending"
    for wrong in (True, revision - 1, revision + 1):
        with pytest.raises(TaskUnavailableError):
            registry.release_terminal_session(start.task_id, SESSION, wrong)
    assert not service.lifecycle_calls and not service.reobserve_calls
    registry.release_terminal_session(start.task_id, SESSION, revision)
    assert registry.list_tasks().tasks[0].session_state == "completed"
    assert registry.request_task_close(start.task_id, SESSION).disposition == "closed"
    assert [entry[0] for entry in service.lifecycle_calls] == ["release_task_session", "close_task"]
    assert service.lifecycle_calls[0][-1].terminal_event == _event(2, "Terminal")
