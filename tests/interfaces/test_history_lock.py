"""M2-B23 instance 3: a SQLite lock another program holds on History means wait.

The lock is a real one, taken by another connection, on a History NamiSync has
not opened yet and on one it has open.
"""

from __future__ import annotations

from contextlib import closing
import io
import json
from pathlib import Path
import sqlite3

import pytest

import namisync.workflows.runtime as runtime_module
from namisync.db.schema import initialize_history, initialize_ledger
from namisync.interfaces.cli import EXIT_DEGRADED, EXIT_SUCCESS, main
from namisync.interfaces.database_guidance import desktop_history
from namisync.interfaces.service import NamiSyncService

from _db_fixtures import NOW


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
    at = NOW.isoformat()
    with closing(sqlite3.connect(ledger)) as c, c:
        c.execute("INSERT INTO volumes (serial, fs_type, device_id, first_seen_at, last_seen_at) "
                  "VALUES ('AB12', 'NTFS', 'E:\\', ?, ?)", (at, at))
        c.execute("INSERT INTO locations (volume_id, volume_relative_path, volume_relative_path_key, "
                  "created_at, last_seen_at) VALUES (1, 'Photos', 'photos', ?, ?)", (at, at))
        c.execute("INSERT INTO inventory (location_id, rel_path, rel_path_key, entry_kind, presence, "
                  "last_observed_at, scope_token, missing_since, acknowledged_at) "
                  "VALUES (1, 'a', 'A', 'file', 'missing', ?, 's', ?, ?)", (at, at, at))
    return ledger, history


def _held(history: Path, lock: str) -> closing:
    holder = sqlite3.connect(history, isolation_level=None)
    for statement in LOCKS[lock]:
        holder.execute(statement).fetchall()
    return closing(holder)


def _json(ledger: Path, history: Path, *arguments: str) -> dict:
    output = io.StringIO()
    code = main([*arguments, "--database", str(ledger), "--history-database", str(history),
                 "--json"], stdout=output, stderr=io.StringIO())
    result = json.loads(output.getvalue())
    assert result["exit_code"] == code
    return result


@pytest.mark.parametrize("lock", LOCKS)
@pytest.mark.parametrize("kind", ("forget", "purge"))
def test_a_lock_met_at_a_cold_open_means_wait(tmp_path: Path, kind: str, lock: str) -> None:
    ledger, history = _pair(tmp_path)
    with _held(history, lock):
        reviewed = _json(ledger, history, kind, "--location-id", "1", "--review-only")["review"]
        done = _json(ledger, history, kind, "--location-id", "1", "--commit", reviewed["token"])
    assert reviewed["history_problem"] == BUSY
    assert done["exit_code"] == EXIT_DEGRADED
    result = done[kind]
    assert (result["history"], result["history_problem"], result["history_direction"]) == (
        "not-recorded", BUSY, WAIT)


@pytest.mark.parametrize("lock", LOCKS)
def test_a_restore_that_met_the_lock_says_the_same(tmp_path: Path, lock: str) -> None:
    ledger, history = _pair(tmp_path)
    (backup,) = [
        item["path"] for item in _json(ledger, history, "backup")["backups"]
        if item["role"] == "ledger"
    ]
    with _held(history, lock):
        done = _json(ledger, history, "restore", "ledger", backup)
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
                said = (record.state, record.problem, desktop_history(record.remedy))
            else:
                review = getattr(service, f"review_{operation}")(1)
                assert review.history_problem is None
                result = getattr(service, f"commit_{operation}")(1, review.token)
                said = (result.history.state, result.history.problem, desktop_history(result.history.remedy))
    assert said == ("not-recorded", BUSY, WAIT)


def test_another_failure_to_record_is_not_called_a_lock(tmp_path: Path) -> None:
    for error in (
        sqlite3.OperationalError("disk I/O error"), OSError("disk gone"),
        PermissionError(13, "Permission denied", "history.db"), RuntimeError("other"),
    ):
        assert not runtime_module._holds_sqlite_lock(error)
