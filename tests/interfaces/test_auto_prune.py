"""Desktop automatic pruning across admissions, maintenance and process boundaries."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from threading import Event
from time import monotonic, sleep

import pytest

from namisync.db import prune
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.db.settings import SemanticSettingsStore
from namisync.interfaces.service import NamiSyncService
from namisync.workflows.runtime import PruneRefused

from _child_process import Child
from _db_fixtures import FakeClock, seed_prunable_run, snapshot_query
from tests.interfaces._location_cli import _databases, _real, _texts


def _service(folder):
    ledger, history = folder / "ledger.db", folder / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    SemanticSettingsStore(folder / "settings.json").set_auto_prune((30, 365))
    seed_prunable_run(history)
    seed_prunable_run(history, 400)
    return NamiSyncService(ledger, history)


def _until(predicate):
    deadline = monotonic() + 10
    while not predicate():
        assert monotonic() < deadline
        sleep(0.005)


def _finished(service):
    _until(lambda: not service._pruning)
    running, error, last = service.prune_status()
    assert not running and not error
    return last[1] if last else 0


@pytest.mark.parametrize("enable", [None, (30, 365)])
def test_commit_rechecks_once_and_only_manual_pruning_compacts_free_pages(
    tmp_path, monkeypatch, enable,
):
    from namisync.workflows import runtime

    history = initialize_history(tmp_path / "history.db")
    with closing(sqlite3.connect(history)) as db:
        db.execute("CREATE TABLE disposable AS SELECT zeroblob(65536)")
        db.execute("DROP TABLE disposable")
    reviews = []
    read = prune.review_history_prune

    def observe(*args):
        reviews.append(read(*args))
        return reviews[-1]

    with NamiSyncService(tmp_path / "ledger.db", history) as service:
        other = service.review_prune(all_details_days=31)
        monkeypatch.setattr(runtime, "review_history_prune", observe)
        monkeypatch.setattr(prune, "review_history_prune", observe)
        review = service.review_prune()
        assert review.reclaimable_bytes > 0 and len(reviews) == 1
        assert review.token == reviews[0].token
        with pytest.raises(PruneRefused, match="differ"):
            service.commit_prune(other.token, enable=enable)
        assert len(reviews) == 2 and not service.read_settings().auto_prune
        result = service.commit_prune(review.token, enable=enable)
        assert reviews == [reviews[0]] * 3
        assert result.compacted is (enable is None)
        assert result.enabled is (enable is not None)


def test_waiting_inventory_wins_before_another_batch(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    with _service(tmp_path) as service, ThreadPoolExecutor(1) as pool:
        waiting, resume = Event(), Event()
        condition = service._lifecycle._condition
        wait = condition.wait

        def slow_wake(timeout):
            waiting.set()
            result = wait(timeout)
            # Give the maintenance thread the lock before the notified start.
            condition.release()
            try:
                assert resume.wait(10)
            finally:
                condition.acquire()
            return result

        monkeypatch.setattr(condition, "wait", slow_wake)

        remove = prune._remove_run

        def batch(connection, run):
            nonlocal start
            assert start is None
            start = pool.submit(service.start_inventory, root_path=str(root))
            assert waiting.wait(5)
            return remove(connection, run)

        monkeypatch.setattr(prune, "_BATCH_RUNS", 1)
        monkeypatch.setattr(prune, "_remove_run", batch)
        start = None
        try:
            service.start_auto_prune()
            assert _finished(service) == 1
        finally:
            resume.set()
        session = start.result(10)
        service.observe(session.session_id, lambda _update: None)
        assert service.wait(session.session_id).state == "completed"
        service.close_session(session.session_id)
        monkeypatch.setattr(prune, "_remove_run", remove)
        service.start_auto_prune()
        assert _finished(service) == 2
        service.start_auto_prune()
        assert not service._pruning


@pytest.mark.parametrize("retry", ["tomorrow", "manual", "disable", "restore"])
def test_failed_write_rolls_back_the_batch_and_retries_after_recovery(tmp_path, monkeypatch, retry):
    with _service(tmp_path) as service:
        if retry == "restore":
            service.backup_databases()
            backup = next(tmp_path.glob("history.db.backup-*"))
        clock = FakeClock(datetime.now(timezone.utc))
        service._runtime.clock = clock
        remove = prune._remove_run

        def fail(connection, run):
            removed = remove(connection, run)
            if run["id"] == 2:
                raise sqlite3.OperationalError("disk full")
            return removed

        monkeypatch.setattr(prune, "_remove_run", fail)
        service.start_auto_prune()
        _until(lambda: not service._pruning)
        _, failure, last = service.prune_status()
        assert failure.reason == "write-failed" and last is None
        monkeypatch.setattr(prune, "_remove_run", remove)
        service.start_auto_prune()
        assert not service._pruning
        review = service.review_prune()
        assert review.stage_one.items == review.stage_two.items == 1
        if retry == "manual":
            assert service.commit_prune(review.token).check == "pruned"
        elif retry == "restore":
            assert service.restore_database("history", backup).auto_prune_disabled
        elif retry == "disable":
            service.disable_auto_prune()
        else:
            clock.value += timedelta(days=1)
        if retry != "tomorrow":
            assert service.prune_status()[1] is None and service._prune_day is None
        if retry in ("disable", "restore"):
            assert not service.read_settings().auto_prune
            SemanticSettingsStore(service.settings_path).set_auto_prune((30, 365))
        service.start_auto_prune()
        assert _finished(service) == 2


def test_restore_between_settings_read_and_claim_protects_restored_details(tmp_path, monkeypatch):
    with _service(tmp_path) as service, NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as other:
        other.backup_databases()
        backup = next(tmp_path.glob("history.db.backup-*"))
        assert other.commit_prune(other.review_prune().token).check == "pruned"
        runtime = service._runtime
        check = runtime._require_prunable_history

        def restore_before_claim():
            check()
            assert other.restore_database("history", backup).auto_prune_disabled

        monkeypatch.setattr(runtime, "_require_prunable_history", restore_before_claim)
        with pytest.raises(PruneRefused) as refused:
            runtime.prune_when_idle(runtime.clock.now().astimezone().date(), 0)
        assert refused.value.reason == "disabled"
        review = other.review_prune()
        assert review.stage_one.items == review.stage_two.items == 1


def test_bad_settings_leave_today_available_and_listing_yields_to_prune(tmp_path, monkeypatch):
    with _service(tmp_path) as service, ThreadPoolExecutor(2) as pool:
        settings = service.settings_path.read_bytes()
        service.settings_path.write_text("{", encoding="utf-8")
        service.start_auto_prune()
        assert _finished(service) == 0 and service._prune_day is None
        service.settings_path.write_bytes(settings)
        listing = service._runtime.list_database_leftovers

        def beside_listing(operation, *args):
            entered, release = Event(), Event()

            def hold():
                entered.set()
                assert release.wait(5)
                return listing()

            monkeypatch.setattr(service._runtime, "list_database_leftovers", hold)
            files = pool.submit(service.list_database_leftovers)
            try:
                assert entered.wait(5)
                future = pool.submit(operation, *args)
                _until(lambda: service._manual_claims == 2 or future.done())
                assert not future.done()
            finally:
                release.set()
            files.result(5)
            return future.result(5)

        review = beside_listing(service.review_prune)
        assert beside_listing(service.commit_prune, review.token).stage_two.items == 1


@pytest.mark.parametrize("closing_during", ["batch", "collection"])
def test_close_waits_for_deferred_collection_or_skips_it(tmp_path, monkeypatch, closing_during):
    with _service(tmp_path) as service, ThreadPoolExecutor(1) as pool:
        entered, release, collected = Event(), Event(), Event()
        messages = []

        def hold():
            entered.set()
            assert release.wait(10)

        def collect():
            collected.set()
            hold()

        def batch(day, after):
            assert not service.run_when_idle(collect, collection=True)
            if closing_during == "batch":
                hold()

        monkeypatch.setattr(service._runtime, "prune_when_idle", batch)
        service.start_auto_prune()
        try:
            assert entered.wait(5)
            closing = pool.submit(service.finish_maintenance, messages.append)
            _until(lambda: messages or closing.done())
            assert not closing.done()
        finally:
            release.set()
        closing.result(5)
        _until(lambda: not service._pruning)
        assert messages == ["prune", None]
        assert collected.is_set() == (closing_during == "collection")


@pytest.mark.parametrize("action", ["prune", "backup", "close"])
def test_manual_work_and_close_get_the_next_turn(tmp_path, monkeypatch, action):
    with _service(tmp_path) as service, ThreadPoolExecutor(1) as pool:
        entered, release = Event(), Event()
        remove = prune._remove_run

        def hold(connection, run):
            if run["id"] == 1:
                entered.set()
                assert release.wait(15)
            return remove(connection, run)

        monkeypatch.setattr(prune, "_BATCH_RUNS", 1)
        monkeypatch.setattr(prune, "_remove_run", hold)
        service.start_auto_prune()
        try:
            assert entered.wait(10)
            service.start_auto_prune()
            if action == "close":
                messages = []
                future = pool.submit(service.finish_maintenance, messages.append)
                _until(lambda: messages)
            else:
                future = pool.submit(service.review_prune if action == "prune" else service.backup_databases)
                _until(lambda: service._manual_claims)
            assert not future.done()
        finally:
            release.set()
        result = future.result(10)
        if action == "close":
            assert messages == ["prune", None]
            service.start_auto_prune()
        elif action == "prune":
            assert result.stage_two.items == 1
            assert service.commit_prune(result.token).stage_two.items == 1
        else:
            assert result.contract.state == "ready"
        assert _finished(service) == (2 if action == "prune" else 1)


_PAUSE = """
import sys, time
from namisync.db import prune
from namisync.interfaces.service import NamiSyncService
where, ledger, history = sys.argv[1:]
prune._BATCH_RUNS = 1
remove = prune._remove_run
def pause(connection, run):
    result = remove(connection, run)
    if where == "inside" and run["id"] == 2:
        print("inside", flush=True)
        time.sleep(60)
    return result
