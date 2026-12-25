"""M2-B3a O3: forget a location through the runtime, and how History shows it."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from namisync.db.claims import acquire_database_claim
from namisync.db.connections import connect_ledger_reader
from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, StateChanged
from namisync.db.history import HistoryObserver, HistoryRepository
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.workflows import (
    ForgetRefusal,
    ForgetRefused,
    HistoryLocationView,
    LocalWorkflowRuntime,
    PurgeRefused,
    UnfinishedRunView,
)
from namisync.workflows.models import HistoryRemedy, HistoryRemedyKind
from namisync.workflows.runtime import _MaintenanceRecording

from _child_process import Child
from namisync.core.session import Disposition, OperationResult, SessionId, SessionRecord, SessionState
from namisync.db.history import HistoryContext, HistoryStore

from _db_fixtures import NOW, FakeClock, replace_ledger_instance, stored_ledger_instance
from _maintenance_children import HOLD


FORGET_UNKNOWN = (
    "History has no recorded end for this forget, so whether it removed the location is not known."
)
PURGE_UNKNOWN = (
    "History has no recorded end for this purge, so whether it removed its rows is not known."
)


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


@pytest.mark.parametrize("action", ["forget", "purge"])
def test_location_maintenance_rechecks_saved_work_under_the_claim(tmp_path, action):
    from dataclasses import replace
    from namisync.core.models import VolumeId
    from namisync.core.recovery import RecoveryFolder, RecoveryTask
    from namisync.db.recovery import DesktopRecovery

    ledger, history = _databases(tmp_path)
    location = _location(ledger, "1234")
    _rows(ledger, location)
    with closing(sqlite3.connect(ledger)) as conn:
        volume = VolumeId(*conn.execute("SELECT serial,fs_type FROM volumes").fetchone())
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime, closing(
        DesktopRecovery(tmp_path / "recovery.db")
    ) as owner:
        owner.prepare(lambda task: None, pytest.fail)
        owner.publish()
        review = getattr(runtime, f"review_{action}")(location)
        commit = getattr(runtime, f"commit_{action}")
        task = RecoveryTask("task-" + _token(1), (RecoveryFolder(volume, "1234"),),
                            None, "inventory", _token(2), _token(3), True)
        owner.commit((), (task,))
        with pytest.raises((ForgetRefused, PurgeRefused), match="Saved work"):
            commit(location, review.token)
        owner.commit((task,), (replace(task, unresolved=False),))
        commit(location, review.token)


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
    assert (result.history.state, result.history.problem, result.inventory_rows) == ("recorded", None, 7)

    runs = _runs(ledger, history)
    forgotten = HistoryLocationView("forgotten", str(photos), "E:\\Photos", None)
    assert runs[_token(1)].subject_location == forgotten
    assert runs[_token(2)].subject_location.state == "resolved"
    assert runs[_token(3)].subject_location == HistoryLocationView(
        "unavailable", "999", None, "not-in-ledger")
    run = runs[result.history.run]
    assert (run.activity_kind, run.subject_kind, run.subject_id, run.source_context) == (
        "forget", "location", str(photos), "E:\\Photos")
    # The forget itself shows the path it recorded, not its location's state now.
    assert (run.completion_status, run.headline, run.subject_location, run.unfinished) == (
        "finalized", "success",
        HistoryLocationView("recorded", str(photos), "E:\\Photos", None), None)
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
        assert runtime.commit_forget(photos, review.token).history.state == "recorded"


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
        assert (result.history.state, result.history.run) == ("not-recorded", None)
        assert result.history.problem == "database maintenance holds History"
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
        assert result.history.state == "partial" and result.history.run is not None
        assert result.history.problem == "History could not record (OperationalError)"
        assert runtime.review_forget(photos) is None, "the delete stands"

    runs = _runs(ledger, history)
    run = runs[result.history.run]
    assert (run.completion_status, run.history_holds) == ("incomplete", "unfinished")
    # An unfinished forget whose location is gone, with no other forget to remove it.
    assert run.unfinished == UnfinishedRunView("unknown", FORGET_UNKNOWN)
    assert run.subject_location == HistoryLocationView("recorded", str(photos), "E:\\Photos", None)
    assert runs[_token(1)].subject_location == HistoryLocationView(
        "forgotten", str(photos), "E:\\Photos", None)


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


def _maintenance_run(
    history: Path, token: str, subject: int, *, instance: str, kind: str = "forget",
    end: SessionState | None = None, path: str | None = "E:\\Photos",
) -> None:
    """A purge or forget run as its observer writes it, left unfinished without ``end``."""

    record = SessionRecord(
        SessionId(token[::-1]), kind, SessionState.PENDING, (), b"payload", True, 1, NOW,
    )
    with HistoryStore(history, clock=FakeClock()) as store:
        observer = store.observer(record, HistoryContext(
            token, "host", activity_kind=kind, subject_kind="location", subject_id=str(subject),
            source_context=path, ledger_instance_id=instance,
        ))
        observer.on_event(Envelope(
            record.session_id, 1, NOW, CORE_EVENT_SCHEMA_VERSION, StateChanged(SessionState.RUNNING),
        ))
        observer.flush()
        if end is not None:
            observer.finalize(OperationResult(
                end, disposition=Disposition.UNRUN if end is SessionState.REFUSED else Disposition.RAN))


def _remove_location(ledger: Path, location_id: int) -> None:
    with closing(sqlite3.connect(ledger)) as connection, connection:
        connection.execute("DELETE FROM locations WHERE id = ?", (location_id,))


COMPLETED, REFUSED, OPEN = SessionState.COMPLETED, SessionState.REFUSED, None


@pytest.mark.parametrize(("ends", "gone"), [
    ([OPEN], False), ([OPEN], True), ([OPEN, REFUSED], True),
    ([OPEN, OPEN], True), ([OPEN, COMPLETED], True),
])
def test_an_unfinished_forget_stays_unknown(
    tmp_path: Path, ends: list, gone: bool,
) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    instance = stored_ledger_instance(ledger)
    for index, end in enumerate(ends, 1):
        _maintenance_run(history, _token(index), photos, instance=instance, end=end)
    _record(history, _token(99), str(photos), instance=instance)
    if gone:
        _remove_location(ledger, photos)

    runs = _runs(ledger, history)

    for index, end in enumerate(ends, 1):
        expected = UnfinishedRunView("unknown", FORGET_UNKNOWN) if end is OPEN else None
        assert runs[_token(index)].unfinished == expected
    assert runs[_token(99)].unfinished is None
    if gone:
        assert runs[_token(99)].subject_location.state == "forgotten"
    # Whatever the verdict, each forget shows the path it recorded.
    assert {runs[_token(index)].subject_location for index in range(1, len(ends) + 1)} == {
        HistoryLocationView("recorded", str(photos), "E:\\Photos", None)}


@pytest.mark.parametrize("reason", ["earlier-ledger", "unreadable-ledger", "recorded-paths"])
def test_what_cannot_be_read_leaves_an_unfinished_run_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str,
) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    instance = stored_ledger_instance(ledger)
    _maintenance_run(history, _token(1), photos, instance=instance)
    _maintenance_run(history, _token(2), photos, instance=instance, kind="purge")
    _maintenance_run(history, _token(3), photos, instance=instance, end=COMPLETED)
    if reason == "earlier-ledger":
        replace_ledger_instance(ledger)  # a restore: the id may name another location now
    elif reason == "unreadable-ledger":
        ledger.write_bytes(b"not a database" * 100)
    else:
        _remove_location(ledger, photos)

        def unexpected(self, location_ids):
            pytest.fail("recorded paths need no lookup of other forgets")

        monkeypatch.setattr(HistoryRepository, "location_forget_runs", unexpected)

    runs = _runs(ledger, history)

    assert runs[_token(1)].unfinished == UnfinishedRunView("unknown", FORGET_UNKNOWN)
    assert runs[_token(2)].unfinished == UnfinishedRunView("unknown", PURGE_UNKNOWN)
    assert runs[_token(3)].unfinished is None
    # A restore or an unreadable ledger never hides the path a run recorded.
    assert {run.subject_location for run in runs.values()} == {
        HistoryLocationView("recorded", str(photos), "E:\\Photos", None)}


def test_an_unfinished_purge_is_never_known_even_where_its_location_stands(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _maintenance_run(
        history, _token(1), photos, instance=stored_ledger_instance(ledger), kind="purge")
    [run] = _runs(ledger, history).values()
    assert run.unfinished == UnfinishedRunView("unknown", PURGE_UNKNOWN)


def test_a_run_that_recorded_no_path_falls_back_to_the_ledger(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _maintenance_run(
        history, _token(1), photos, instance=stored_ledger_instance(ledger), end=COMPLETED, path=None)
    [run] = _runs(ledger, history).values()
    assert run.subject_location.state == "resolved"


@pytest.mark.parametrize("kind", ["forget", "purge"])
def test_a_token_of_another_review_is_refused_with_text_that_covers_it(
    tmp_path: Path, kind: str,
) -> None:
    ledger, history = _databases(tmp_path)
    photos, music = _location(ledger, "Photos"), _location(ledger, "Music")
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        other = "purge" if kind == "forget" else "forget"
        tokens = [getattr(runtime, f"review_{kind}")(music).token,
                  getattr(runtime, f"review_{other}")(photos).token]
        for token in tokens:
            with pytest.raises((ForgetRefused, PurgeRefused)) as refused:
                getattr(runtime, f"commit_{kind}")(photos, token)
            assert refused.value.refusal is ForgetRefusal.CHANGED
            assert str(refused.value).endswith(
                f"or the token is from another location's review or a {other} review.")


def test_a_close_that_fails_after_the_end_is_recorded_leaves_nothing_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    close = HistoryObserver.close

    def failing(self):
        close(self)
        raise OSError("close failed")

    monkeypatch.setattr(HistoryObserver, "close", failing)
    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        result = runtime.commit_forget(photos, runtime.review_forget(photos).token)
    assert (result.history.state, result.history.problem, result.history.remedy) == ("recorded", None, None)


def _acknowledged(ledger: Path, location_id: int) -> None:
    with closing(sqlite3.connect(ledger)) as connection, connection:
        connection.execute(
            "INSERT INTO inventory (location_id, rel_path, rel_path_key, entry_kind, presence, "
            "last_observed_at, scope_token, missing_since, acknowledged_at) "
            "VALUES (?2, 'm', 'M', 'file', 'missing', ?1, 's', ?1, ?1)",
            (NOW.isoformat(), location_id))


class _LedgerWriter:
    """A real ledger writer whose transaction stops at ``point``."""

    def __init__(self, connection: sqlite3.Connection, point: str) -> None:
        self._connection, self._point = connection, point

    def __getattr__(self, name: str):
        return getattr(self._connection, name)

    def execute(self, statement: str, *parameters):
        if self._point == "before the commit" and statement.startswith("DELETE"):
            raise KeyboardInterrupt
        return self._connection.execute(statement, *parameters)

    def commit(self) -> None:
        if self._point == "the commit fails":
            raise sqlite3.OperationalError("disk I/O error")
        self._connection.commit()
        if self._point == "during the commit":
            raise KeyboardInterrupt  # Python raises it once SQLite returns

    def close(self) -> None:
        self._connection.close()
        if self._point == "closing after the commit":
            raise KeyboardInterrupt


@pytest.mark.parametrize("kind", ["forget", "purge"])
@pytest.mark.parametrize(("point", "deleted"), [
    ("before the commit", False), ("the commit fails", False), ("during the commit", True),
    ("closing after the commit", True), ("before the end is recorded", True),
])
def test_an_error_once_the_commit_began_leaves_the_run_without_an_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str, point: str, deleted: bool,
) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    _acknowledged(ledger, photos)
    before = _ledger_state(ledger)
    open_writer, end = DatabaseConnectionOwner.open_writer, _MaintenanceRecording.end

    def stopping(self, path, *arguments, **options):
        connection = open_writer(self, path, *arguments, **options)
        return _LedgerWriter(connection, point) if Path(path).name == ledger.name else connection

    def interrupted(self, result):
        if point == "before the end is recorded":
            raise KeyboardInterrupt
        end(self, result)

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        token = getattr(runtime, f"review_{kind}")(photos).token
        with monkeypatch.context() as patched:
            patched.setattr(DatabaseConnectionOwner, "open_writer", stopping)
            patched.setattr(_MaintenanceRecording, "end", interrupted)
            expected = sqlite3.OperationalError if point == "the commit fails" else KeyboardInterrupt
            with pytest.raises(expected) as raised:
                getattr(runtime, f"commit_{kind}")(photos, token)
        # Both claims are released, whatever stopped it, not left to the
        # garbage collector: the error still holds every frame.
        for database in (ledger, history):
            acquire_database_claim(database, exclusive=True).release()
        assert raised.tb is not None

    state = _ledger_state(ledger)
    if deleted:
        assert state["inventory"] == [] and len(state["locations"]) == (kind == "purge")
    else:
        assert state == before
    [run] = _runs(ledger, history).values()
    if point == "before the commit":
        # Nothing was deleted, so the run may say it failed.
        assert (run.completion_status, run.headline, run.unfinished) == ("finalized", "failed", None)
        return
    assert run.completion_status == "incomplete"
    assert run.unfinished == UnfinishedRunView(
        "unknown", PURGE_UNKNOWN if kind == "purge" else FORGET_UNKNOWN)


def test_a_failed_forget_is_never_taken_for_the_one_that_removed_a_location(tmp_path: Path) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")
    instance = stored_ledger_instance(ledger)
    _record(history, _token(1), str(photos), instance=instance)
    _maintenance_run(history, _token(2), photos, instance=instance, end=SessionState.FAILED)
    _remove_location(ledger, photos)
    assert _runs(ledger, history)[_token(1)].subject_location == HistoryLocationView(
        "unavailable", str(photos), None, "not-in-ledger")


def test_a_failed_recording_does_not_probe_history_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _databases(tmp_path)
    photos = _location(ledger, "Photos")

    def broken(self, result):
        history.chmod(0o444)
        monkeypatch.setattr(runtime, "_history_recording_problem",
                            lambda: pytest.fail("failed recording must not probe History again"))
        raise sqlite3.OperationalError("attempt to write a readonly database")

    with closing(LocalWorkflowRuntime(ledger, history)) as runtime:
        token = runtime.review_forget(photos).token
        monkeypatch.setattr(HistoryObserver, "finalize", broken)
        try:
            result = runtime.commit_forget(photos, token)
        finally:
            history.chmod(0o666)
    assert (result.history.state, result.history.problem, result.history.remedy) == (
        "partial", "History could not record (OperationalError)", HistoryRemedy(HistoryRemedyKind.FREE))
