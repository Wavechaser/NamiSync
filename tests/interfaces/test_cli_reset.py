"""Reviewed reset through the CLI and recovery through the ordinary restore."""

from contextlib import closing
import io
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess

import pytest

import namisync.db.maintenance as maintenance
from namisync.workflows.database_pair import initialize_database_pair

from _child_process import Child
from _db_fixtures import NOW, seed_history_run, snapshot_ledger_instance, snapshot_query
from _maintenance_children import DESKTOP, HOLD
from _released_fixture import copy_released_pair
from tests.interfaces._location_cli import (
    _cli, _databases, _dump, _json, _real, _texts, run_recovery_commands, seed_acknowledged_location,
)


@pytest.fixture
def pair(tmp_path):
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    assert initialize_database_pair(ledger, history).state == "ready"
    seed_acknowledged_location(ledger)
    seed_history_run(
        history, "seed", ledger_instance_id=snapshot_ledger_instance(ledger),
        created_at=NOW, started_at=NOW,
    )
    return ledger, history


@pytest.mark.parametrize("command", [("reset", "ledger"), ("forget", "--location-id", "1"),
                                     ("purge", "--location-id", "1")])
@pytest.mark.parametrize("closed", [False, True])
def test_unreadable_confirmation_preserves_ledger(tmp_path, pair, command, closed):
    before = _dump(tmp_path)
    instance = snapshot_ledger_instance(pair[0])
    with io.TextIOWrapper(io.BytesIO(b"\xff\n"), encoding="utf-8") as stream:
        if closed:
            stream.close()
        code, output, errors = _cli(*command, *_databases(tmp_path), stdin=stream)
    assert f"Type '{command[0]}'" in output
    assert code == 2 and "could not read confirmation" in errors
    assert snapshot_ledger_instance(pair[0]) == instance
    assert _dump(tmp_path) == before


@pytest.mark.parametrize("role", ("ledger", "history"))
def test_reset_round_trip(tmp_path, pair, role):
    ledger, history = pair
    options = _databases(tmp_path)
    old_id = snapshot_ledger_instance(ledger)
    old = _dump(tmp_path)
    run = snapshot_query(history, "SELECT * FROM history_runs")
    code, review = _real(tmp_path, "reset", role, "--review-only", *options)
    assert code == 0, review
    assert review["review"]["counts"] == (
        {"runs": 1} if role == "history" else
        {"locations": 1, "inventory_rows": 1, "pairings": 0, "baselines": 0}
    )
    token = review["review"]["token"]
    assert f"namisync reset {role} --database '{ledger}' --history-database '{history}' --commit {token}" in _texts(review)
    code, result = _real(tmp_path, "reset", role, "--commit", token, *options)
    assert code == 0 and result["history"]["state"] == "recorded", result
    archive = Path(result["reset"]["kept"])
    assert archive.name.startswith(f"{role}.db.archive-")
    assert archive.is_file() and not list(tmp_path.glob(archive.name + "-*"))
    code, checked = _json("check", *options)
    assert code == 0 and str(archive) in _texts(checked)
    code, listing = _json("history", *options)
    assert code == 0, listing
    reset, *earlier = listing["runs"]
    assert (reset["activity_kind"], reset["subject_id"], reset["source_context"]) == (
        "reset", role, str(archive),
    )
    assert reset["ledger_membership"] == "current"
    if role == "ledger":
        assert snapshot_ledger_instance(ledger) != old_id
        assert not snapshot_query(ledger, "SELECT * FROM ledger_lineage")
        assert not any(_dump(tmp_path).values())
        assert [r["ledger_membership"] for r in earlier] == ["earlier"]
    else:
        assert not earlier and snapshot_ledger_instance(ledger) == old_id and _dump(tmp_path) == old
    code, backup = _json("backup", *options)
    assert code == 0 and all(".backup-g1-" in item["path"] for item in backup["backups"])
    code, restored = _real(tmp_path, "restore", role, str(archive), *options)
    assert code == 0 and archive.is_file(), restored
    assert _dump(tmp_path) == old
    assert snapshot_query(history, "SELECT * FROM history_runs WHERE run_token = 'seed'") == run


