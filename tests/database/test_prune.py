"""History pruning through real receipt, claim, reader and maintenance boundaries."""

from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from itertools import product
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from unittest.mock import patch

import pytest

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome, PhaseChanged
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import ItemRecordingReason
from namisync.core.integrity import IntegrityMode, IntegrityOutcome, IntegrityResult
from namisync.core.planning import OperationKind
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db import prune
from namisync.db.claims import acquire_database_claim, hold_maintenance_claims
from namisync.db.connections import connect_history_reader, connect_history_writer
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.history import (
    HistoryClassificationQuery, HistoryContext, HistoryIntegrityError,
    HistoryRepository, HistoryStore, HistoryWindowPolicy,
)
from namisync.db.maintenance import backup_database, restore_database
from namisync.db.prune import (
    PruneCheck, PruneStage, commit_history_prune, is_prune_token, review_history_prune,
)
from namisync.db.schema import initialize_history, initialize_ledger

from _db_fixtures import FakeClock, NOW, snapshot_query


LATER = NOW + timedelta(days=1)
NOOP = ItemOutcome("a" * 32, "noop", "a", Outcome.SUCCEEDED)
COPY = ItemOutcome("b" * 32, "copy", "b", Outcome.SUCCEEDED)


def _record(path, items, *, number=1, end=NOW, start=1, final=True, policy=HistoryWindowPolicy()):
    record = SessionRecord(
        SessionId(f"{number:032x}"), "sync", SessionState.PENDING, (), b"opaque", True, 1, end,
    )
    with HistoryStore(path, clock=FakeClock(end), window_policy=policy) as store:
        with closing(store.observer(record, HistoryContext(str(number), "host"))) as observer:
            for seq, item in enumerate(items, start):
                observer.on_event(Envelope(record.session_id, seq, end, CORE_EVENT_SCHEMA_VERSION, item))
            if final:
                observer.finalize(OperationResult(SessionState.COMPLETED))


def _review(path, b=NOW, a=LATER):
    with closing(connect_history_reader(path)) as connection:
        return review_history_prune(connection, a, b)


def _commit(path, review, b=NOW, *, exclusive=True):
    with closing(DatabaseConnectionOwner(path, history=True)) as db:
        with acquire_database_claim(path, exclusive=exclusive) as claim:
            return commit_history_prune(
                path, database=db, claim=claim, cutoff_a=LATER, cutoff_b=b, token=review.token,
            )


def _summaries(path):
    results = []
    for query in (
        HistoryClassificationQuery(),
        HistoryClassificationQuery(("incomplete-scan", "user-deselected"), "update"),
        HistoryClassificationQuery(("user-deselected",), "mkdir"),
    ):
        with HistoryRepository(path, classification_query=query) as repo:
            summary = repo.get_summary("1")
            assert repo.list_summaries() == (summary,)
            results.append(summary)
    return results


