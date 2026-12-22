"""Every surface beside a database whose restore or reset was interrupted, and its way back."""

from __future__ import annotations

from contextlib import closing
import io
from pathlib import Path
import sqlite3
import subprocess

import pytest

from namisync.db.claims import acquire_database_claim
from namisync.db.contracts import DatabaseMissingError
from namisync.interfaces.cli import main
from namisync.interfaces.service import NamiSyncService
from namisync.workflows.database_pair import initialize_database_pair

from _child_process import Child
from _db_fixtures import NOW, seed_history_run, snapshot_ledger_instance, snapshot_query
from _maintenance_children import RESTORE
from tests.interfaces._location_cli import (
    _cli, _databases, _json, _texts, run_recovery_commands, seed_acknowledged_location,
)


_KEPT = "replaced-20260101T000000000000Z"
_ROWS = {"ledger": "SELECT * FROM locations ORDER BY id",
         "history": "SELECT * FROM history_runs ORDER BY id"}
# Every command that reads the ledger alone.
_LEDGER_READS = (
    ("locations",), ("recent",), ("missing", "list", "--location-id", "1"),
    ("inventory", "--location-id", "1", "--no-refresh"),
    ("missing", "acknowledge", "--location-id", "1", "--all"),
    ("forget", "--location-id", "1", "--review-only"),
    ("purge", "--location-id", "1", "--review-only"),
)
# They scan or read files too, so they admit the whole pair first.
_LOCATION_WORK = (
    ("inventory", "--location-id", "1"), ("baseline", "--location-id", "1"),
    ("verify", "--location-id", "1"), ("rebaseline", "--location-id", "1", "--path", "a", "--accept-current-evidence"),
)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    folder = tmp_path / "Pat's data [1]"
    folder.mkdir()
    ledger, history = folder / "ledger.db", folder / "history.db"
    assert initialize_database_pair(ledger, history).state == "ready"
    seed_acknowledged_location(ledger)
    seed_history_run(
        history, "seed", ledger_instance_id=snapshot_ledger_instance(ledger),
        created_at=NOW, started_at=NOW,
    )
    return folder


def _files(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir()
            if path.is_file() and not path.name.endswith(".claim")}


def _commands(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith(("Copy-Item ", "namisync check "))]


def _contract(folder: Path):
    """The pair as a desktop start classifies it, and what its dialog would say."""
    service = NamiSyncService(folder / "ledger.db", folder / "history.db")
    try:
        contract = service.validate_database_contracts()
        return contract, service.desktop_refusal(contract) if contract.state == "refused" else None
    finally:
        service.close()