def test_reset_requires_confirmation_of_the_same_content(tmp_path, pair):
    ledger, history = pair
    command = ("reset", "ledger", *_databases(tmp_path))
    assert _json(*command)[0] == 2
    assert _json(*command, "--commit", "bad")[0] == 2
    for reply in ("\n", "yes\n"):
        code, output, errors = _cli(*command, stdin=io.StringIO(reply))
        assert code == 0 and not errors and "Nothing was reset" in output
    assert "Type 'reset'" in output
    assert "move detection" in output and "verification evidence" in output

    class Interrupt:
        def readline(self):
            raise KeyboardInterrupt

    code, _, errors = _cli(*command, stdin=Interrupt())
    assert code == 4 and "Nothing was changed" in errors and "may have changed" not in errors
    token = _json(*command, "--review-only")[1]["review"]["token"]
    with closing(sqlite3.connect(ledger)) as connection, connection:
        connection.execute("UPDATE inventory SET scope_token = 'changed'")
    code, refused = _json(*command, "--commit", token)
    assert code == 3 and refused["reason_detail"] == "changed", refused
    assert snapshot_query(ledger, "SELECT scope_token FROM inventory") == [("changed",)]
    assert not list(tmp_path.glob("*.archive-*"))
    assert snapshot_query(history, "SELECT activity_kind FROM history_runs") == [("inventory",)]