@pytest.mark.parametrize("staged", [False, True])
def test_counts_and_held_positions_survive_each_route_to_stage_two(tmp_path, staged):
    path = tmp_path / "history.db"
    operations = [
        ItemOutcome(f"{i:032x}", kind, "a", outcome, reason=(None, "incomplete-scan", "user-deselected")[i % 3])
        for i, (kind, outcome) in enumerate(product(OperationKind, Outcome))
    ]
    integrity = [
        IntegrityOutcome(f"check{i}", None, None, "b", result, phase=mode.value)
        for i, (mode, result) in enumerate(product(IntegrityMode, IntegrityResult))
    ]
    degraded = [
        replace(NOOP, recording=RecordingStatus.DEGRADED,
                recording_reason=ItemRecordingReason.RECORD_WRITE_FAILED),
        replace(integrity[0], item_id="degraded", recording=RecordingStatus.DEGRADED),
    ]
    operations.append(replace(operations[1], item_id="f" * 32))
    items = operations + integrity + degraded
    _record(path, items + [operations[0], integrity[0]])
    with closing(connect_history_writer(path)) as connection:
        connection.execute("INSERT INTO history_notes VALUES ('1', 'kept through pruning')")
    note = [("1", "kept through pruning")]
    before = _summaries(path)
    size = path.stat().st_size
    if staged:
        kept = [
            op for op in operations if op.outcome in (Outcome.FAILED, Outcome.BLOCKED)
            or (op.outcome == Outcome.SUCCEEDED and op.kind not in ("noop", "mkdir"))
        ] + [
            item for item in integrity
            if item.result in ("mismatched", "modified", "missing", "unsupported", "error")
        ] + degraded
        review = _review(path)
        removed = len(items) - len(kept)
        assert review.stage_one == PruneStage(1, removed, removed + 1, NOW, NOW)
        with patch.object(prune, "datetime") as clock:
            clock.now.return_value = NOW
            assert _commit(path, review).stage_one == review.stage_one
        for old, new in zip(before, _summaries(path), strict=True):
            assert new.pruned_at.utcoffset() == timedelta(0)
            assert new == replace(old, held_item_count=len(kept), prune_stage=1,
                                  pruned_at=NOW, removed_item_count=removed)
        with HistoryRepository(path) as repo:
            after, held = 0, {}
            while after < len(kept):
                page = repo.get_item_page("1", after_order=after, limit=5, **held)
                held = dict(through_order=len(kept), removed_item_count=removed)
                assert page.through_order == len(kept)
                assert [row.item for row in page.items] == kept[after:after + 5]
                for row in page.items:
                    after += 1
                    assert row.item_order == after and row.event_seq == items.index(row.item) + 1
                assert page.next_after_order == after and page.has_more == (after < len(kept))
            assert page.removed_item_count == removed
            assert len(repo.get_item_page(
                "1", after_order=2, through_order=3, removed_item_count=removed,
            ).items) == 1
            with pytest.raises(ValueError, match="exceeds durable"):
                repo.get_item_page(
                    "1", through_order=len(kept) + 1, removed_item_count=removed,
                )
            for through, count in ((3, None), (None, removed)):
                with pytest.raises(ValueError, match="needs its removed item count"):
                    repo.get_item_page("1", through_order=through, removed_item_count=count)
            with pytest.raises(ValueError, match="needs its traversal's watermark"):
                repo.get_item_page("1", after_order=3)
            events = repo.get_event_page("1")
            assert events.events[-1].duplicate_of_seq == 1
            assert events.events[-1].event_seq < events.through_seq
        assert not _review(path).stage_one.runs
        assert snapshot_query(path, "SELECT * FROM history_notes") == note

    review = _review(path, LATER)
    with patch.object(prune, "datetime") as clock:
        clock.now.return_value = LATER
        result = _commit(path, review, LATER)
    assert result.check == PruneCheck.PRUNED and result.compacted and path.stat().st_size < size
    assert result.stage_two == review.stage_two
    assert snapshot_query(path, "SELECT * FROM history_notes") == note
    for old, new in zip(before, _summaries(path), strict=True):
        assert new == replace(old, held_item_count=0, prune_stage=2,
                              pruned_at=LATER, removed_item_count=len(items))
    with HistoryRepository(path) as repo:
        assert repo.get_item_page("1").through_order == 0
        assert not repo.get_event_page("1").events
    assert _review(path, LATER).stage_two == PruneStage()


def test_linked_rejections_and_full_duplicates_of_hash_only_receipts(tmp_path):
    path = tmp_path / "history.db"
    first = replace(NOOP, path="x" * 1000)
    rejected = replace(COPY, path="y" * 1000)
    _record(path, [first], final=False)
    _record(path, [first, rejected], start=2, final=False,
            policy=HistoryWindowPolicy(max_event_bytes=512))
    _record(path, [rejected, first, PhaseChanged("verify")], start=5)
    before = _summaries(path)
    review = _review(path)
    assert _commit(path, review).stage_one == PruneStage(1, 1, 3, NOW, NOW)
    with HistoryRepository(path) as repo:
        assert [e.event_seq for e in repo.get_event_page("1").events] == [3, 5, 7]
    assert _commit(path, _review(path, LATER), LATER).stage_two == PruneStage(1, 0, 1, NOW, NOW)
    with HistoryRepository(path) as repo:
        event, phase = repo.get_event_page("1").events
        assert phase.event_seq == 7 and phase.envelope.body == PhaseChanged("verify")
        assert event.event_seq == 3 and event.envelope is None
    for old, new in zip(before, _summaries(path), strict=True):
        assert new == replace(old, held_item_count=0, prune_stage=2,
                              pruned_at=new.pruned_at, removed_item_count=1)


