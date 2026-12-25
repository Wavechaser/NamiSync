"""Saved rail and database state across a killed owner and two new owners."""

import json

import pytest

from _child_process import Child, run_child


_CHILD = "from tests.interfaces.web._recovery_child import run; run()"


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