@pytest.mark.parametrize("change", ("-wal", "-journal", "open"))
def test_reset_rechecks_at_the_prompt(tmp_path, pair, change):
    ledger, _ = pair
    if change != "open":
        # Unreadable throughout, so neither state nor counts expose an edit.
        Path(f"{ledger}-journal").write_bytes(b"journal")
        sidecar = Path(f"{ledger}{change}")
        sidecar.write_bytes(b"before")

    class Confirm:
        handle = None

        def readline(self):
            if change == "open":
                self.handle = ledger.open("rb")
            else:
                stamp = sidecar.stat()
                sidecar.write_bytes(b"edited")
                os.utime(sidecar, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            return "reset\n"

    prompt = Confirm()
    try:
        code, _, errors = _cli("reset", "ledger", *_databases(tmp_path), stdin=prompt)
    finally:
        if prompt.handle:
            prompt.handle.close()
    reason = "database-in-use" if change == "open" else "changed"
    assert code == 3 and f"Database pair refused: {reason}." in errors, errors
    assert not list(tmp_path.glob("*.archive-*")) and not list(tmp_path.glob("*.replaced-*"))


def test_reading_history_does_not_invalidate_a_reset_review(tmp_path, pair):
    _, history = pair
    options = _databases(tmp_path)
    with closing(sqlite3.connect(history)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        db.execute("BEGIN IMMEDIATE")
        db.commit()
    token = _json("reset", "history", "--review-only", *options)[1]["review"]["token"]
    shm = Path(f"{history}-shm")
    shm.unlink()
    assert _json("history", *options)[0] == 0
    assert _json("reset", "history", "--commit", token, *options)[0] == 0


@pytest.mark.parametrize("damage", ("foreign-key-violations", "damaged", "non-database", "unrelated"))
def test_reset_sets_aside_the_unusable_database(tmp_path, pair, damage):
    ledger, _ = pair
    if damage == "unrelated":
        ledger.unlink()
        with closing(sqlite3.connect(ledger)) as db:
            db.execute("CREATE TABLE unrelated(value)")
    elif damage != "foreign-key-violations":
        ledger.write_bytes(b"not a database")
        if damage == "damaged":
            Path(f"{ledger}-journal").write_bytes(b"journal")
    else:
        with closing(sqlite3.connect(ledger)) as connection, connection:
            connection.execute("PRAGMA foreign_keys = OFF")
            connection.execute("DELETE FROM locations")
    old = ledger.read_bytes()
    code, output, errors = _cli("reset", "ledger", *_databases(tmp_path), stdin=io.StringIO("reset\n"))
    before = output.split("Type 'reset'")[0]
    assert code == 0 and not errors, (output, errors)
    assert ("may not be a NamiSync database. Check the path" in before) == (damage != "foreign-key-violations")
    if damage == "unrelated":
        assert "unversioned" in before and "not be a NamiSync database" in before
    else:
        assert ("not a database" if damage == "non-database" else damage) in before
    kept, = tmp_path.glob("ledger.db.replaced-*Z")
    assert str(kept) in output and kept.read_bytes() == old
    if damage == "damaged":
        assert "could not be read for counts" in output and Path(f"{kept}-journal").read_bytes() == b"journal"
    elif damage == "foreign-key-violations":
        assert "1 inventory row" in output
    assert _json("check", *_databases(tmp_path))[0] == 0


@pytest.mark.parametrize("holder", ("desktop", "recorder", "observer"))
def test_reset_refuses_an_idle_desktop_or_a_writer_of_either_role(tmp_path, pair, holder):
    paths = tuple(map(str, pair))
    child = Child(DESKTOP, *paths) if holder == "desktop" else Child(HOLD, holder, *paths)
    try:
        assert child.read().startswith("held")
        role = "history" if holder == "recorder" else "ledger"
        code, result = _json("reset", role, "--review-only", *_databases(tmp_path))
        assert code == 3 and result["reason_detail"] == "database-in-use", result
    finally:
        child.kill()


def test_reset_refuses_an_older_or_absent_database(tmp_path):
    command = ("reset", "ledger", "--review-only", *_databases(tmp_path))
    assert _json(*command)[1]["reason_detail"] == "target-missing"
    (tmp_path / "ledger.db-wal").touch()
    assert _json(*command)[1]["reason_detail"] == "target-inconsistent"
    copy_released_pair(tmp_path)
    code, result = _json(*command)
    assert code == 3 and "Update it before resetting" in _texts(result)


def test_reset_refuses_a_misplaced_or_newer_database(tmp_path, pair):
    ledger, history = pair
    command = ("reset", "history", "--review-only")
    swapped = ("--database", str(history), "--history-database", str(ledger))
    assert _json(*command, *swapped)[1]["reason_detail"] == "target-wrong-role"
    reset_ledger = ("reset", "ledger", "--review-only")
    misplaced = tmp_path / "misplaced.db"
    shutil.copyfile(ledger, misplaced)
    options = ("--database", str(ledger), "--history-database", str(misplaced))
    assert _json(*reset_ledger, *options)[1]["reason_detail"] == "history-wrong-role"
    with closing(sqlite3.connect(history)) as connection, connection:
        connection.execute("UPDATE schema_metadata SET value = CAST(value + 1 AS TEXT) WHERE key = 'schema_version'")
    assert _json(*command, *_databases(tmp_path))[1]["reason_detail"] == "target-newer"
    assert _json(*reset_ledger, *_databases(tmp_path))[1]["reason_detail"] == "history-newer"


@pytest.mark.parametrize("fault", ("unreadable", "nonempty", "busy", "image"))
def test_failed_reset_names_the_archive_and_records_no_success(tmp_path, pair, monkeypatch, fault):
    _, history = pair
    command = ("reset", "ledger", *_databases(tmp_path))
    token = _json(*command, "--review-only")[1]["review"]["token"]

    confirm = maintenance._confirm

    def fail(*args, **kwargs):
        if fault == "nonempty":
            instance, counts = confirm(*args, **kwargs)
            return instance, counts | {"locations": 1}
        if fault == "busy":
            raise maintenance._CopyBusy
        raise OSError("cannot confirm")

    operation = {"busy": "_copy_into_place", "image": "_write_new_image"}.get(fault, "_confirm")
    monkeypatch.setattr(maintenance, operation, fail)
    code, result = _json(*command, "--commit", token)
    expected = {"busy": (3, "database-in-use"), "image": (4, "reset-failed")}
    assert (code, result["reason_detail"]) == expected.get(fault, (4, "reset-unconfirmed")), result
    archive, = tmp_path.glob("ledger.db.archive-*")
    assert result["kept"] == str(archive) and str(archive) in _texts(result)
    if fault not in expected:
        assert "namisync check" in _texts(result)
    assert result["history"] is None
    assert snapshot_query(history, "SELECT activity_kind FROM history_runs") == [("inventory",)]


def test_recovery_after_user_deletion_leaves_the_only_kept_file_intact(tmp_path, pair):
    ledger, _ = pair
    options = _databases(tmp_path)
    kept = Path(f"{ledger}.replaced-20200101T000000000000Z")
    assert initialize_database_pair(kept, tmp_path / "old-history.db").state == "ready"
    assert snapshot_ledger_instance(kept) != snapshot_ledger_instance(ledger)
    original = kept.read_bytes()
    with closing(sqlite3.connect(ledger)) as db, db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        db.execute("UPDATE inventory SET scope_token = 'later'")
    ledger.unlink()
    assert Path(f"{ledger}-wal").stat().st_size
    code, output, _ = _cli("check", *options)
    assert code == 4 and "kept file" in output
    assert "ledger:" in run_recovery_commands(tmp_path, output)
    assert ledger.read_bytes() == original
    _cli("locations", *options)
    assert kept.read_bytes() == original


@pytest.mark.parametrize("conflict", ("sidecar", "same-stamp"))
def test_conflicting_newest_recovery_set_never_falls_back_to_an_older_one(tmp_path, pair, conflict):
    ledger, _ = pair
    options = _databases(tmp_path)
    backup = _json("backup", *options)[1]["backups"][0]["path"]
    older = Path(f"{ledger}.replaced-reset-20200101T000000000000Z")
    newer = Path(f"{ledger}.replaced-20210101T000000000000Z")
    older.write_bytes(ledger.read_bytes())
    ledger.rename(newer)
    if conflict == "sidecar":
        Path(f"{newer}-wal").write_bytes(b"older WAL")
    else:
        Path(f"{ledger}.replaced-reset-20210101T000000000000Z").write_bytes(older.read_bytes())
    Path(f"{ledger}-wal").write_bytes(b"live WAL")
    for command in (("check",), ("restore", "ledger", backup), ("reset", "ledger", "--review-only")):
        code, out, err = _cli(*command, *options)
        assert code in (3, 4) and "for inspection" in out + err
        assert "Copy-Item" not in out + err and "Rename " not in out + err


@pytest.mark.parametrize("role", ("history", "ledger"))
@pytest.mark.parametrize("suffixes", [("",), ("-wal",), ("-shm",), ("", "-wal", "-shm")])
def test_read_only_files_refuse_before_saving_a_copy(tmp_path, pair, role, suffixes):
    main = tmp_path / f"{role}.db"
    options = _databases(tmp_path)
    backup = next(b["path"] for b in _json("backup", *options)[1]["backups"] if b["role"] == role)
    before = {file: file.read_bytes() for file in tmp_path.iterdir()}
    denied = [Path(f"{main}{suffix}") for suffix in suffixes]
    for path in denied:
        path.chmod(0o444)
    try:
        for _ in range(2):
            for command in (("restore", role, backup), ("reset", role)):
                code, _, errors = _cli(*command, *options, stdin=io.StringIO("reset\n"))
                assert code == 3 and "read-only attribute" in errors, errors
                assert ", ".join(map(str, denied)) in errors
    finally:
        for path in denied:
            path.chmod(0o666)
    assert {file: file.read_bytes() for file in tmp_path.iterdir()} == before


@pytest.mark.parametrize("operation", ("reset", "restore"))
@pytest.mark.parametrize(("change", "problem"), (
    ("sql=CAST(sql || x'202d2dff' AS TEXT)", "decode to UTF-8"),
    # SQLite's message then quotes the name, which Python cannot decode either.
    ("name=CAST(name || x'ff' AS TEXT), sql='CREATE x'", "UnicodeDecodeError"),
))
def test_undecodable_history_schema_can_be_replaced(tmp_path, pair, operation, change, problem):
    _, history = pair
    options = _databases(tmp_path)
    backup = _json("backup", *options)[1]["backups"][1]["path"]
    with closing(sqlite3.connect(history)) as db, db:
        db.execute("PRAGMA writable_schema=ON")
        db.execute(f"UPDATE sqlite_schema SET {change} WHERE type='trigger'")
    checked = _json("check", *options)[1]["checks"][1]
    assert checked["state"] == "damaged" and problem in checked["problems"][0], checked
    args = ("restore", "history", backup) if operation == "restore" else ("reset", "history")
    assert _cli(*args, *options, stdin=io.StringIO("reset\n"))[0] == 0


def test_no_reset_without_a_writable_archive_folder(tmp_path, pair):
    ledger, history = pair
    command = ("reset", "ledger", *_databases(tmp_path))
    token = _json(*command, "--review-only")[1]["review"]["token"]
    before = ledger.read_bytes(), history.read_bytes()
    # The sandbox's process identity need not be the USERNAME it inherited.
    user = "*S-1-1-0"
    acl = ["icacls", str(tmp_path)]
    subprocess.run([*acl, "/deny", f"{user}:(WD,AD)"], check=True, capture_output=True, timeout=30)
    try:
        code, result = _json(*command, "--commit", token)
        assert code in (3, 4) and not result["reset"], result
    finally:
        subprocess.run([*acl, "/remove:d", user], check=True, capture_output=True, timeout=30)
    assert (ledger.read_bytes(), history.read_bytes()) == before