def test_one_snapshot_two_cuts_and_population_bound_confirmation(tmp_path):
    path = tmp_path / "history.db"
    _record(path, [NOOP])
    _record(path, [NOOP], number=2, end=LATER)
    _record(path, [], number=3)
    _record(path, [NOOP], number=4, final=False)
    _record(path, [COPY], number=5)
    with closing(connect_history_reader(path)) as connection:
        connection.execute("BEGIN")
        review = review_history_prune(connection, LATER, NOW)
        assert is_prune_token(review.token)
        assert review.stage_one == PruneStage(1, 1, 1, NOW, NOW)
        assert review.stage_two == PruneStage()
        other = tmp_path / "other.db"
        _record(other, [replace(NOOP, path="another")])
        assert _review(other).stage_one == review.stage_one
        assert _commit(other, review).check == PruneCheck.CHANGED
        assert review == _review(path, a=NOW + timedelta(seconds=1))
        with pytest.raises(ValueError, match="exclusive"):
            _commit(path, review, exclusive=False)
        _record(path, [COPY], number=6, end=NOW - timedelta(days=1))
        assert review_history_prune(connection, LATER, NOW) == review
    assert _commit(path, review).check == PruneCheck.CHANGED
    with HistoryRepository(path) as repo:
        assert all(run.prune_stage is None for run in repo.list_summaries())
    current = _review(path)
    assert current.stage_two.runs == 1
    result = _commit(path, current)
    assert (result.stage_one, result.stage_two) == (current.stage_one, current.stage_two)
    for cutoff in (LATER + timedelta(seconds=1), NOW.replace(tzinfo=None)):
        with pytest.raises(ValueError):
            _review(path, cutoff)


def test_dated_confirmation_requires_both_dates_and_exact_receipts_before_commit(tmp_path):
    path = tmp_path / "history.db"
    other = tmp_path / "other.db"
    _record(path, [NOOP])
    _record(other, [replace(NOOP, path="another")])
    review = _review(path)
    token = prune.dated_prune_token(review.token, LATER, NOW)
    notified = []
    with closing(DatabaseConnectionOwner(path, history=True)) as db:
        with acquire_database_claim(path, exclusive=True) as claim:
            def commit(a, b, supplied):
                return commit_history_prune(
                    path, database=db, claim=claim, cutoff_a=a, cutoff_b=b,
                    token=supplied, bind_dates=True, committing=notified.append,
                )

            assert commit(LATER, NOW, review.token).check == PruneCheck.CHANGED
            assert commit(LATER + timedelta(days=1), NOW, token).check == PruneCheck.CHANGED
            assert commit(LATER, NOW - timedelta(days=1), token).check == PruneCheck.CHANGED
            changed = prune.dated_prune_token(_review(other).token, LATER, NOW)
            assert commit(LATER, NOW, changed).check == PruneCheck.CHANGED
            assert not notified
            assert commit(LATER, NOW, token).stage_one == review.stage_one
            assert notified == [review]


def test_marks_counts_and_held_items_are_guarded_and_checked(tmp_path):
    path = tmp_path / "history.db"
    _record(path, [NOOP, COPY, replace(NOOP, item_id="c" * 32)])
    _commit(path, _review(path))
    _record(path, [COPY], number=2, final=False)
    with closing(connect_history_writer(path)) as connection:
        for table in ("history_prune_marks", "history_prune_counts"):
            for statement in (f"INSERT INTO {table} SELECT * FROM {table}",
                              f"UPDATE {table} SET items = items", f"DELETE FROM {table}"):
                with pytest.raises(sqlite3.IntegrityError, match="maintenance"):
                    connection.execute(statement)
        connection.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
        with HistoryRepository(path) as repo:
            for run_id, stage in ((1, 2), (2, 1)):
                connection.execute(
                    "INSERT INTO history_prune_marks VALUES (?, ?, ?, 0)",
                    (run_id, stage, NOW.isoformat()),
                )
                with pytest.raises(HistoryIntegrityError, match="watermark"):
                    repo.get_item_page(str(run_id))
                connection.execute(
                    "DELETE FROM history_prune_marks WHERE run_id = ? AND stage = ?", (run_id, stage),
                )
            for damage in ("UPDATE history_prune_counts SET items = 1",
                           "UPDATE history_prune_marks SET pruned_at = 'broken'",
                           "UPDATE history_events SET event_seq = 99 WHERE run_id = 1",
                           "DELETE FROM history_events WHERE run_id = 1"):
                connection.execute(damage)
                for read in (repo.get_summary, repo.get_event_page, repo.get_item_page):
                    with pytest.raises(HistoryIntegrityError, match="watermark"):
                        read("1")
                connection.execute("UPDATE history_prune_counts SET items = 2")
                connection.execute("UPDATE history_prune_marks SET pruned_at = ?", (NOW.isoformat(),))
                connection.execute("UPDATE history_events SET event_seq = 2 WHERE run_id = 1")