prune._remove_run = pause
with NamiSyncService(ledger, history) as service:
    idle = service.run_when_idle
    def between(operation):
        result = idle(operation)
        if where == "between":
            print("between", flush=True)
            time.sleep(60)
        return result
    service.run_when_idle = between
    service.start_auto_prune()
    while service._pruning:
        time.sleep(.01)
"""


@pytest.mark.parametrize("where", ["inside", "between"])
def test_kill_then_resume_whole_stages(tmp_path, where):
    with _service(tmp_path):
        pass
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    child = Child(_PAUSE, where, str(ledger), str(history))
    try:
        assert child.read() == where
    finally:
        child.kill()
    sql = """SELECT run.id, stage, items, (SELECT count(item_order) FROM history_events WHERE run_id=run.id)
             FROM history_runs run LEFT JOIN history_prune_marks ON run_id=run.id ORDER BY run.id"""
    assert list(snapshot_query(history, sql)) == [(1, 1, 1, 0), (2, None, None, 1)]
    with NamiSyncService(ledger, history) as service:
        service.start_auto_prune()
        assert _finished(service) == 2
    assert list(snapshot_query(history, sql)) == [(1, 1, 1, 0), (2, 2, 1, 0)]


_SYNC = """
import io, sys
from namisync.interfaces.cli import main
from namisync.workflows.runtime import LocalWorkflowRuntime
original = LocalWorkflowRuntime._stamped_observer
def held(*args):
    observer = original(*args)
    print("claimed", flush=True)
    sys.stdin.readline()
    return observer
