"""Saved rail and database state across a killed owner and two new owners."""

import json
from contextlib import closing

import pytest

from _child_process import Child, run_child
from namisync.db.claims import DatabaseInUse, acquire_database_claim
from namisync.db.recovery import DesktopRecovery
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_port import TaskUnavailableError
from namisync.interfaces.web.drain import TaskRegistry
from tests.interfaces.web._drain_fixtures import _open_saved_tasks


_CHILD = "from tests.interfaces.web._recovery_child import run; run()"


@pytest.mark.parametrize("lost_store", [False, True])
def test_broken_audit_can_drop_both_claims_during_failed_shutdown_but_only_death_reopens(tmp_path, lost_store):
    app = tmp_path / "app"
    child = Child(_CHILD, str(tmp_path), "broken", "after")
    try:
        prior = child.read()
        with (acquire_database_claim(app / "ledger.db", exclusive=True),
              acquire_database_claim(app / "history.db", exclusive=True)):
            with pytest.raises(DatabaseInUse), closing(DesktopRecovery(app / "recovery.db")):
                pytest.fail("second desktop admitted")
    finally:
        child.kill()
    if lost_store:
        # Reacquire and close the app path lease after Windows retires the killed owner's handles.
        run_child(_CHILD, str(tmp_path), "read", "after")
        (app / "recovery.db").rename(app / "recovery.lost")
    first, second = [json.loads(run_child(_CHILD, str(tmp_path), "read", "after")) for _ in range(2)]
    assert first == second
    saved, facts = first
    assert facts["history"][0] == 1
    with NamiSyncService(app / "ledger.db", app / "history.db") as service:
        registry = TaskRegistry(service)
        _open_saved_tasks(service, registry, app / "recovery.db")
        before, = service.list_history()
        assert before.completion_status == "incomplete"
        if lost_store:
            assert not saved and not registry.list_tasks().tasks and not service._dispatcher.list()
            return
        assert saved[0]["session_id"] == prior and saved[0]["unresolved"]
        task, = registry.list_tasks().tasks
        assert task.restore_state == "interrupted"
        with pytest.raises(TaskUnavailableError):
            registry.control_integrity(task.task_id, prior, "resume")
        assert registry.control_all_tasks("resume").resumed == 0
        assert registry.control_all_tasks("cancel").canceling == 0
        assert registry.request_task_close(task.task_id, None).disposition == "closed"
        assert not service._dispatcher.list()
        assert service.list_history() == (before,)
        assert service.close().complete


def test_live_cli_writer_without_saved_rail_remains_unfinished_then_reports_its_own_terminal(tmp_path):
    (tmp_path / "source").mkdir()
    child = Child("from tests.interfaces.web._recovery_child import live_cli; live_cli()", str(tmp_path))
    try:
        assert child.read() == "writing"
        with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
            registry = TaskRegistry(service)
            _open_saved_tasks(service, registry, tmp_path / "recovery.db")
            before, = service.list_history()
            assert before.completion_status == "incomplete" and before.history_holds == "unfinished"
            assert not registry.list_tasks().tasks and not service._dispatcher.list()
            child.process.stdin.write("finish\n")
            child.process.stdin.flush()
            assert child.read() == "0"
            after, = service.list_history()
            assert after.run_token == before.run_token and after.completion_status == "finalized"
            assert not registry.list_tasks().tasks
    finally:
        child.kill()


@pytest.mark.parametrize("side", ("before", "after"))
@pytest.mark.parametrize("transition", (
    "admit", "replace", "cleanup", "close", "execute", "refresh", "check", "release",
))
def test_desktop_commit_survives_process_death(tmp_path, transition, side):
    child = Child(_CHILD, str(tmp_path), transition, side)
    try:
        before, facts = json.loads(child.read())
    finally:
        child.kill()

    opened = [json.loads(run_child(_CHILD, str(tmp_path), "read", side)) for _ in range(2)]
    assert opened[0] == opened[1]
    tasks, after = opened[0]
    assert facts == after
    assert facts["target"] == [] and facts["files"] == {"one.txt": "review me"}
    assert facts["ledger"][0] == 0
    assert facts["history"][0] == (1 if transition in ("check", "refresh", "release") else 0)
    if side == "before" and transition != "cleanup":
        assert tasks == before
    elif transition == "close":
        assert not tasks
    elif transition == "admit":
        assert len(tasks) == 1 and tasks[0]["kind"] == "sync-plan" and not tasks[0]["unresolved"]
    elif transition in ("replace", "cleanup"):
        assert tasks[-1]["predecessor_id"] == before[0]["task_id"]
        assert tasks[-1]["predecessor_session"] == before[0]["session_id"]
        assert tasks[-1]["task_id"] != before[0]["task_id"]
        if transition == "replace" or side == "before":
            assert len(tasks) == 2 and tasks[0] == {**before[0], "close_only": True}
        else:
            assert len(tasks) == 1
    elif transition == "release":
        assert tasks == [{**before[0], "unresolved": False, "last_run": before[0]["request_id"]}]
    else:
        assert len(tasks) == 1 and tasks[0]["task_id"] == before[0]["task_id"]
        assert tasks[0]["unresolved"] and tasks[0]["session_id"] != before[0]["session_id"]
        assert tasks[0]["folders"] == before[0]["folders"]
        assert tasks[0]["options"] == before[0]["options"]
        if transition == "execute":
            assert tasks[0]["request_id"] != before[0]["request_id"]
            decision = tasks[0]["execution"]
            assert decision["plan_request_id"] == before[0]["request_id"]
            assert decision["revision"] == 2
            assert decision["commitment"]["ledger_instance_id"] == tasks[0]["ledger_instance_id"]


@pytest.mark.parametrize("transition,side", [
    *((transition, side) for transition in ("hold", "withdraw", "resume", "start", "open", "clear")
      for side in ("before", "after")),
    *((transition, side) for transition in ("waiting", "held", "released") for side in ("exit", "kill")),
])
def test_saved_queue_survives_two_cold_launches_at_each_boundary(tmp_path, transition, side):
    if transition in ("open", "clear"):
        run_child(_CHILD, str(tmp_path), "held", "exit")
    if side == "exit":
        before, = json.loads(run_child(_CHILD, str(tmp_path), transition, side))
    else:
        child = Child(_CHILD, str(tmp_path), transition, side)
        try:
            before, = json.loads(child.read())
        finally:
            child.kill()
    first, second = [json.loads(run_child(_CHILD, str(tmp_path), "read", side)) for _ in range(2)]
    assert first == second
    [task], facts = first
    assert facts["ledger"][0] == 0 and facts["target"] == []
    queue = before["queue"]
    if transition in ("withdraw", "start") and side == "after":
        queue = None
    elif transition in ("hold", "resume", "start"):
        queue["held"] = (transition == "hold") == (side == "after") and transition != "start"
    elif transition in ("open", "clear"):
        queue["opening"] = (transition == "open") == (side == "after")
    assert task == {**before, "queue": queue}


def test_first_new_admission_preserves_cold_order_and_omits_drafts(tmp_path):
    child = Child(_CHILD, str(tmp_path), "replace", "after")
    try:
        child.read()
    finally:
        child.kill()

    def launch(action):
        return json.loads(run_child(_CHILD, str(tmp_path), action, "after"))

    cold, facts = launch("read")
    assert len(cold) == 2 and cold[1]["predecessor_id"] == cold[0]["task_id"]
    saved, after = launch("append")
    assert after == facts
    assert len(saved) == 3 and saved[:2] == cold
    assert launch("read") == launch("read") == [saved, facts]
