"""Database maintenance: check, backup, rotation and restore of one database.

Each operation runs under the pair's exclusive maintenance claims, held here
with ``hold_maintenance_claims``. Child-process trials (kills, concurrent
readers, a desktop beside a restore) are in ``test_database_maintenance.py``.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import shutil
import sqlite3

import pytest

import namisync.db.maintenance as maintenance
from namisync.core.planning import OperationKind
from namisync.db.claims import hold_maintenance_claims
from namisync.db.connections import connect_history_writer
from namisync.db.maintenance import (
    DatabaseCheckState,
    DatabaseRestoreFailed,
    backup_database,
    check_database,
    reset_database,
    restore_database,
    rotate_backups,
)
import namisync.db.migration as migration
from namisync.db.migration import DatabaseBackupFailed, MigrationStep, _BackupVerificationFailed
from namisync.db.schema import (
    HISTORY_SCHEMA_VERSION,
    LEDGER_SCHEMA_VERSION,
    DatabaseCause,
    DatabaseFacts,
    LedgerIsBackup,
    classify_database,
    validate_history_reader_contract,
    validate_ledger_reader_contract,
)
from namisync.db.timestamps import decode_utc, encode_utc
from namisync.workflows.database_pair import (
    DatabasePairState,
    initialize_database_pair,
    upgrade_database_pair,
    validate_database_pair,
)

from _db_fixtures import NOW, file_stat, operation, plan, seed_history_run, setup_recorder
from _db_fixtures import (
    maintenance_file_bytes as _files,
    snapshot_ledger_instance as _instance,
    snapshot_query as _query,
)
import _history_v10_fixture as saved_history
from _released_fixture import copy_released_pair
from _v5_fixture import V5_BACKUPS, copy_v5_pair, v5_rows


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and claims")

UTC = timezone.utc
_T1 = datetime(2026, 11, 25, 9, 30, 1, 250000, tzinfo=UTC)
_T2 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=UTC)
_BACKUP_NAME = re.compile(r"(ledger|history)\.db\.backup-g[1-9][0-9]*-(\d{8}T\d{12})Z")


def _pair(directory: Path, *, recorded: bool = True) -> tuple[Path, Path]:
    """A ready pair; the ledger holds one recorded run and History one run."""

    ledger, history = directory / "ledger.db", directory / "history.db"
    assert initialize_database_pair(ledger, history).state is DatabasePairState.READY
    if recorded:
        copy = operation(OperationKind.COPY, source=file_stat(), target=None)
        setup = setup_recorder(ledger, plan((copy,)))
        setup.recorder.close()
        seed_history_run(
            history, "seeded", ledger_instance_id=_instance(ledger),
            created_at=NOW, started_at=NOW,
        )
    return ledger, history


def _counts(main: Path) -> dict[str, int]:
    tables = [row[0] for row in _query(
        main, "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'",
    )]
    return {table: _query(main, f"SELECT count(*) FROM {table}")[0][0] for table in tables}


def _write_note(history: Path, run_token: str, note: str) -> None:
    with closing(connect_history_writer(history)) as connection:
        connection.execute("REPLACE INTO history_notes VALUES (?, ?)", (run_token, note))


def _notes(history: Path) -> list[tuple]:
    return _query(history, "SELECT run_token, note FROM history_notes ORDER BY run_token")


def _immutable(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


def _touch(path: Path, content: bytes = b"x") -> Path:
    path.write_bytes(content)
    return path


# --- backup ------------------------------------------------------------------


def test_ledger_backup_records_its_own_cut_and_leaves_the_source_main_unchanged(
    tmp_path: Path,
) -> None:
    ledger, history = _pair(tmp_path)
    source_counts = _counts(ledger)
    instance_id = _instance(ledger)
    main_before = ledger.read_bytes()
    wal_before = Path(f"{ledger}-wal").read_bytes() if Path(f"{ledger}-wal").exists() else None

    with hold_maintenance_claims(ledger, history) as claims:
        backup = backup_database(ledger, history=False, claim=claims.ledger, now=_T1)

    assert backup == ledger.with_name("ledger.db.backup-g1-20261125T093001250000Z")
    assert _BACKUP_NAME.fullmatch(backup.name)
    # The source main is byte-identical; a -wal that existed keeps its bytes.
    # A read-only connection may leave SQLite's own empty -wal and -shm behind.
    assert ledger.read_bytes() == main_before
    wal = Path(f"{ledger}-wal")
    if wal_before is None:
        assert not wal.exists() or wal.stat().st_size == 0
    else:
        assert wal.read_bytes() == wal_before
    assert _query(ledger, "SELECT count(*) FROM ledger_lineage") == [(0,)]
    # A standalone rollback-journal file: no sidecars, header bytes 18/19 = 1.
    assert [path.name for path in tmp_path.glob("ledger.db.backup-*")] == [backup.name]
    assert backup.read_bytes()[18:20] == b"\x01\x01"
    assert not list(tmp_path.glob("*.tmp"))
    with closing(_immutable(backup)) as connection:
        assert classify_database(connection, history=False) == LEDGER_SCHEMA_VERSION
        with pytest.raises(LedgerIsBackup):
            validate_ledger_reader_contract(connection)
        assert connection.execute(
            "SELECT kind, instance_id, at FROM ledger_lineage"
        ).fetchall() == [("backup-cut", instance_id, encode_utc(_T1))]
    assert _counts(backup) == {**source_counts, "ledger_lineage": source_counts["ledger_lineage"] + 1}


def test_history_backup_is_an_exact_current_copy(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    counts = _counts(history)
    main_before = history.read_bytes()

    with hold_maintenance_claims(ledger, history) as claims:
        backup = backup_database(history, history=True, claim=claims.history, now=_T1)

    assert backup.name == "history.db.backup-g1-20261125T093001250000Z"
    assert history.read_bytes() == main_before
    assert _counts(backup) == counts
    assert _query(backup, "SELECT run_token FROM history_runs") == [("seeded",)]
    with closing(_immutable(backup)) as connection:
        validate_history_reader_contract(connection)


def test_backup_copies_the_snapshot_it_counted_if_an_outside_writer_commits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    publish = maintenance.publish_verified_copy

    def commit_then_copy(*args):
        _write_note(history, "seeded", "committed after counts")
        return publish(*args)

    monkeypatch.setattr(maintenance, "publish_verified_copy", commit_then_copy)
    with hold_maintenance_claims(ledger, history) as claims:
        backup = backup_database(history, history=True, claim=claims.history, now=_T1)
    assert _notes(history) == [("seeded", "committed after counts")]
    assert _notes(backup) == []


def test_a_failed_backup_publishes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    before = _files(tmp_path)

    def reject(*_arguments, **_keywords) -> None:
        raise _BackupVerificationFailed("the backup failed its integrity check")

    monkeypatch.setattr(maintenance, "_verify_backup", reject)
    with hold_maintenance_claims(ledger, history) as claims:
        with pytest.raises(DatabaseBackupFailed, match="failed SQLite's integrity check") as failed:
            backup_database(ledger, history=False, claim=claims.ledger, now=_T1)
    assert "Keep the database files" in str(failed.value)
    assert failed.value.facts == DatabaseFacts("ledger", cause=DatabaseCause.DAMAGED)
    assert not re.search(r"delete|archive|reset", str(failed.value), re.IGNORECASE)
    assert "free space" not in str(failed.value)
    monkeypatch.undo()

    real_rename = os.rename

    def no_space(source, destination) -> None:
        if ".backup-" in str(destination):
            raise OSError(28, "There is not enough space on the disk")
        real_rename(source, destination)

    monkeypatch.setattr(os, "rename", no_space)
    with hold_maintenance_claims(ledger, history) as claims:
        with pytest.raises(DatabaseBackupFailed, match="free space"):
            backup_database(history, history=True, claim=claims.history, now=_T1)

    after = _files(tmp_path)
    assert not [name for name in after if ".backup-" in name or name.endswith(".tmp")]
    assert {name: after[name] for name in before if not name.endswith(("-wal", "-shm"))} == {
        name: value for name, value in before.items() if not name.endswith(("-wal", "-shm"))
    }


def test_a_backup_never_replaces_a_file_at_its_name(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    occupied = _touch(tmp_path / "ledger.db.backup-g1-20261125T093001250000Z", b"someone else's")

    with hold_maintenance_claims(ledger, history) as claims:
        with pytest.raises(DatabaseBackupFailed):
            backup_database(ledger, history=False, claim=claims.ledger, now=_T1, other=occupied)

    assert occupied.read_bytes() == b"someone else's"
    assert not list(tmp_path.glob("*.tmp"))


def test_a_ledger_backup_in_place_is_not_backed_up_again(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    with hold_maintenance_claims(ledger, history) as claims:
        backup = backup_database(ledger, history=False, claim=claims.ledger, now=_T1)
    copied = tmp_path / "copied"
    copied.mkdir()
    shutil.copyfile(backup, copied / "ledger.db")
    with hold_maintenance_claims(copied / "ledger.db", copied / "history.db") as claims:
        with pytest.raises(LedgerIsBackup):
            backup_database(copied / "ledger.db", history=False, claim=claims.ledger, now=_T2)
    assert sorted(path.name for path in copied.iterdir()) == [
        "history.db.claim", "ledger.db", "ledger.db.claim",
    ]


def test_maintenance_requires_the_databases_own_exclusive_claim(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path, recorded=False)
    with hold_maintenance_claims(ledger, history) as claims:
        for call in (
            lambda: backup_database(ledger, history=False, claim=claims.history, now=_T1),
            lambda: check_database(history, history=True, claim=claims.ledger, other=ledger),
            lambda: restore_database(
                ledger, ledger, history=False, claim=claims.history, now=_T1, other=history,
            ),
            lambda: rotate_backups(ledger, claim=claims.history, keep=3, protect=(ledger,)),
        ):
            with pytest.raises(ValueError, match="exclusive maintenance claim"):
                call()
        with pytest.raises(ValueError, match="timezone-aware"):
            backup_database(ledger, history=False, claim=claims.ledger, now=datetime(2026, 1, 1))


# --- rotation ----------------------------------------------------------------


def test_rotation_removes_only_the_oldest_recognized_backups(tmp_path: Path) -> None:
    import _winapi

    main = tmp_path / "ledger.db"
    _touch(main)
    stamps = [
        "20261120T000000000000", "20261121T000000000000", "20261122T000000000000",
        "20261123T000000000000", "20261124T000000000000",
    ]
    recognized = [_touch(tmp_path / f"ledger.db.backup-{stamp}Z") for stamp in stamps]
    # A numbered backup outranks every older-format file despite the earlier stamp.
    published = _touch(tmp_path / "ledger.db.backup-g1-20261119T000000000000Z")
    target = tmp_path / "elsewhere"
    target.mkdir()
    (tmp_path / "ledger.db.backup-20261130T000000000000Z").mkdir()
    _winapi.CreateJunction(str(target), str(tmp_path / "ledger.db.backup-20261129T000000000000Z"))
    noise = [
        _touch(tmp_path / name) for name in (
            "ledger.db.backup-v4-20261101T000000000000Z",
            "ledger.db.backup-v4-20261101T000000000001Z",
            "ledger.db.backup-0123456789abcdef.tmp",
            "ledger.db.migration-0123456789abcdef.tmp",
            "ledger.db.restore-0123456789abcdef.tmp",
            "ledger.db.replaced-20261101T000000000000Z",
            "ledger.db.replaced-20261101T000000000000Z-wal",
            "history.db.backup-20261101T000000000000Z",
            "ledger.db.backup-20261101T000000000000Z.old",
            "ledger.db.backup-2026110T000000000000Z",
            "LEDGER.DB.backup-20261101T000000000000Z",
            "ledger.db.backup-20261101T000000000000",
            # Unicode digits are not the stamp's ASCII digits.
            "ledger.db.backup-٢٠٢٦١١٢٩T000000000000Z",
        )
    ]
    before = _files(tmp_path)

    with hold_maintenance_claims(main, tmp_path / "history.db") as claims:
        rotation = rotate_backups(main, claim=claims.ledger, keep=3, protect=(main,))

    assert rotation.failures == ()
    assert sorted(path.name for path in rotation.removed) == sorted(
        path.name for path in recognized[:3]
    )
    assert not any(path.exists() for path in recognized[:3])
    assert all(path.exists() for path in (*recognized[3:], published, *noise))
    assert (tmp_path / "ledger.db.backup-20261130T000000000000Z").is_dir()
    assert os.path.lexists(tmp_path / "ledger.db.backup-20261129T000000000000Z")
    assert _files(tmp_path) == {
        name: value for name, value in before.items()
        if name not in {path.name for path in recognized[:3]}
    }


def test_a_failed_removal_is_reported_and_the_rest_rotate(tmp_path: Path) -> None:
    import _winapi

    main = tmp_path / "history.db"
    _touch(main)
    names = [f"history.db.backup-2026112{day}T000000000000Z" for day in range(5)]
    paths = [_touch(tmp_path / name) for name in names]
    # Open without delete sharing, as another program reading it would.
    handle = _winapi.CreateFile(
        str(paths[0]), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0,
    )
    try:
        with hold_maintenance_claims(tmp_path / "ledger.db", main) as claims:
            rotation = rotate_backups(main, claim=claims.history, keep=3, protect=(main,))
    finally:
        _winapi.CloseHandle(handle)
    assert [path.name for path, _ in rotation.failures] == [names[0]]
    assert [path.name for path in rotation.removed] == [names[1]]
    assert paths[0].exists() and not paths[1].exists()
    assert all(path.exists() for path in paths[2:])


def test_a_folder_that_cannot_be_listed_is_no_failed_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    main = _touch(tmp_path / "ledger.db")

    def denied(_path: object) -> None:
        raise PermissionError("denied")

    with hold_maintenance_claims(main, tmp_path / "history.db") as claims:
        monkeypatch.setattr("namisync.db.maintenance.os.scandir", denied)
        rotation = rotate_backups(main, claim=claims.ledger, keep=3, protect=(main,))
    assert (rotation.removed, rotation.failures) == ((), ())
    assert rotation.unlisted == (tmp_path, "PermissionError: denied")


# --- check -------------------------------------------------------------------


def _check(ledger: Path, history: Path, *, role_history: bool = False):
    with hold_maintenance_claims(ledger, history) as claims:
        return check_database(
            history if role_history else ledger,
            history=role_history,
            claim=claims.history if role_history else claims.ledger,
            other=ledger if role_history else history,
        )


def _replace_main(main: Path, source: Path) -> None:
    """Copy ``source``'s committed content over ``main``, sidecars removed."""

    for suffix in ("", "-wal", "-shm"):
        Path(f"{main}{suffix}").unlink(missing_ok=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as reader:
        with closing(sqlite3.connect(main)) as writer:
            reader.backup(writer)


def _garble(main: Path, offset: int) -> None:
    data = bytearray(main.read_bytes())
    data[offset:offset + 512] = b"\xa5" * 512
    main.write_bytes(bytes(data))


def _break_an_index(ledger: Path) -> None:
    """Zero the end of the hosts index page: integrity_check reports rows, nothing raises."""

    with closing(sqlite3.connect(ledger)) as connection:
        page = connection.execute(
            "SELECT rootpage FROM sqlite_schema WHERE name = 'sqlite_autoindex_hosts_1'"
        ).fetchone()[0]
        size = connection.execute("PRAGMA page_size").fetchone()[0]
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    data = bytearray(ledger.read_bytes())
    end = page * size
    data[end - 40:end] = b"\x00" * 40
    ledger.write_bytes(bytes(data))


def _violate_foreign_keys(ledger: Path, rows: int) -> None:
    with closing(sqlite3.connect(ledger, isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.executemany(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at) "
            "VALUES (?, ?, '2026-01-01T00:00:00.000000Z')",
            [(1000 + index, 2000 + index) for index in range(rows)],
        )


@pytest.mark.parametrize(("shape", "state"), [
    ("ok", DatabaseCheckState.OK),
    ("missing", DatabaseCheckState.MISSING),
    ("garbage-0", DatabaseCheckState.DAMAGED),
    ("garbage-100", DatabaseCheckState.DAMAGED),
    ("broken-index", DatabaseCheckState.DAMAGED),
    ("journal", DatabaseCheckState.DAMAGED),
    ("foreign-keys", DatabaseCheckState.FOREIGN_KEY_VIOLATIONS),
    ("newer", DatabaseCheckState.NEWER),
    ("wrong-role", DatabaseCheckState.WRONG_ROLE),
    ("old-shape", DatabaseCheckState.UNSUPPORTED),
    ("is-backup", DatabaseCheckState.IS_BACKUP),
])
def test_check_reports_each_ledger_state_and_writes_nothing(
    tmp_path: Path, shape: str, state: DatabaseCheckState,
) -> None:
    ledger, history = _pair(tmp_path)
    if shape == "missing":
        ledger.unlink()
    elif shape.startswith("garbage-"):
        _garble(ledger, int(shape.removeprefix("garbage-")))
    elif shape == "broken-index":
        _break_an_index(ledger)
    elif shape == "journal":
        Path(f"{ledger}-journal").write_bytes(b"")
    elif shape == "foreign-keys":
        _violate_foreign_keys(ledger, 2)
    elif shape == "newer":
        with closing(sqlite3.connect(ledger)) as connection, connection:
            connection.execute(
                "UPDATE schema_metadata SET value = ? WHERE key = 'schema_version'",
                (str(LEDGER_SCHEMA_VERSION + 1),),
            )
    elif shape == "wrong-role":
        _replace_main(ledger, history)
    elif shape == "old-shape":
        with closing(sqlite3.connect(ledger)) as connection, connection:
            connection.execute("DROP TABLE ledger_lineage")
    elif shape == "is-backup":
        with hold_maintenance_claims(ledger, history) as claims:
            backup = backup_database(ledger, history=False, claim=claims.ledger, now=_T1)
        _replace_main(ledger, backup)
    before = _files(tmp_path)

    result = _check(ledger, history)

    assert (result.role, result.state) == ("ledger", state)
    assert bool(result.problems) == (
        state not in (DatabaseCheckState.OK, DatabaseCheckState.MISSING)
    )
    assert len(result.problems) <= 20
    if state is DatabaseCheckState.UNSUPPORTED:
        # What was found only: which databases a reset discards is the pair's call.
        assert result.problems == ("unsupported ledger schema topology.",)
    assert _files(tmp_path) == before


def test_check_bounds_its_problems_to_twenty(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path, recorded=False)
    _violate_foreign_keys(ledger, 30)
    result = _check(ledger, history)
    # Admitted and intact apart from the violations: not damage.
    assert result.state is DatabaseCheckState.FOREIGN_KEY_VIOLATIONS
    assert len(result.problems) == 20
    assert result.problems[0].startswith("foreign key violation: mappings row ")

    class Damaged:
        # integrity_check already reports the bound; nothing more is read.
        def execute(self, sql: str):
            if sql == "PRAGMA integrity_check(20)":
                return [(f"problem {index}",) for index in range(20)]
            raise AssertionError(sql)

    integrity, violations = maintenance._problems(Damaged())
    assert (len(integrity), violations) == (20, [])


def test_check_reports_older_databases_and_sidecars_without_a_main(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "released")
    assert _check(ledger, history).state is DatabaseCheckState.OLDER
    assert _check(ledger, history, role_history=True).state is DatabaseCheckState.OLDER

    current, current_history = _pair(tmp_path / "current", recorded=False)
    current.unlink()
    Path(f"{current}-wal").write_bytes(b"")
    result = _check(current, current_history)
    assert result.state is DatabaseCheckState.MISSING
    assert result.problems == ("ledger.db-wal is present without its database",)


# --- restore -----------------------------------------------------------------


def _backup(ledger: Path, history: Path, *, role_history: bool = False, now=_T1) -> Path:
    with hold_maintenance_claims(ledger, history) as claims:
        return backup_database(
            history if role_history else ledger, history=role_history,
            claim=claims.history if role_history else claims.ledger, now=now,
        )


def _restore(ledger: Path, history: Path, backup: Path, *, role_history: bool = False):
    with hold_maintenance_claims(ledger, history) as claims:
        return restore_database(
            history if role_history else ledger, backup, history=role_history,
            claim=claims.history if role_history else claims.ledger, now=_T2,
            other=ledger if role_history else history,
        )


def test_ledger_restore_in_place_issues_a_new_instance_and_keeps_the_lineage(
    tmp_path: Path,
) -> None:
    ledger, history = _pair(tmp_path)
    old_instance = _instance(ledger)
    backup = _backup(ledger, history)
    backup_counts = _counts(backup)
    # The live ledger moves on after the backup.
    copy = operation(OperationKind.COPY, source=file_stat(identity_index=9), target=None)
    setup_recorder(ledger, plan((copy,)), run_token="b" * 32).recorder.close()
    replaced_counts = _counts(ledger)
    assert replaced_counts != {**backup_counts, "ledger_lineage": 0}
    inode = ledger.stat().st_ino

    result = _restore(ledger, history, backup)

    assert (result.role, result.kept_as, result.source) == ("ledger", "backup", backup)
    assert result.kept == ledger.with_name("ledger.db.backup-g2-20261125T100000000000Z")
    assert (result.restored_instance_id, result.cut_at) == (old_instance, _T1)
    assert result.instance_id not in (None, old_instance)
    assert ledger.stat().st_ino == inode
    assert _instance(ledger) == result.instance_id
    assert _counts(ledger) == backup_counts
    assert _query(ledger, "SELECT kind, instance_id, at FROM ledger_lineage") == [
        ("backup-cut", old_instance, encode_utc(_T1)),
    ]
    # The pre-restore backup holds what was replaced, cut at the restore.
    assert _counts(result.kept) == {**replaced_counts, "ledger_lineage": 1}
    assert _query(result.kept, "SELECT instance_id, at FROM ledger_lineage") == [
        (old_instance, encode_utc(_T2)),
    ]
    assert validate_database_pair(ledger, history).state is DatabasePairState.READY
    assert not list(tmp_path.glob("*.tmp"))


def test_a_database_with_only_foreign_key_violations_is_set_aside(
    tmp_path: Path,
) -> None:
    # Admitted, but no backup of it would restore, so it is renamed aside and
    # kept rather than backed up and overwritten in place.
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)
    _violate_foreign_keys(ledger, 2)
    assert _check(ledger, history).state is DatabaseCheckState.FOREIGN_KEY_VIOLATIONS

    result = _restore(ledger, history, backup)

    assert (result.kept_as, result.kept) == (
        "replaced", ledger.with_name("ledger.db.replaced-20261125T100000000000Z"),
    )
    assert _query(
        result.kept, "SELECT count(*) FROM mappings WHERE source_location_id >= 1000",
    ) == [(2,)]
    assert [path.name for path in tmp_path.glob("ledger.db.backup-*")] == [backup.name]
    assert _check(ledger, history).state is DatabaseCheckState.OK


def test_a_database_with_foreign_key_violations_is_not_backed_up(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    _violate_foreign_keys(ledger, 2)
    before = _files(tmp_path)

    with hold_maintenance_claims(ledger, history) as claims:
        with pytest.raises(DatabaseBackupFailed) as failed:
            backup_database(ledger, history=False, claim=claims.ledger, now=_T1)

    message = str(failed.value)
    assert "foreign key violations" in message
    assert "integrity check" not in message
    assert "Keep the database files" in message
    assert failed.value.facts == DatabaseFacts("ledger", cause=DatabaseCause.FOREIGN_KEYS)
    assert "free space" not in message
    assert not re.search(r"delete|archive|reset", message, re.IGNORECASE)
    after = _files(tmp_path)
    assert not [name for name in after if ".backup-" in name or name.endswith(".tmp")]
    assert {name: value for name, value in after.items() if not name.endswith(("-wal", "-shm"))} == {
        name: value for name, value in before.items() if not name.endswith(("-wal", "-shm"))
    }


def test_a_backup_file_with_foreign_key_violations_is_refused_before_any_change(
    tmp_path: Path,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)
    # A hand-made copy: the published backup, given a dangling reference.
    _violate_foreign_keys(backup, 1)
    assert not Path(f"{backup}-journal").exists()
    before = _files(tmp_path)

    with pytest.raises(maintenance.DatabaseRestoreRefused) as refused:
        _restore(ledger, history, backup)

    assert refused.value.reason == "backup-damaged"
    assert "foreign key violations" in str(refused.value)
    assert _files(tmp_path) == before


def test_a_database_failing_integrity_check_is_set_aside(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)
    _break_an_index(ledger)
    broken = ledger.read_bytes()

    result = _restore(ledger, history, backup)

    assert result.kept_as == "replaced"
    assert result.kept.read_bytes() == broken
    assert not list(tmp_path.glob("ledger.db.backup-g2-20261125T100000000000Z"))
    assert _check(ledger, history).state is DatabaseCheckState.OK


def test_restoring_from_the_oldest_backup_rotates_nothing(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    backups = [_backup(ledger, history, now=_T1 + timedelta(minutes=minute)) for minute in range(4)]
    contents = {path: path.read_bytes() for path in backups}

    result = _restore(ledger, history, backups[0])

    assert result.kept_as == "backup" and result.kept.exists()
    assert {path: path.read_bytes() for path in backups} == contents
    assert len(list(tmp_path.glob("ledger.db.backup-*"))) == 5


@pytest.mark.parametrize("offset", (0, 100))
def test_a_damaged_ledger_is_set_aside_with_its_sidecars_byte_for_byte(
    tmp_path: Path, offset: int,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)
    # Leave committed frames in the -wal, then damage the main.
    connection = sqlite3.connect(ledger, isolation_level=None)
    connection.execute("PRAGMA wal_autocheckpoint = 0")
    connection.execute("UPDATE hosts SET display_name = 'after backup'")
    connection.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    connection.close()
    _garble(ledger, offset)
    damaged = {
        suffix: Path(f"{ledger}{suffix}").read_bytes()
        for suffix in ("", "-wal", "-shm") if Path(f"{ledger}{suffix}").exists()
    }
    assert set(damaged) == {"", "-wal", "-shm"} and damaged["-wal"]

    result = _restore(ledger, history, backup)

    assert (result.kept_as, result.kept) == (
        "replaced", ledger.with_name("ledger.db.replaced-20261125T100000000000Z"),
    )
    assert {
        suffix: Path(f"{result.kept}{suffix}").read_bytes() for suffix in damaged
    } == damaged
    assert ledger.read_bytes()[18:20] == b"\x02\x02"
    assert not Path(f"{ledger}-journal").exists()
    assert _instance(ledger) == result.instance_id
    assert validate_database_pair(ledger, history).state is DatabasePairState.READY
    assert not list(tmp_path.glob("*.tmp"))


def test_history_restores_in_place_into_a_missing_slot_and_aside(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history, role_history=True)
    seed_history_run(history, "later", ledger_instance_id=_instance(ledger),
                     created_at=NOW, started_at=NOW)

    result = _restore(ledger, history, backup, role_history=True)
    assert (result.kept_as, result.instance_id, result.cut_at) == ("backup", None, None)
    assert _query(history, "SELECT run_token FROM history_runs") == [("seeded",)]
    assert _query(result.kept, "SELECT run_token FROM history_runs ORDER BY 1") == [
        ("later",), ("seeded",),
    ]

    for suffix in ("", "-wal", "-shm"):
        Path(f"{history}{suffix}").unlink(missing_ok=True)
    result = _restore(ledger, history, backup, role_history=True)
    assert (result.kept_as, result.kept) == (None, None)
    assert history.read_bytes()[18:20] == b"\x02\x02"
    assert validate_database_pair(ledger, history).state is DatabasePairState.READY

    released = copy_released_pair(tmp_path / "released")[1]
    for suffix in ("", "-wal", "-shm"):
        Path(f"{history}{suffix}").unlink(missing_ok=True)
        if Path(f"{released}{suffix}").exists():
            shutil.copyfile(f"{released}{suffix}", f"{history}{suffix}")
    result = _restore(ledger, history, backup, role_history=True)
    assert result.kept_as == "replaced"
    assert validate_database_pair(ledger, history).state is DatabasePairState.READY


def test_a_history_copy_that_did_not_land_is_unconfirmed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # History has no instance id: its row counts tell restored from replaced.
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history, role_history=True)
    seed_history_run(history, "later", ledger_instance_id=_instance(ledger),
                     created_at=NOW, started_at=NOW)
    monkeypatch.setattr(maintenance, "_copy_into_place", lambda image, path: None)

    with pytest.raises(DatabaseRestoreFailed, match="could not be confirmed") as failed:
        _restore(ledger, history, backup, role_history=True)
    assert failed.value.unconfirmed
    # The kept file is carried by the error, not repeated in its message.
    assert failed.value.kept is not None and failed.value.kept.exists()
    assert str(failed.value.kept) not in str(failed.value)


def test_a_restore_image_that_fails_verification_restores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = _pair(tmp_path)
    backup = _backup(ledger, history)
    instance_id = _instance(ledger)

    def reject(*_arguments, **_keywords) -> None:
        raise sqlite3.DatabaseError("restore image row counts differ from the backup")

    monkeypatch.setattr(maintenance, "_verify_image", reject)
    with pytest.raises(DatabaseRestoreFailed, match="nothing was restored") as failed:
        _restore(ledger, history, backup)
    assert not failed.value.unconfirmed
    # The pre-restore backup was published first; the failure carries it.
    assert failed.value.kept == ledger.with_name("ledger.db.backup-g2-20261125T100000000000Z")
    assert failed.value.kept.exists() and str(failed.value.kept) not in str(failed.value)
    assert _instance(ledger) == instance_id
    assert not list(tmp_path.glob("*.restore-*"))


def test_a_migrated_pair_backs_up_and_restores(tmp_path: Path) -> None:
    ledger, history = copy_released_pair(tmp_path / "data")
    assert upgrade_database_pair(ledger, history, create=True).contract.state is DatabasePairState.READY
    backup = _backup(ledger, history)
    result = _restore(ledger, history, backup)
    assert result.kept_as == "backup"
    assert validate_database_pair(ledger, history).state is DatabasePairState.READY


# --- restore of an older backup (M2-B21 O3) ---------------------------------------


def _upgraded_v5_pair(directory: Path) -> tuple[Path, Path, Path, Path]:
    """The saved v5 pair updated to v7, a saved v5 ledger backup and the update's own."""

    ledger, history = copy_v5_pair(directory, backups=True)
    saved = directory / next(name for name in V5_BACKUPS if name.startswith("ledger.db.backup-"))
    upgraded = upgrade_database_pair(ledger, history, create=True)
    assert upgraded.contract.state is DatabasePairState.READY
    kept, history_backup = upgraded.backups
    assert history_backup.name.startswith("history.db.backup-v9-")
    assert kept.name.startswith("ledger.db.backup-v5-")
    return ledger, history, saved, kept


@pytest.mark.parametrize("source", ("maintenance", "migration"))
def test_v9_history_upgrade_and_restore_keep_rows_and_add_only_empty_tables(tmp_path, source):
    ledger, history = copy_v5_pair(tmp_path / "data", backups=True)
    assert _check(ledger, history, role_history=True).state is DatabaseCheckState.OLDER
    before = v5_rows(history, tmp_path / "before", history=True)
    result = upgrade_database_pair(ledger, history, create=True)
    assert result.contract.state is DatabasePairState.READY
    assert v5_rows(history, tmp_path / "after", history=True) == before
    fresh = _pair(tmp_path / "fresh", recorded=False)[1]
    topology = "SELECT type, name, tbl_name, sql FROM sqlite_schema ORDER BY type, name"
    assert _query(history, topology) == _query(fresh, topology)
    assert _query(history, "SELECT value FROM schema_metadata WHERE key = 'schema_version'") == [
        (str(HISTORY_SCHEMA_VERSION),),
    ]
    backup = result.backups[1] if source == "migration" else history.parent / next(
        name for name in V5_BACKUPS if name.startswith("history.db.backup-")
    )
    original = backup.read_bytes()
    rows = v5_rows(backup, tmp_path / "saved", history=True)
    restored = _restore(ledger, history, backup, role_history=True)
    assert restored.updated_from == 9 and backup.read_bytes() == original
    assert _check(ledger, history, role_history=True).state is DatabaseCheckState.OK
    assert v5_rows(history, tmp_path / "restored", history=True) == rows
    assert _counts(history) == {
        **_counts(backup), "history_prune_marks": 0, "history_prune_counts": 0,
        "history_notes": 0, "history_desktop_runs": 0,
    }


@pytest.mark.parametrize(("version", "name"), [
    (version, name) for version, names in saved_history.BACKUPS.items() for name in names
])
def test_an_older_history_backup_is_updated_in_the_restore_image(
    tmp_path: Path, version: int, name: str,
) -> None:
    ledger, history = _pair(tmp_path / "data")
    _write_note(history, "seeded", "written after the backup")
    backup = saved_history.copy_history(tmp_path / "saved", version).with_name(name)
    original = backup.read_bytes()
    before = _counts(backup)
    runs = "SELECT * FROM history_runs ORDER BY id"
    events = "SELECT * FROM history_events ORDER BY run_id, event_seq"
    rows = _query(backup, runs), _query(backup, events)
    assert "history_desktop_runs" not in before and rows[0] and rows[1]
    assert ("history_notes" in before) == (version == 11)
    notes = _notes(backup) if version == 11 else []

    restored = _restore(ledger, history, backup, role_history=True)

    assert restored.updated_from == version and backup.read_bytes() == original
    assert _check(ledger, history, role_history=True).state is DatabaseCheckState.OK
    assert (_query(history, runs), _query(history, events)) == rows
    assert _counts(history) == {"history_notes": 0, **before, "history_desktop_runs": 0}
    assert _notes(history) == notes
    # The replaced History's note stays with its backup and attaches to no restored run.
    assert _notes(restored.kept) == [("seeded", "written after the backup")]


def test_history_backup_restore_and_reset_carry_notes(tmp_path: Path) -> None:
    ledger, history = _pair(tmp_path)
    _write_note(history, "seeded", "at the backup")
    backup = _backup(ledger, history, role_history=True)
    assert _notes(backup) == [("seeded", "at the backup")]
    _write_note(history, "seeded", "edited since")

    restored = _restore(ledger, history, backup, role_history=True)

    assert restored.updated_from is None
    assert _notes(history) == [("seeded", "at the backup")]
    assert _notes(restored.kept) == [("seeded", "edited since")]
    with hold_maintenance_claims(ledger, history) as claims:
        reset = reset_database(
            history, lambda review: review.token, history=True, claim=claims.history,
            now=_T2 + timedelta(minutes=1), other=ledger,
        )
    assert _notes(history) == []
    assert _notes(reset.kept) == [("seeded", "at the backup")]


def _ledger_facts(main: Path) -> dict[str, object]:
    return {
        "version": _query(main, "SELECT value FROM schema_metadata WHERE key = 'schema_version'"),
        "instance": _instance(main),
        "lineage": _query(main, "SELECT id, kind, instance_id, at FROM ledger_lineage ORDER BY id"),
        "sequence": _query(main, "SELECT name, seq FROM sqlite_sequence ORDER BY name"),
    }


@pytest.mark.parametrize("target", ("in-place", "missing", "set-aside"))
@pytest.mark.parametrize("source", ("maintenance", "migration"))
def test_a_v5_ledger_backup_is_updated_in_the_restore_image(
    tmp_path: Path, source: str, target: str,
) -> None:
    # Before O3 both were refused as backup-older. A `namisync backup` of the
    # v5 ledger and the v5 update's own backup both carry their cut.
    ledger, history, saved, kept = _upgraded_v5_pair(tmp_path / "data")
    backup = saved if source == "maintenance" else kept
    backup_bytes = backup.read_bytes()
    rows = v5_rows(backup, tmp_path / "rows-backup", history=False)
    facts = _ledger_facts(backup)
    assert facts["version"] == [("5",)]
    (cut,) = [at for _id, kind, instance, at in facts["lineage"]
              if kind == "backup-cut" and instance == facts["instance"]]
    live_instance = _instance(ledger)
    if target == "missing":
        for suffix in ("", "-wal", "-shm"):
            Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    elif target == "set-aside":
        _garble(ledger, 100)
        assert _check(ledger, history).state is DatabaseCheckState.DAMAGED

    result = _restore(ledger, history, backup)

    assert result.updated_from == 5
    assert (result.source, result.restored_instance_id) == (backup, facts["instance"])
    assert result.cut_at == decode_utc(cut)
    assert result.kept_as == {"in-place": "backup", "missing": None, "set-aside": "replaced"}[target]
    restored = _ledger_facts(ledger)
    assert restored["version"] == [(str(LEDGER_SCHEMA_VERSION),)] == [("7",)]
    # A new instance; the backup's lineage, its own cut included, and its
    # sqlite_sequence are kept, and every typed row is the backup's.
    assert restored["instance"] == result.instance_id
    assert result.instance_id not in (facts["instance"], live_instance)
    assert (restored["lineage"], restored["sequence"]) == (facts["lineage"], facts["sequence"])
    assert v5_rows(ledger, tmp_path / "rows-restored", history=False) == rows
    # The current contract, exact topology included.
    assert _check(ledger, history).state is DatabaseCheckState.OK
    assert validate_database_pair(ledger, history).state is DatabasePairState.READY
    assert backup.read_bytes() == backup_bytes
    assert not list(ledger.parent.glob("*.tmp*"))


def test_the_image_runs_the_steps_in_one_transaction_with_foreign_keys_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history, saved, _kept = _upgraded_v5_pair(tmp_path / "data")
    calls: list[tuple] = []
    run_steps = maintenance.run_steps
    connect = sqlite3.connect

    def foreign_keys_on(database, *arguments, **keywords):
        # Python's connections start with foreign keys off; turn them on for
        # the image, so only restore's own pragma can turn them off.
        connection = connect(database, *arguments, **keywords)
        if ".restore-" in str(database):
            connection.execute("PRAGMA foreign_keys = ON")
        return connection

    monkeypatch.setattr(sqlite3, "connect", foreign_keys_on)

    def recorded(connection, role, source, target, context):
        calls.append((
            role, source, target, connection.in_transaction,
            connection.execute("PRAGMA foreign_keys").fetchone()[0],
        ))
        run_steps(connection, role, source, target, context)

    monkeypatch.setattr(maintenance, "run_steps", recorded)
    # A current backup takes no step.
    assert _restore(ledger, history, _backup(ledger, history)).updated_from is None
    assert calls == []
    for suffix in ("", "-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink(missing_ok=True)
    _restore(ledger, history, saved)

    assert calls == [("ledger", 5, LEDGER_SCHEMA_VERSION, True, 0)]


def test_a_step_breaking_its_post_conditions_in_the_image_restores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history, saved, _kept = _upgraded_v5_pair(tmp_path / "data")
    step = migration.MIGRATION_STEPS[("ledger", 5)]

    def loses_lineage(connection: sqlite3.Connection, context) -> None:
        step.apply(connection, context)
        connection.execute("DELETE FROM ledger_lineage")

    monkeypatch.setitem(
        migration.MIGRATION_STEPS, ("ledger", 5), MigrationStep("ledger", 5, 6, loses_lineage),
    )
    main = ledger.read_bytes()
    facts = _ledger_facts(ledger)

    with pytest.raises(DatabaseRestoreFailed, match="changed its database's lineage") as failed:
        _restore(ledger, history, saved)

    # Deterministic, so no space or access advice: the backup cannot be updated.
    message = str(failed.value)
    assert message.startswith(f"NamiSync could not update the backup {saved} from ledger v5")
    assert "nothing was restored" in message and "does not depend on space or access" in message
    assert "Keep the backup file and report this problem" in message
    assert "free space" not in message and "write access" not in message
    assert not failed.value.unconfirmed
    # The pre-restore backup was published first; the failure carries it.
    assert failed.value.kept == ledger.with_name("ledger.db.backup-g1-20261125T100000000000Z")
    assert ledger.read_bytes() == main and _ledger_facts(ledger) == facts
    assert not list(ledger.parent.glob("*.restore-*"))


@pytest.mark.parametrize(("change", "refusal"), [
    # Counts kept, so only the lineage check can see it.
    ("lineage", "restore image lineage differs from the backup"),
    # Lineage kept, so only the count check can see it before publication.
    ("counts", "restore image row counts differ from the backup"),
])
def test_the_image_check_refuses_what_differs_from_the_backup_after_the_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str, refusal: str,
) -> None:
    # A change after the steps' own post-conditions: only the image check,
    # distinct from them, stands between it and publication.
    ledger, history, saved, _kept = _upgraded_v5_pair(tmp_path / "data")
    run_steps = maintenance.run_steps

    def steps_then_change(connection, role, source, target, context):
        run_steps(connection, role, source, target, context)
        if change == "lineage":
            connection.execute(
                "UPDATE ledger_lineage SET at = '2000-01-01T00:00:00.000000Z' "
                "WHERE id = (SELECT min(id) FROM ledger_lineage)"
            )
        else:
            connection.execute(
                "INSERT INTO hosts(host_key, display_name, first_seen_at, last_seen_at) "
                "VALUES ('extra', 'extra', '2000-01-01T00:00:00.000000Z', "
                "'2000-01-01T00:00:00.000000Z')"
            )

    monkeypatch.setattr(maintenance, "run_steps", steps_then_change)
    main = ledger.read_bytes()
    facts = _ledger_facts(ledger)

    with pytest.raises(DatabaseRestoreFailed, match=refusal) as failed:
        _restore(ledger, history, saved)

    # Refused before publication, never left for the read-back to find.
    assert not failed.value.unconfirmed
    assert ledger.read_bytes() == main and _ledger_facts(ledger) == facts
    assert not list(ledger.parent.glob("*.restore-*"))