LocalWorkflowRuntime._stamped_observer = held
sys.exit(main(stderr=io.StringIO()))
"""


def test_cli_sync_and_automatic_pass_exclude_one_another(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file").write_bytes(b"contents")
    sync = ("sync", str(source), str(target), *_databases(tmp_path))
    with _service(tmp_path) as service:
        code, plan = _real(tmp_path, *sync, "--plan-only")
        assert code == 0
        commit = (*sync, "--commit", plan["token"])
        history = tmp_path / "history.db"
        runs = "SELECT id, run_token FROM history_runs ORDER BY id"
        before = snapshot_query(history, runs)
        remove = prune._remove_run
        refusals = []

        def during(connection, run):
            # Run the command during exactly one exclusive claim.
            refusals.append(_real(tmp_path, *commit))
            service.disable_auto_prune()
            return remove(connection, run)

        monkeypatch.setattr(prune, "_BATCH_RUNS", 1)
        monkeypatch.setattr(prune, "_remove_run", during)
        service.start_auto_prune()
        assert _finished(service) == 1
        [(code, refused)] = refusals
        # The committed pair remains readable. History's exclusive claim
        # blocks execution at admission without blocking the read-only plan.
        assert (code, refused["reason"], refused["reason_detail"]) == (3, "admission-refused", "execution")
        assert refused["review"]["readiness"] == "ready"
        assert f"Database maintenance is in progress on {history}" in _texts(refused)
        assert {"commit", "execution", "result"}.isdisjoint(refused)
        assert snapshot_query(history, runs) == before
        assert not list(target.iterdir())
        monkeypatch.setattr(prune, "_remove_run", remove)
        SemanticSettingsStore(service.settings_path).set_auto_prune((30, 365))
        child = Child(_SYNC, *commit, "--json")
        try:
            assert child.read() == "claimed"
            service.start_auto_prune()
            assert _finished(service) == 1
            child.process.stdin.write("\n")
            child.process.stdin.flush()
            assert json.loads(child.read())["result"]["headline"] == "success"
            assert child.process.wait(10) == 0
        finally:
            child.kill()
        assert (target / "file").read_bytes() == b"contents"
        service.start_auto_prune()
        assert _finished(service) == 2
