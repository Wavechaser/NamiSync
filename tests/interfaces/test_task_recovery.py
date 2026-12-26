from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace

import pytest

from _db_fixtures import NOW
from namisync.core.models import VolumeId
from namisync.core.recovery import RecoveryFolder, RecoveryQueue, RecoveryRefused, RecoveryTask
from namisync.db.recovery import DesktopRecovery
from namisync.interfaces.task_recovery import TaskRecovery


@pytest.fixture
def rail(tmp_path):
    task = RecoveryTask(
        "task-" + "1"*32, (RecoveryFolder(VolumeId("1", "NTFS"), ""),),
        None, "verify", "2"*32, "3"*32, True, ledger_instance_id="4"*32,
        queue=RecoveryQueue(3, NOW, "host", None, None, 1, held=True, started_at=NOW),
    )
    with closing(DesktopRecovery(tmp_path / "recovery.db")) as store:
        store.prepare(lambda item: None, pytest.fail)
        store.publish()
        store.commit((), (task,), [b"original"])
        yield TaskRecovery(store, (task,), lambda: (task.task_id,)), task


@pytest.mark.parametrize("change", ["task_id", "session_id", "request_id"])
def test_old_open_cannot_mark_a_different_admission(rail, change):
    recovery, task = rail
    stale = replace(task, **{change: ("task-" if change == "task_id" else "") + "7"*32})
    with pytest.raises(RecoveryRefused):
        recovery.open(stale, pytest.fail)
    assert recovery.store.read() == (task,)


@pytest.mark.parametrize("completion", ["success", "refusal", "invalid"])
def test_late_open_cannot_clear_another_mark_even_with_identical_metadata(rail, completion):
    recovery, task = rail
    opened = []

    def fail(marked):
        opened.append(marked)
        raise ValueError("invalid")

    def late(marked):
        opened.append(marked)
        # Model an abandoned handler finishing after a new Open anyway.
        with pytest.raises(ValueError):
            pool.submit(recovery.open, task, fail).result(timeout=3)
        assert opened[0] == opened[1] and opened[0] is not opened[1]
        if completion == "refusal":
            raise RecoveryRefused("abandoned")
        if completion == "invalid":
            recovery.finish_open(marked, invalid=True)

    with ThreadPoolExecutor(1) as pool, pytest.raises(RecoveryRefused, match="no longer available"):
        recovery.open(task, late)
    assert recovery.tasks[0] is opened[1]
    assert recovery.store.read() == (opened[1],)
    assert tuple(recovery.store.load(opened[1])) == (b"original",)
    recovery.finish_open(opened[1], invalid=True)
    assert recovery.store.read() == (replace(task, queue=None),)