@pytest.mark.parametrize("nth", (1, 2, 3))
@pytest.mark.parametrize("operation", ("restore", "reset"))
@pytest.mark.parametrize("role", ("ledger", "history"))
def test_an_interrupted_replacement_is_told_as_it_is_and_copied_back(
    tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch,
    role: str, operation: str, nth: int,
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    main, options = folder / f"{role}.db", _databases(folder)
    backup = next(item["path"] for item in _json("backup", *options)[1]["backups"]
                  if item["role"] == role)
    # Newer rows and the only fault lie in the WAL.
    with closing(sqlite3.connect(main)) as db, db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        if role == "ledger":
            db.execute("UPDATE locations SET volume_id = 99")
        else:
            db.execute("UPDATE history_runs SET created_at = 'later'")
            db.execute("PRAGMA writable_schema=ON")
            db.execute("UPDATE sqlite_schema SET sql=CAST(sql || x'202d2dff' AS TEXT) WHERE type='trigger'")
    rows = snapshot_query(main, _ROWS[role])
    original = {suffix: Path(f"{main}{suffix}").read_bytes() for suffix in ("", "-wal", "-shm")}
    child = Child(RESTORE, str(folder / "ledger.db"), str(folder / "history.db"), role,
                  backup if operation == "restore" else "", "renamed", str(nth))
    try:
        assert (child.read(), child.read()) == ("ready", "stopped")
    finally:
        child.kill()
    interrupted = _files(folder)
    assert main.name not in interrupted
    condition = f"The {role} database is missing at {main}, but files beside it may hold its records."

    contract, dialog = _contract(folder)
    if nth < 3:
        source, target = tmp_path / "source", tmp_path / "target"
        source.mkdir()
        target.mkdir()
        assert contract.reason == "inconsistent-pair" and dialog.startswith(condition + " ")
        for command in (("sync", str(source), str(target), "--plan-only"), ("inventory", str(source))):
            code, refused = _json(*command, *options)
            assert (code, refused["reason_detail"]) == (3, "inconsistent-pair"), refused
            assert f"{condition} Keep every file" in _texts(refused) and "permissions" not in _texts(refused)

    code, checked = _json("check", *options)
    found = next(check for check in checked["checks"] if check["role"] == role)
    assert (code, checked["reason"], found["state"]) == (4, "needs-attention", "missing")
    check = _cli("check", *options)[1]
    commands = _commands(check)
    # The main last: copied first, it could be opened without its WAL (BUG-0443).
    assert [line.rsplit("\\", 1)[1] for line in commands[:-1]] == [
        f"{main.name}{suffix}'" for suffix in (*("-wal", "-shm")[:nth - 1], "")]
    assert f"only while the {role} database is still missing" in check
    # A restore is offered only where it would run.
    restore = f"Or restore a backup instead with namisync restore {role} <backup file>."
    assert (restore in check) == (nth == 3)

    for command in _LEDGER_READS:
        code, read = _json(*command, *options)
        if role == "ledger":
            assert (code, read["reason"]) == (3, "ledger-admission-refused"), (command, read)
            assert condition in _texts(read)
        elif command[0] in ("forget", "purge"):
            assert "files beside it may hold its records" in read["review"]["history_problem"]
        elif command[:2] != ("missing", "acknowledge"):
            assert code == 0, read
    code, read = _json("history", *options)
    if role == "history":
        assert (code, read["reason"]) == (3, "history-admission-refused") and condition in _texts(read)
    else:
        assert code == 0 and len(read["runs"]) == 1

    code, reset = _json("reset", role, "--review-only", *options)
    assert (code, reset["reason_detail"]) == (
        3, "target-inconsistent" if nth < 3 else "target-missing")
    assert _commands(_texts(reset)) == commands
    # Nothing above wrote or created one.
    assert _files(folder) == interrupted

    run_recovery_commands(tmp_path, check)
    copied = _files(folder)
    assert {suffix: copied.pop(f"{main.name}{suffix}") for suffix in original} == original
    # The kept files stay as they were; the commands name nothing else.
    assert copied == {name: data for name, data in interrupted.items()
                      if name not in (f"{main.name}-wal", f"{main.name}-shm")}
    assert snapshot_query(main, _ROWS[role]) == rows
    assert _json("restore", role, backup, *options)[0] == 0


def _keep_aside(main: Path) -> dict[str, bytes]:
    for suffix in ("-wal", "-shm", ""):
        path = Path(f"{main}{suffix}")
        if path.exists():
            path.rename(f"{main}.{_KEPT}{suffix}")
    return {name: data for name, data in _files(main.parent).items() if _KEPT in name}


def test_the_offered_restore_runs_beside_a_kept_original(folder: Path) -> None:
    options = _databases(folder)
    backup = _json("backup", *options)[1]["backups"][0]["path"]
    kept = _keep_aside(folder / "ledger.db")
    assert "namisync restore ledger <backup file>" in _cli("check", *options)[1]
    code, restored = _json("restore", "ledger", backup, *options)
    assert code == 0, restored
    assert {name: (folder / name).read_bytes() for name in kept} == kept


def test_both_databases_gone_beside_a_kept_original_is_not_an_empty_place(folder: Path) -> None:
    kept = _keep_aside(folder / "ledger.db")
    for path in folder.glob("history.db*"):
        path.unlink()
    options = _databases(folder)
    for command in (*_LEDGER_READS, *_LOCATION_WORK):
        code, refused = _json(*command, *options)
        assert (code, refused["reason"]) == (3, "ledger-admission-refused"), (command, refused)
        assert "may hold its records" in _texts(refused)
    code, output, _ = _cli("check", *options)
    assert code == 4 and "ledger: missing\n" in output and "No NamiSync databases" not in output
    run_recovery_commands(folder.parent, output)
    assert snapshot_query(folder / "ledger.db", "SELECT count(*) FROM locations") == [(1,)]
    assert {name: (folder / name).read_bytes() for name in kept} == kept


def test_two_originals_kept_at_one_moment_are_not_chosen_between(folder: Path) -> None:
    ledger, options = folder / "ledger.db", _databases(folder)
    backup = _json("backup", *options)[1]["backups"][0]["path"]
    kept = _keep_aside(ledger)
    other = Path(f"{ledger}.replaced-reset-20260101T000000000000Z")
    other.write_bytes(b"another")
    code, output, _ = _cli("check", *options)
    assert code == 4 and "Files beside it may hold its records. Keep them for inspection." in output
    assert not _commands(output) and other.name in output
    code, _, errors = _cli("reset", "ledger", "--review-only", *options)
    assert code == 3 and "for inspection" in errors and not _commands(errors)
    assert _json("locations", *options)[0] == 3
    # None is chosen, but a backup needs no choice.
    assert "namisync restore ledger <backup file>" in output
    assert _json("restore", "ledger", backup, *options)[0] == 0
    assert {name: (folder / name).read_bytes() for name in kept} == kept
    assert other.read_bytes() == b"another"


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_a_kept_original_alone_does_not_stop_a_start(folder: Path, role: str) -> None:
    # Accepted: refusing would also stop a user who deleted it on purpose (BUG-0456).
    missing = folder / f"{role}.db"
    kept = _keep_aside(missing)
    service = NamiSyncService(folder / "ledger.db", folder / "history.db")
    try:
        assert service.validate_database_contracts().reason == f"{role}-missing"
        contract, _, created = service.upgrade_database_contracts(create=True)
        assert (contract.state, tuple(created)) == ("ready", ((role, str(missing)),))
    finally:
        service.close()
    assert {name: (folder / name).read_bytes() for name in kept} == kept


def test_the_open_desktops_ledger_reads_say_what_is_there(folder: Path) -> None:
    _keep_aside(folder / "ledger.db")
    service = NamiSyncService(folder / "ledger.db", folder / "history.db")
    try:
        with pytest.raises(DatabaseMissingError, match="files beside it may hold its records"):
            service.list_locations()
    finally:
        service.close()


def test_commands_are_not_offered_where_their_paths_cannot_be_shown(
    tmp_path: Path, folder: Path,
) -> None:
    folder = folder.rename(tmp_path / "\u6570\u636e")
    _keep_aside(folder / "ledger.db")
    for command in (("check",), ("reset", "ledger", "--review-only")):
        shown = io.BytesIO()
        with io.TextIOWrapper(shown, encoding="cp1252", write_through=True) as stream:
            main([*command, *_databases(folder)], stdin=io.StringIO(), stdout=stream, stderr=stream)
            output = shown.getvalue().decode("cp1252")
        assert "in a console that can show the full path" in output, output
        assert "Copy-Item" not in output


def test_a_healthy_pair_beside_kept_files_is_ok_and_lists_them(folder: Path) -> None:
    ledger, options = folder / "ledger.db", _databases(folder)
    kept = Path(f"{ledger}.{_KEPT}")
    kept.write_bytes(b"old")
    code, checked = _json("check", *options)
    assert (code, checked["reason"]) == (0, None) and not _commands(_texts(checked))
    assert checked["files"][0]["set_aside"] == [str(kept)]
    assert _contract(folder)[0].state == "ready"
    assert _json("locations", *options)[0] == 0


@pytest.mark.parametrize("beside", ("nothing", "backups"))
def test_databases_deleted_on_purpose_are_a_first_start(folder: Path, beside: str) -> None:
    options = _databases(folder)
    if beside == "backups":
        assert _json("backup", *options)[0] == 0
    for path in folder.iterdir():
        if ".backup-" not in path.name:
            path.unlink()
    assert _contract(folder)[0].state == "fresh"
    assert _json("check", *options)[0] == 0
    # A ledger never made holds no locations, and no location by an id.
    assert [_json(*command, *options)[0] for command in _LEDGER_READS] == [0, 0, 2, 2, 2, 2, 2]
    for command in _LOCATION_WORK:
        code, refused = _json(*command, *options)
        assert (code, refused["reason"]) == (2, "unknown-location"), (command, refused)
    assert not (folder / "ledger.db").exists()


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_a_replacement_still_running_is_in_use_not_missing(folder: Path, role: str) -> None:
    _keep_aside(folder / f"{role}.db")
    command = "locations" if role == "ledger" else "history"
    with acquire_database_claim(folder / f"{role}.db", exclusive=True):
        code, refused = _json(command, *_databases(folder))
    assert code == 3 and "maintenance is in progress" in _texts(refused)
    assert "may hold its records" not in _texts(refused)


def test_a_folder_that_cannot_be_listed_is_never_a_first_start(folder: Path) -> None:
    for path in folder.iterdir():
        path.unlink()
    options = _databases(folder)
    acl = ["icacls", str(folder)]
    subprocess.run([*acl, "/deny", "*S-1-1-0:(RD)"], check=True, capture_output=True, timeout=30)
    try:
        contract, _ = _contract(folder)
        assert (contract.state, contract.reason) == ("refused", "database-unavailable")
        code, refused = _json("inventory", str(folder.parent), *options)
        assert (code, refused["reason_detail"]) == (3, "database-unavailable"), refused
        assert _json("locations", *options)[0] == 3
        assert _json("history", *options)[0] == 3
        code, checked = _json("check", *options)
        assert (code, {check["state"] for check in checked["checks"]}) == (4, {"unavailable"})
    finally:
        subprocess.run([*acl, "/remove:d", "*S-1-1-0"], check=True, capture_output=True, timeout=30)
    assert _files(folder) == {}
