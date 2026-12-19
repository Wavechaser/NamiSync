"""M2-B3a O3: forget a location through the runtime, and how History shows it."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from namisync.db.claims import acquire_database_claim
from namisync.db.connections import connect_ledger_reader
from namisync.db.history import HistoryObserver
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.workflows import ForgetRefusal, ForgetRefused, HistoryLocationView, LocalWorkflowRuntime

from _child_process import Child
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.history import HistoryContext, HistoryStore

from _db_fixtures import NOW, FakeClock, stored_ledger_instance
from _maintenance_children import HOLD


def _databases(tmp_path: Path) -> tuple[Path, Path]:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    return ledger, history


def _token(index: int) -> str:
    return f"{index:032x}"


def _location(ledger: Path, relative: str) -> int:
    """One ledger location on its own volume, last mounted at E:\\."""

    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as connection, connection:
        volume = connection.execute(
            "INSERT INTO volumes (serial, fs_type, device_id, first_seen_at, last_seen_at) "
            "VALUES (lower(hex(randomblob(4))), 'NTFS', 'E:\\', ?, ?)", (at, at),
        ).lastrowid
        return int(connection.execute(
            "INSERT INTO locations (volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            (volume, relative, relative.casefold(), at, at),
        ).lastrowid)


def _record(history: Path, token: str, subject: str, *, instance: str) -> None:
    """A finished inventory run of a location subject."""

    record = SessionRecord(
        SessionId(token[::-1]), "inventory", SessionState.PENDING, (), b"payload", True, 1, NOW,
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        store.observer(record, HistoryContext(
            token, "host", activity_kind="inventory", subject_kind="location",
            subject_id=subject, ledger_instance_id=instance,
        )).finalize(OperationResult(SessionState.COMPLETED))


def _rows(ledger: Path, location_id: int, count: int = 3, prefix: str = "f") -> None:
    with closing(sqlite3.connect(ledger)) as connection, connection:
        connection.executemany(
            "INSERT INTO inventory (location_id, rel_path, rel_path_key, entry_kind, presence, "
            "last_observed_at, scope_token) VALUES (?, ?, ?, 'file', 'present', ?, 's')",
            ((location_id, f"{prefix}{i}", f"{prefix.upper()}{i}", NOW.isoformat()) for i in range(count)),
        )


def _ledger_state(ledger: Path) -> dict[str, list[tuple]]:
    with closing(connect_ledger_reader(ledger)) as connection:
        return {table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in ("locations", "mappings", "inventory", "runs")}


def _runs(ledger: Path, history: Path):
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        return {run.run_token: run for run in runtime.list_history_page(256).runs}


def _forget_runs(runs) -> list:
    return [run for run in runs.values() if run.activity_kind == "forget"]


def test_forget_records_itself_and_history_shows_the_location_forgotten(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    kept = _location(ledger, "Kept")
    _rows(ledger, photos, 7)
    instance = stored_ledger_instance(ledger)
    _record(history, _token(1), str(photos), instance=instance)
    _record(history, _token(2), str(kept), instance=instance)
    _record(history, _token(3), "999", instance=instance)

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_forget(photos)
        assert (review.inventory_rows, review.location_text, review.history_problem) == (
            7, "E:\\Photos", None)
        result = runtime.commit_forget(photos, review.token)
    assert (result.history, result.history_problem, result.inventory_rows) == ("recorded", None, 7)

    runs = _runs(ledger, history)
    forgotten = HistoryLocationView("forgotten", str(photos), "E:\\Photos", None)
    assert runs[_token(1)].subject_location == forgotten
    assert runs[_token(2)].subject_location.state == "resolved"
    assert runs[_token(3)].subject_location == HistoryLocationView(
        "unavailable", "999", None, "not-in-ledger")
    run = runs[result.history_run]
    assert (run.activity_kind, run.subject_kind, run.subject_id, run.source_context) == (
        "forget", "location", str(photos), "E:\\Photos")
    assert (run.completion_status, run.headline, run.subject_location) == (
        "finalized", "success", forgotten)
    assert [(p.phase, p.status, p.items_done) for p in run.phases] == [("forget", "completed", 7)]


def test_a_refused_forget_is_recorded_and_forgets_nothing(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos)
    _record(history, _token(1), str(photos), instance=stored_ledger_instance(ledger))
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_forget(photos)
        _rows(ledger, photos, 1, "new")  # a rescan added a row since review
        before = _ledger_state(ledger)
        with pytest.raises(ForgetRefused) as refused:
            runtime.commit_forget(photos, review.token)
        assert refused.value.refusal is ForgetRefusal.CHANGED
        assert _ledger_state(ledger) == before
        with pytest.raises(ForgetRefused) as unknown:
            runtime.commit_forget(999, review.token)
        assert unknown.value.refusal is ForgetRefusal.UNKNOWN_LOCATION
        assert runtime.review_forget(999) is None

    runs = _runs(ledger, history)
    [attempt] = _forget_runs(runs)  # the unknown location opened no run
    assert (attempt.headline, attempt.completion_status) == ("refused", "finalized")
    # A refused forget deleted nothing: the location is still shown where it is.
    assert runs[_token(1)].subject_location.state == "resolved"


def test_forget_refuses_while_another_process_holds_the_ledger(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos)
    before = _ledger_state(ledger)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_forget(photos)
        # A recorder holds the ledger's shared claim, as an admitted session does.
        child = Child(HOLD, "recorder", str(ledger), str(history))
        try:
            assert child.read() == "held"
            with pytest.raises(ForgetRefused) as refused:
                runtime.commit_forget(photos, review.token)
        finally:
            child.kill()
        assert refused.value.refusal is ForgetRefusal.LEDGER_IN_USE
        assert str(refused.value).startswith("Other NamiSync work is using the ledger")
        assert _ledger_state(ledger) == before
        assert _forget_runs(_runs(ledger, history)) == []
        # Once the other process lets go, the same review commits.
        assert runtime.commit_forget(photos, review.token).history == "recorded"


def test_forget_proceeds_when_history_cannot_record_it(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        held = acquire_database_claim(history, exclusive=True)
        try:
            review = runtime.review_forget(photos)
            assert review.history_problem == "database maintenance holds History"
            result = runtime.commit_forget(photos, review.token)
        finally:
            held.release()
        assert (result.history, result.history_run) == ("not-recorded", None)
        assert result.history_problem == "database maintenance holds History"
        assert runtime.review_forget(photos) is None
    assert _forget_runs(_runs(ledger, history)) == []


def test_history_breaking_after_the_run_started_leaves_a_partial_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _rows(ledger, photos)
    _record(history, _token(1), str(photos), instance=stored_ledger_instance(ledger))

    def broken(self, result):
        raise sqlite3.OperationalError("disk I/O error")

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        review = runtime.review_forget(photos)
        monkeypatch.setattr(HistoryObserver, "finalize", broken)
        result = runtime.commit_forget(photos, review.token)
        monkeypatch.undo()
        assert result.history == "partial" and result.history_run is not None
        assert result.history_problem == "History could not record (OperationalError)"
        assert runtime.review_forget(photos) is None, "the delete stands"

    runs = _runs(ledger, history)
    run = runs[result.history_run]
    assert (run.completion_status, run.history_holds) == ("incomplete", "unfinished")
    # An unfinished forget whose location is gone: it is shown forgotten.
    forgotten = HistoryLocationView("forgotten", str(photos), "E:\\Photos", None)
    assert run.subject_location == forgotten
    assert runs[_token(1)].subject_location == forgotten


def test_a_forget_of_another_ledger_does_not_mark_a_current_id(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        runtime.commit_forget(photos, runtime.review_forget(photos).token)
    # Another ledger (not this one's ancestor) whose run names the same id.
    path = tmp_path / "other"
    path.mkdir()
    other, _ = _databases(path)
    instance = stored_ledger_instance(other)
    _record(history, _token(5), str(photos), instance=instance)
    runs = _runs(other, history)
    assert runs[_token(5)].subject_location == HistoryLocationView(
        "unavailable", str(photos), None, "not-in-ledger")
