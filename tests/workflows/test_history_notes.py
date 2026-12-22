"""Saving a run's note beside live sessions and maintenance, and what a note survives.

Real databases, sessions and maintenance through one open service or runtime.
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
from threading import Event, Thread
from time import monotonic, sleep

import pytest

import namisync.workflows.runtime as runtime_module
from namisync.core.evidence import RecordingStatus
from namisync.core.session import SessionState
from namisync.db.claims import DatabaseInUse, acquire_database_claim, hold_maintenance_claims
from namisync.db.history import HistoryStore
from namisync.dispatcher import Dispatcher, InProcessResourceLockProvider
from namisync.interfaces.service import NamiSyncService, _workflow_registry
from namisync.workflows import HistoryNoteSaveView
from namisync.workflows.inventory import InventoryRequest
from namisync.workflows.models import HistoryRemedy, HistoryRemedyKind
from namisync.workflows.runtime import INVENTORY_KIND

from _db_fixtures import FakeClock, snapshot_query
from _history_v10_fixture import HISTORY_V10_BACKUPS, copy_history_v10
from _inventory_fixtures import _file, _Resolver, _runtime, _Scanner, _wait_for
from _v5_fixture import V5_BACKUPS, copy_v5_pair


NOTES = "SELECT run_token, note FROM history_notes ORDER BY run_token"
WAIT = HistoryRemedy(HistoryRemedyKind.WAIT)


def _saved(note: str | None) -> HistoryNoteSaveView:
    return HistoryNoteSaveView("saved", note)


class _Pair:
    """An open service over a pair in a folder of its own."""

    def __init__(self, root: Path) -> None:
        (root / "data").mkdir()
        self.folder = root / "photos"
        self.folder.mkdir()
        (self.folder / "a.txt").write_text("alpha", encoding="utf-8")
        self.ledger, self.history = root / "data" / "ledger.db", root / "data" / "history.db"
        self.service = NamiSyncService(self.ledger, self.history)

    def record(self) -> str:
        """One recorded inventory; its run token."""

        session = self.service.start_inventory(root_path=str(self.folder))
        self.service.observe(session.session_id, lambda _update: None)
        assert self.service.wait(session.session_id).state == "completed"
        self.service.close_session(session.session_id)
        return self.service.list_history()[0].run_token

    def backup(self, role: str) -> Path:
        return next(
            item.path for item in self.service.backup_databases().backups if item.role == role
        )

    def reset(self, role: str) -> Path:
        """Reset with the database closed, as only the CLI does; the kept archive."""

        self.service.close()
        self.service = NamiSyncService(self.ledger, self.history)
        done = self.service.reset_database(role, lambda review: review.token)
        assert done.reset is not None, done.contract
        return done.reset.kept

    def note(self, token: str) -> str | None:
        return self.service.get_history_summary(token).note

    def ids(self) -> dict[str, int]:
        return dict(snapshot_query(self.history, "SELECT run_token, id FROM history_runs"))


@pytest.fixture
def pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    value = _Pair(tmp_path)
    try:
        assert value.service.initialize_database_contracts().state == "ready"
        yield value
    finally:
        value.service.close()


def test_every_answer_is_data(pair: _Pair) -> None:
    token = pair.record()
    save = pair.service.save_history_note
    assert save(token, None, "  first ") == _saved("first")
    assert pair.note(token) == "first"
    assert [run.note for run in pair.service.list_history()] == ["first"]
    assert save(token, None, "late") == HistoryNoteSaveView("changed", "first")
    for text in ("x" * 257, "a\0" + "x" * 10_000, "two\nlines", "\ud800", 7):
        refused = save(token, "first", text)
        assert (refused.state, refused.note, refused.reason, refused.remedy) == (
            "refused", None, "note-invalid", None)
        assert refused.problem.startswith("a note ")
    assert save("0" * 32, None, "x") == HistoryNoteSaveView("unknown-run", None)
    assert pair.note(token) == "first"
    assert save(token, "first", " ") == _saved(None)
    assert pair.note(token) is None


def _live_inventory(tmp_path: Path):
    """A running inventory stopped inside its scan, so its observer is open."""

    mount = tmp_path / "mount"
    (mount / "managed").mkdir(parents=True)
    scanner, entered, leave = _Scanner(mount, (_file("a.txt", 1),)), Event(), Event()

    def scan(*args, **kwargs):
        entered.set()
        assert leave.wait(30)
        return scanner(*args, **kwargs)

    scan.mount = mount
    runtime, location_id = _runtime(tmp_path, _Resolver(mount), scan, {})
    dispatcher = Dispatcher(
        _workflow_registry(runtime), lock_provider=InProcessResourceLockProvider(),
        clock=FakeClock(), audit_observer_factory=runtime.audit_observer,
    )
    session = dispatcher.submit(INVENTORY_KIND, InventoryRequest("live", location_id=location_id))
    assert entered.wait(30)
    # A run is in History from its first committed window, up to a second in.
    deadline = monotonic() + 30
    while not runtime.list_history():
        assert monotonic() < deadline, "the live run was not recorded"
        sleep(0.01)
    return runtime, dispatcher, session, leave


def test_a_running_sessions_note_is_saved_beside_its_observer(tmp_path: Path) -> None:
    runtime, dispatcher, session, leave = _live_inventory(tmp_path)
    try:
        with pytest.raises(DatabaseInUse):
            acquire_database_claim(runtime.history_path, exclusive=True)
        note = None
        for number in range(50):
            assert runtime.save_history_note("live", note, str(number)) == _saved(str(number))
            note = str(number)
        leave.set()
        result = _wait_for(dispatcher, session, SessionState.COMPLETED, 30).result
        assert result.audit is RecordingStatus.OK
        assert runtime.save_history_note("live", note, "after it ended") == _saved("after it ended")
        assert runtime.get_history_summary("live").note == "after it ended"
    finally:
        leave.set()
        assert dispatcher.shutdown().complete
        runtime.close()


def test_a_save_waiting_for_another_program_does_not_cost_a_session_its_audit(
    tmp_path: Path,
) -> None:
    runtime, dispatcher, session, leave = _live_inventory(tmp_path)
    saves: list[HistoryNoteSaveView] = []
    try:
        assert runtime.save_history_note("live", None, "before") == _saved("before")
        with closing(sqlite3.connect(runtime.history_path, isolation_level=None)) as other:
            other.execute("BEGIN IMMEDIATE")
            saving = Thread(target=lambda: saves.append(
                runtime.save_history_note("live", "before", "waited")
            ))
            saving.start()
            sleep(0.3)
            # The save holds the store's writer while the run reaches its own writes.
            leave.set()
            sleep(0.7)
            assert not saves
            other.execute("ROLLBACK")
        saving.join(30)
        assert saves == [_saved("waited")]
        result = _wait_for(dispatcher, session, SessionState.COMPLETED, 30).result
        assert result.audit is RecordingStatus.OK
    finally:
        leave.set()
        assert dispatcher.shutdown().complete
        runtime.close()


def test_a_save_is_refused_at_once_while_maintenance_holds_history(pair: _Pair) -> None:
    token = pair.record()
    with hold_maintenance_claims(pair.ledger, pair.history):
        started = monotonic()
        refused = pair.service.save_history_note(token, None, "x")
        assert monotonic() - started < 2
    assert refused == HistoryNoteSaveView(
        "refused", None, "history-in-use", "database maintenance holds History", WAIT)
    assert pair.service.save_history_note(token, None, "x") == _saved("x")


def test_maintenance_taking_history_after_the_first_look_refuses_too(
    pair: _Pair, monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = pair.record()
    runtime = pair.service._runtime
    look = runtime._history_recording_problem
    with monkeypatch.context() as patch:
        held = []

        def look_then_hold():
            problem = look()
            held.append(acquire_database_claim(pair.history, exclusive=True))
            return problem

        patch.setattr(runtime, "_history_recording_problem", look_then_hold)
        try:
            refused = pair.service.save_history_note(token, None, "x")
        finally:
            held.pop().release()
    assert (refused.state, refused.reason, refused.remedy) == ("refused", "history-in-use", WAIT)
    assert pair.note(token) is None


def test_maintenance_is_refused_while_a_note_is_being_saved(
    pair: _Pair, monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = pair.record()
    save, attempts = HistoryStore.save_note, []

    def save_beside_maintenance(self, *arguments):
        with pytest.raises(DatabaseInUse) as refused:
            acquire_database_claim(pair.history, exclusive=True)
        attempts.append(refused.type)
        return save(self, *arguments)

    monkeypatch.setattr(HistoryStore, "save_note", save_beside_maintenance)
    assert pair.service.save_history_note(token, None, "x") == _saved("x")
    assert attempts == [DatabaseInUse]
    # The claim ended with the save.
    acquire_database_claim(pair.history, exclusive=True).release()


def test_a_save_does_not_queue_behind_this_windows_database_work(pair: _Pair) -> None:
    token = pair.record()
    holding, leave = Event(), Event()

    def work() -> None:
        with pair.service._claims("restore"):
            holding.set()
            leave.wait(30)

    worker = Thread(target=work)
    worker.start()
    saves: list[HistoryNoteSaveView] = []
    saving = Thread(target=lambda: saves.append(
        pair.service.save_history_note(token, None, "x")
    ))
    try:
        assert holding.wait(10)
        saving.start()
        saving.join(10)
        assert saves == [_saved("x")]
    finally:
        leave.set()
        worker.join(10)


def test_another_programs_lock_and_an_unusable_history_are_told_apart(
    pair: _Pair, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.setattr(runtime_module, "HISTORY_WRITER_RETRY_TIMEOUT_SECONDS", 0.1)
    token = pair.record()
    with closing(sqlite3.connect(pair.history, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        busy = pair.service.save_history_note(token, None, "x")
    assert busy == HistoryNoteSaveView(
        "refused", None, "history-in-use", "other work is changing History", WAIT)

    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "history.db").write_bytes(b"not a database" * 500)
    with NamiSyncService(broken / "ledger.db", broken / "history.db") as service:
        unusable = service.save_history_note(token, None, "x")
    assert (unusable.state, unusable.reason, unusable.remedy) == (
        "refused", "history-unavailable", HistoryRemedy(HistoryRemedyKind.CHECK))


@pytest.mark.parametrize("folder", (True, False))
def test_a_missing_history_knows_no_run_and_is_not_created(tmp_path: Path, folder: bool) -> None:
    data = tmp_path / "data"
    if folder:
        data.mkdir()
    with NamiSyncService(data / "ledger.db", data / "history.db") as service:
        assert service.save_history_note("a" * 32, None, "x") == (
            HistoryNoteSaveView("unknown-run", None))
    assert data.exists() is folder and not list(tmp_path.rglob("*.*"))


def test_ledger_restore_and_reset_leave_notes(pair: _Pair) -> None:
    token = pair.record()
    backup = pair.backup("ledger")
    assert pair.service.save_history_note(token, None, "kept") == _saved("kept")
    assert pair.service.restore_database("ledger", backup).history.state == "recorded"
    assert pair.note(token) == "kept"
    pair.reset("ledger")
    assert pair.note(token) == "kept"
    assert pair.service.save_history_note(token, "kept", "edited") == _saved("edited")


def test_a_restored_history_has_the_notes_of_its_backup(pair: _Pair) -> None:
    token = pair.record()
    pair.service.save_history_note(token, None, "at the backup")
    backup = pair.backup("history")
    pair.service.save_history_note(token, "at the backup", "edited since")
    pair.service.restore_database("history", backup)
    # The same open store: an editor still showing the newer text is told.
    assert pair.service.save_history_note(token, "edited since", "mine") == (
        HistoryNoteSaveView("changed", "at the backup"))
    assert pair.note(token) == "at the backup"
    assert pair.service.save_history_note(token, "at the backup", "mine") == _saved("mine")


def test_a_reset_history_has_no_notes_and_its_archive_keeps_them(pair: _Pair) -> None:
    token = pair.record()
    pair.service.save_history_note(token, None, "archived")
    archive = pair.reset("history")
    assert pair.service.save_history_note(token, "archived", "x") == (
        HistoryNoteSaveView("unknown-run", None))
    assert snapshot_query(pair.history, NOTES) == []
    assert snapshot_query(archive, NOTES) == [(token, "archived")]


def test_a_note_never_reaches_the_run_that_reuses_its_runs_id(pair: _Pair) -> None:
    pair.record()
    pair.record()
    backup = pair.backup("history")
    third = pair.record()
    assert pair.ids()[third] == 3
    assert pair.service.save_history_note(third, None, "the third run's") == _saved("the third run's")

    restored = pair.service.restore_database("history", backup)

    reused = restored.history.run
    assert pair.ids()[reused] == 3 and third not in pair.ids()
    assert pair.note(reused) is None
    for expected in ("the third run's", None):
        assert pair.service.save_history_note(third, expected, "again") == (
            HistoryNoteSaveView("unknown-run", None))
    assert snapshot_query(pair.history, NOTES) == []


@pytest.mark.parametrize("source", (
    *HISTORY_V10_BACKUPS, *(name for name in V5_BACKUPS if name.startswith("history")),
))
def test_an_older_history_backup_restores_with_no_notes(
    pair: _Pair, tmp_path: Path, source: str,
) -> None:
    pair.service.save_history_note(pair.record(), None, "newer than the backup")
    if source in HISTORY_V10_BACKUPS:
        backup = copy_history_v10(tmp_path / "saved").with_name(source)
    else:
        backup = copy_v5_pair(tmp_path / "saved", backups=True)[1].with_name(source)
    pair.service.restore_database("history", backup)
    assert snapshot_query(pair.history, NOTES) == []
    runs = pair.service.list_history()
    assert len(runs) > 1 and {run.note for run in runs} == {None}
    # A run recorded before notes existed takes one.
    assert pair.service.save_history_note(runs[-1].run_token, None, "added") == _saved("added")