def test_remove_run_rolls_back_on_dangling_links_or_missing_counts(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    _record(path, [NOOP, NOOP])
    review = _review(path)
    with monkeypatch.context() as change:
        change.setattr(prune, "_REMOVALS", prune._REMOVALS + " LIMIT 1")
        result = _commit(path, _review(path))
    assert result.check == PruneCheck.FAILED and "dangling receipt" in result.error
    assert _review(path) == review

    original = prune._remove_run

    def omit_counts(connection, run):
        connection.set_authorizer(
            lambda action, table, *_: sqlite3.SQLITE_IGNORE
            if action == sqlite3.SQLITE_INSERT and table == "history_prune_counts"
            else sqlite3.SQLITE_OK
        )
        return original(connection, run)

    monkeypatch.setattr(prune, "_remove_run", omit_counts)
    result = _commit(path, review)
    assert result.check == PruneCheck.FAILED and "watermark" in result.error
    assert _review(path) == review


def test_interrupt_as_commit_returns_counts_the_durable_batch(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    for i in (1, 2):
        _record(path, [NOOP], number=i)
    open_writer = DatabaseConnectionOwner.open_writer

    class InterruptAfterCommit:
        def __init__(self, owner, path):
            self.connection = open_writer(owner, path)

        def __getattr__(self, name):
            return getattr(self.connection, name)

        def commit(self):
            self.connection.commit()
            raise KeyboardInterrupt

    monkeypatch.setattr(prune, "_BATCH_RUNS", 1)
    monkeypatch.setattr(DatabaseConnectionOwner, "open_writer", lambda owner, path: InterruptAfterCommit(owner, path))
    result = _commit(path, _review(path))
    assert result.check == PruneCheck.INTERRUPTED
    assert result.stage_one == PruneStage(1, 1, 1, NOW, NOW)
    assert _review(path).stage_one.runs == 1


def test_batch_failure_and_busy_compaction_report_committed_counts(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    for i in (1, 2):
        _record(path, [NOOP], number=i)
    original = prune._remove_run

    def fail_second(connection, run):
        result = original(connection, run)
        if run["id"] == 2:
            connection.set_authorizer(
                lambda action, op, *_: sqlite3.SQLITE_DENY
                if action == sqlite3.SQLITE_TRANSACTION and op == "COMMIT"
                else sqlite3.SQLITE_OK
            )
        return result

    with monkeypatch.context() as change:
        change.setattr(prune, "_BATCH_RUNS", 1)
        change.setattr(prune, "_remove_run", fail_second)
        result = _commit(path, _review(path))
    assert result.check == PruneCheck.FAILED and result.error == "not authorized"
    assert result.stage_one == PruneStage(1, 1, 1, NOW, NOW)
    with closing(connect_history_reader(path)) as reader:
        reader.execute("BEGIN")
        assert reader.execute("SELECT count(*) FROM history_events").fetchone()[0] == 1
        result = _commit(path, _review(path))
    assert result.check == PruneCheck.PRUNED and result.error is None and result.compacted
    assert result.stage_one == PruneStage(1, 1, 1, NOW, NOW)
    assert not _review(path).stage_one.runs


def test_a_reader_elsewhere_delays_only_the_return_of_space(tmp_path):
    path = tmp_path / "history.db"
    _record(path, [replace(NOOP, item_id=f"{i:032x}", path="x" * 4000) for i in range(100)])
    size = path.stat().st_size
    with closing(connect_history_reader(path)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM history_events").fetchone()
        result = _commit(path, _review(path))
        assert result.compacted and result.error is None
        assert path.stat().st_size >= size
    _record(path, [COPY], number=2)
    assert path.stat().st_size < size / 2


def test_only_compaction_uses_the_temporary_folder(tmp_path, monkeypatch):
    # A run too large for SQLite's page cache spilled to the folder mid-prune.
    path = tmp_path / "history.db"
    _record(path, [NOOP])
    seen = []
    for name in ("_remove_run", "_compact"):
        def spy(connection, *args, name=name, original=getattr(prune, name)):
            seen.append((name, connection.execute("PRAGMA temp_store").fetchone()[0]))
            return original(connection, *args)
        monkeypatch.setattr(prune, name, spy)
    assert _commit(path, _review(path)).compacted
    assert seen == [("_remove_run", 2), ("_compact", 0)]


def test_empty_prune_retries_compaction_only_while_free_pages_remain(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    _record(path, [replace(NOOP, path="x" * 16000)])

    def disk_full(connection):
        raise sqlite3.OperationalError("disk full")

    with monkeypatch.context() as change:
        change.setattr(prune, "_compact", disk_full)
        assert _commit(path, _review(path)).stage_one.runs == 1
        empty = _review(path)
        assert empty.stage_one == empty.stage_two == PruneStage()
        with closing(connect_history_reader(path)) as connection:
            pages = connection.execute("PRAGMA freelist_count").fetchone()[0]
            size = connection.execute("PRAGMA page_size").fetchone()[0]
        assert empty.reclaimable_bytes == pages * size > 0
        failed = _commit(path, empty)
        assert failed.check == PruneCheck.PRUNED and not failed.compacted and failed.error == "disk full"
    done = _commit(path, empty)
    assert done.check == PruneCheck.PRUNED and done.compacted and done.error is None
    assert _review(path) == replace(empty, reclaimable_bytes=0)
    idle = _commit(path, empty)
    assert idle.check == PruneCheck.PRUNED and not idle.compacted and idle.error is None


def test_batches_bound_receipts_and_isolate_oversized_runs(tmp_path, monkeypatch):
    path = tmp_path / "history.db"
    for number, count in enumerate((2, 2, 1, 1, 4, 1), 1):
        _record(path, [NOOP] * count, number=number)
    review = _review(path)
    monkeypatch.setattr(prune, "_BATCH_RECEIPTS", 3)
    with closing(connect_history_reader(path)) as connection:
        batches = [[run["id"] for run in batch] for batch in prune._batches(connection, LATER, NOW)]
    assert batches == [[1], [2, 3], [4], [5], [6]]
    assert _commit(path, review).stage_one == review.stage_one


def test_automatic_cursor_passes_unmarked_runs_once(tmp_path, monkeypatch):
    monkeypatch.setattr(prune, "_BATCH_RECEIPTS", 9)
    path = tmp_path / "history.db"
    for number in range(1, 70):
        _record(path, [COPY], number=number)
    _record(path, [NOOP], number=70)
    seen = []
    remove = prune._remove_run

    def visit(connection, run):
        seen.append(run["id"])
        return remove(connection, run)

    monkeypatch.setattr(prune, "_remove_run", visit)
    with closing(DatabaseConnectionOwner(path, history=True)) as database:
        after = 0
        while after is not None:
            before = len(seen)
            with acquire_database_claim(path, exclusive=True) as claim:
                after = prune.auto_prune_batch(
                    path, database=database, claim=claim, cutoff_a=LATER, cutoff_b=NOW, after=after,
                )
            assert len(seen) - before <= min(prune._BATCH_RUNS, 9)
    assert seen == list(range(1, 71))
    with closing(connect_history_reader(path)) as connection:
        assert connection.execute("SELECT count(*) FROM history_prune_marks").fetchone()[0] == 1
        assert prune.last_pruned(connection)[1] == 1


def test_last_pruned_groups_marks_across_utc_midnight(monkeypatch):
    class LocalClock(datetime):
        def astimezone(self, tz=None):
            return super().astimezone(tz or timezone(timedelta(hours=8)))

    monkeypatch.setattr(prune, "decode_utc", LocalClock.fromisoformat)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE history_prune_marks(pruned_at, items)")
        db.executemany("INSERT INTO history_prune_marks VALUES (?, ?)", [
            ("2026-12-21T15:59:00Z", 100), ("2026-12-21T16:00:00Z", 2), ("2026-12-22T01:00:00Z", 3),
        ])
        assert prune.last_pruned(db) == (date(2026, 12, 22), 5)


_KILL = """
import sys, time
from pathlib import Path
from datetime import datetime
from namisync.db import prune
from namisync.db.claims import acquire_database_claim
from namisync.db.contracts import DatabaseConnectionOwner

path, ready = map(Path, sys.argv[1:3])
a, b = map(datetime.fromisoformat, sys.argv[3:5])
original = prune._remove_run
def pause(connection, run):
    result = original(connection, run)
    if run["id"] == prune._BATCH_RUNS + 1:
        ready.touch()
        time.sleep(60)
    return result
prune._remove_run = pause
with acquire_database_claim(path, exclusive=True) as claim:
    prune.commit_history_prune(path, database=DatabaseConnectionOwner(path, history=True),
                               claim=claim, cutoff_a=a, cutoff_b=b, token=sys.argv[5])
"""


@pytest.mark.parametrize("stage", (1, 2))
def test_kill_mid_second_batch_then_finish(tmp_path: Path, stage):
    path, ready = tmp_path / "history.db", tmp_path / "ready"
    b = NOW if stage == 1 else LATER
    for number in range(1, prune._BATCH_RUNS + 3):
        _record(path, [NOOP, COPY, NOOP], number=number)
    review = _review(path, b)
    child = subprocess.Popen([
        sys.executable, "-c", _KILL, str(path), str(ready), LATER.isoformat(), b.isoformat(),
        review.token,
    ])
    try:
        deadline = time.monotonic() + 30
        while not ready.exists():
            assert child.poll() is None and time.monotonic() < deadline
            time.sleep(0.01)
    finally:
        child.kill()
        child.wait(timeout=10)
    with HistoryRepository(path) as repo:
        runs = repo.list_summaries(256)
        assert len(runs) == prune._BATCH_RUNS + 2
        for run in runs:
            done = int(run.run_token) <= prune._BATCH_RUNS
            assert run.prune_stage == (stage if done else None)
            assert run.held_item_count == (2 - stage if done else 2)
            assert len(repo.get_item_page(run.run_token).items) == run.held_item_count
            assert len(repo.get_event_page(run.run_token).events) == (2 - stage if done else 3)
    assert _commit(path, _review(path, b), b).check == PruneCheck.PRUNED
    with HistoryRepository(path) as repo:
        assert all(run.prune_stage == stage for run in repo.list_summaries(256))
    with closing(connect_history_reader(path)) as connection:
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_a_restore_mid_traversal_refuses_a_watermark_that_still_fits(tmp_path):
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    copies = [replace(COPY, item_id=f"{i:032x}", path=str(i)) for i in range(1, 65)]
    _record(history, [NOOP, *copies])
    with hold_maintenance_claims(ledger, history) as claims:
        backup = backup_database(history, history=True, claim=claims.history, now=NOW)
    _commit(history, _review(history))
    with HistoryRepository(history) as repo:
        first = repo.get_item_page("1", limit=32)
        held = dict(
            after_order=32, through_order=first.through_order,
            removed_item_count=first.removed_item_count, limit=32,
        )
        assert (first.through_order, first.removed_item_count) == (64, 1)
        assert [row.item for row in repo.get_item_page("1", **held).items] == copies[32:]
        with hold_maintenance_claims(ledger, history) as claims:
            restore_database(
                history, backup, history=True, claim=claims.history, now=LATER, other=ledger,
            )
        # 64 still fits the restored 65 items, but numbers other items.
        with pytest.raises(ValueError, match="pruned or restored"):
            repo.get_item_page("1", **held)
        whole = [row.item for after in (0, 32, 64) for row in repo.get_item_page(
            "1", after_order=after, through_order=65, removed_item_count=0, limit=32,
        ).items]
    assert whole == [NOOP, *copies]
