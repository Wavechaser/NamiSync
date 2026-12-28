"""M2-B23 instance 3: a SQLite lock another program holds on History means wait.

The lock is a real one, taken by another connection, on a History NamiSync has
not opened yet and on one it has open.
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

import namisync.workflows.runtime as runtime_module
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.interfaces.cli import EXIT_DEGRADED, EXIT_FAILED, EXIT_REFUSED, EXIT_SUCCESS
from namisync.interfaces.database_guidance import desktop_history
from namisync.interfaces.service import NamiSyncService

from _db_fixtures import NOW, seed_history_run, stored_ledger_instance
from tests.interfaces._location_cli import _databases, _json, _real, _texts, seed_acknowledged_location


BUSY = "other work is changing History"
WAIT = "Nothing needs repair: History can record again once that work ends."
# What another program's connection holds, and whether History can still be read.
LOCKS = {
    "writing": ("BEGIN IMMEDIATE",),
    "exclusive": ("PRAGMA locking_mode = EXCLUSIVE", "BEGIN IMMEDIATE",
                  "CREATE TABLE other (x)"),
}


@pytest.fixture(autouse=True)
def _no_default_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


def _pair(tmp_path: Path) -> tuple[Path, Path]:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    initialize_ledger(ledger)
    initialize_history(history)
    seed_acknowledged_location(ledger)
    return ledger, history


def _held(history: Path, lock: str) -> closing:
    holder = sqlite3.connect(history, isolation_level=None)
    for statement in LOCKS[lock]:
        holder.execute(statement).fetchall()
    return closing(holder)


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_cold_readers_and_backup_see_only_committed_data_during_a_write(
    tmp_path: Path, role: str,
) -> None:
    ledger, history = _pair(tmp_path)
    seed_history_run(history, "seed", ledger_instance_id=stored_ledger_instance(ledger),
                     created_at=NOW, started_at=NOW)
    args = _databases(tmp_path)
    with _held(ledger if role == "ledger" else history, "writing") as writer:
        writer.execute("CREATE TABLE uncommitted (x)")
        code, listed = _real(tmp_path, "missing", "list", "--location-id", "1", "--acknowledged", *args)
        assert code == EXIT_SUCCESS and [row["path"] for row in listed["rows"]] == ["a"], listed
        code, runs = _real(tmp_path, "history", *args)
        assert code == EXIT_SUCCESS and runs["runs"][0]["ledger_membership"] == "current", runs
        code, result = _real(tmp_path, "backup", *args)
        assert code == EXIT_SUCCESS and len(result["backups"]) == 2, result
        for backup in result["backups"]:
            with closing(sqlite3.connect(backup["path"])) as db:
                assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='uncommitted'").fetchall()


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_cold_ready_cannot_hide_a_lock_during_desktop_adoption(tmp_path: Path, role: str) -> None:
    ledger, history = _pair(tmp_path)
    locked = ledger if role == "ledger" else history
    with NamiSyncService(ledger, history) as service:
        with _held(locked, "exclusive"):
            assert service.validate_database_contracts().state == "ready"
            result = service.adopt_database_contracts()
            assert service._runtime._ledger_database is None
            assert service._runtime._history_database is None
            assert (result.state, result.reason) == ("refused", "database-busy")
            assert str(locked) in result.guidance and "retry" in result.guidance
            assert not service._recovery_ready
        assert service.adopt_database_contracts().state == "ready"
        assert service._runtime._ledger_database is not None
        assert service._runtime._history_database is not None


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_an_exclusive_lock_refuses_reads_and_backup_with_wait_guidance(
    tmp_path: Path, role: str,
) -> None:
    ledger, history = _pair(tmp_path)
    seed_history_run(history, "seed", ledger_instance_id=stored_ledger_instance(ledger),
                     created_at=NOW, started_at=NOW)
    args = _databases(tmp_path)
    with _held(ledger if role == "ledger" else history, "exclusive"):
        command = ("missing", "list", "--location-id", "1") if role == "ledger" else ("history",)
        code, read = _json(*command, *args)
        assert code == EXIT_REFUSED and read["reason_detail"] == "DatabaseBusyError", read
        assert "retry" in _texts(read) and "permissions" not in _texts(read)
        if role == "ledger":
            code, runs = _json("history", *args)
            assert code == EXIT_SUCCESS and runs["runs"][0]["ledger_membership"] == "unknown"
            assert "retry" in _texts(runs) and "no usable ledger" not in _texts(runs)
        code, result = _real(tmp_path, "backup", *args)
        assert code == EXIT_FAILED and result["reason_detail"] == "backup-failed", result
        text = _texts(result)
        assert "retry" in text and "free space" not in text and "access" not in text
        assert [b["role"] for b in result["backups"]] == (["ledger"] if role == "history" else [])
        if role == "history":
            assert "were kept" in text and Path(result["backups"][0]["path"]).exists()
            assert "Nothing was changed" not in text and "no backup was written" not in text


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_a_journal_is_named_before_backup(tmp_path: Path, role: str) -> None:
    _pair(tmp_path)
    journal = tmp_path / f"{role}.db-journal"
    journal.touch()
    code, result = _json("backup", *_databases(tmp_path))
    assert code == EXIT_REFUSED and result["reason_detail"] == "inconsistent-pair"
    text = _texts(result)
    assert journal.name in text and "namisync check" in text and "permissions" not in text
    assert result["backups"] == [] and journal.read_bytes() == b""


@pytest.mark.parametrize("lock", LOCKS)
@pytest.mark.parametrize("kind", ("forget", "purge"))
def test_a_lock_met_at_a_cold_open_means_wait(
    tmp_path: Path, kind: str, lock: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime_module, "HISTORY_WRITER_RETRY_TIMEOUT_SECONDS", 0.1)
    _, history = _pair(tmp_path)
    with _held(history, lock):
        args = (kind, "--location-id", "1", *_databases(tmp_path))
        _, reviewed = _json(*args, "--review-only")
        _, done = _json(*args, "--commit", reviewed["review"]["token"])
    assert reviewed["review"]["history_problem"] == (BUSY if lock == "exclusive" else None)
    assert done["exit_code"] == EXIT_DEGRADED
    result = done[kind]
    assert (result["history"], result["history_problem"], result["history_direction"]) == (
        "not-recorded", BUSY, WAIT)


@pytest.mark.parametrize("lock", LOCKS)
def test_a_restore_that_met_the_lock_says_the_same(
    tmp_path: Path, lock: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runtime_module, "HISTORY_WRITER_RETRY_TIMEOUT_SECONDS", 0.1)
    _, history = _pair(tmp_path)
    _, backed_up = _json("backup", *_databases(tmp_path))
    (backup,) = [item["path"] for item in backed_up["backups"] if item["role"] == "ledger"]
    with _held(history, lock):
        _, done = _json("restore", "ledger", backup, *_databases(tmp_path))
    assert done["exit_code"] == EXIT_SUCCESS
    assert done["history"] == {
        "state": "not-recorded", "run": None, "problem": BUSY, "direction": WAIT}


@pytest.mark.parametrize("operation", ("forget", "purge", "restore"))
def test_a_lock_that_leaves_an_open_history_readable_is_met_by_recording(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str,
) -> None:
    ledger, history = _pair(tmp_path)
    monkeypatch.setattr(runtime_module, "HISTORY_WRITER_RETRY_TIMEOUT_SECONDS", 0.1)
    with NamiSyncService(ledger, history) as service:
        assert service.adopt_database_contracts().state == "ready"
        assert service.list_history() == ()
        backup = next(
            item.path for item in service.backup_databases().backups if item.role == "ledger"
        )
        service.list_history()
        with _held(history, "writing"):
            if operation == "restore":
                record = service.restore_database("ledger", backup).history
            else:
                review = getattr(service, f"review_{operation}")(1)
                assert review.history_problem is None
                record = getattr(service, f"commit_{operation}")(1, review.token).history
    assert (record.state, record.problem, desktop_history(record.remedy)) == ("not-recorded", BUSY, WAIT)


def test_another_failure_to_record_is_not_called_a_lock(tmp_path: Path) -> None:
    for error in (
        sqlite3.OperationalError("disk I/O error"), OSError("disk gone"),
        PermissionError(13, "Permission denied", "history.db"), PermissionError(13, "denied"),
        RuntimeError("other"),
    ):
        assert not runtime_module._holds_sqlite_lock(error)
