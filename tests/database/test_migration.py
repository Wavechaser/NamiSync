"""The schema migrator: classification, exclusive access, backup and rollback.

Real files throughout; concurrency uses real child processes. Pair-level
migration, interruption and admission live in
``tests/workflows/test_database_pair_migration.py``.
"""

from __future__ import annotations

from contextlib import closing
import dataclasses
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
from time import monotonic, sleep

import pytest

import namisync.db.migration as migration
import namisync.db.schema as schema_module
from namisync.core.formats import FORMAT_VERSIONS
from namisync.core.scalars import MAX_POPULATION_ROWS
from namisync.db.claims import (
    DatabaseInUse,
    acquire_database_claim,
    hold_maintenance_claims,
)
from namisync.db.connections import connect_history_writer
from namisync.db.contracts import (
    DatabaseDamagedError,
    probe_database_file_contract,
)
from namisync.db.history import HistoryRepository
from namisync.db.maintenance import DatabaseCheckState, check_database
from namisync.db.migration import (
    MIGRATION_STEPS,
    DatabaseBackupFailed,
    DatabaseMigrationFailed,
    migrate_database,
)
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import (
    HISTORY_FORMATS,
    HISTORY_SCHEMA_VERSION,
    LEDGER_FORMATS,
    LEDGER_SCHEMA_VERSION,
    RELEASED_HISTORY_SCHEMA_VERSION,
    RELEASED_LEDGER_SCHEMA_VERSION,
    DatabaseCause,
    DatabaseFacts,
    DatabaseMigrationRequired,
    DatabaseNewerVersion,
    DatabaseRoleMismatch,
    LedgerIsBackup,
    SchemaResetRequired,
    classify_database,
    initialize_history,
    initialize_ledger,
)
from namisync.db.timestamps import decode_utc

from namisync.interfaces.database_guidance import cli_error

from _child_process import WAIT_SECONDS, Child, run_child
from _db_fixtures import damage_table_pages
import _history_v10_fixture as saved_history
from _released_fixture import (
    carried_rows,
    copy_released_pair,
    copy_released_role,
    released_columns,
)
from _v5_fixture import V5_BACKUPS, copy_v5_pair, copy_v5_with_current_history, v5_rows


pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file sharing and claims")

# The formats each schema version embeds, as literals. A core format bump
# changes FORMAT_VERSIONS and fails here until a new schema version, with its
# migration or invalidating step, pins the new value. Unreleased ledger v5
# took path-key 2 in place (M2-A9d, user decision 2026-12-02).
PINNED_FORMATS = {
    ("ledger", 5): {
        "event": 5, "evidence": 2, "identity": 1, "numeric": 1,
        "path-key": 2, "preimage": 1, "recording": 1,
    },
    ("ledger", 6): {
        "event": 5, "evidence": 2, "identity": 1, "numeric": 1,
        "path-key": 2, "preimage": 1, "recording": 1,
    },
    ("ledger", 7): {
        "event": 5, "evidence": 3, "identity": 1, "numeric": 1,
        "path-key": 2, "preimage": 1, "recording": 1,
    },
    ("history", 9): {"event": 5, "numeric": 1, "preimage": 1, "recording": 1},
    ("history", 10): {"event": 5, "numeric": 1, "preimage": 1, "recording": 1},
    ("history", 11): {"event": 5, "numeric": 1, "preimage": 1, "recording": 1},
    ("history", 12): {"event": 5, "numeric": 1, "preimage": 1, "recording": 1},
}
_HOLD_SQLITE = """
import sqlite3, sys
connection = sqlite3.connect(sys.argv[1], isolation_level=None)
mode = sys.argv[2]
if mode == "reader":
    connection.execute("SELECT count(*) FROM schema_metadata").fetchall()
elif mode == "read-transaction":
    connection.execute("BEGIN")
    connection.execute("SELECT count(*) FROM schema_metadata").fetchall()
elif mode == "writer":
    connection.execute("BEGIN IMMEDIATE")
    connection.execute("PRAGMA user_version = 7")
    connection.execute("COMMIT")
print("held", flush=True)
sys.stdin.read()
"""
_PIN_LIKE_DESKTOP = """
import sys
from pathlib import Path
from namisync.interfaces.web.paths import WindowsPathLeaseNative
handle = WindowsPathLeaseNative().open(Path(sys.argv[1]), directory=False)
print("held", flush=True)
sys.stdin.read()
"""
_TRY_READ = """
import sqlite3, sys
connection = sqlite3.connect(sys.argv[1], timeout=0, isolation_level=None)
try:
    connection.execute("SELECT count(*) FROM schema_metadata").fetchall()
    print("read")
except sqlite3.OperationalError as error:
    print("refused " + str(error))
"""
_TRY_WRITE = """
import sqlite3, sys
connection = sqlite3.connect(sys.argv[1], timeout=0, isolation_level=None)
try:
    connection.execute("BEGIN IMMEDIATE")
    connection.execute("PRAGMA user_version = 9")
    connection.execute("COMMIT")
    print("wrote")
except sqlite3.OperationalError as error:
    print("refused " + str(error))
"""


def _bytes(main: Path) -> dict[str, bytes | None]:
    return {
        suffix: Path(f"{main}{suffix}").read_bytes() if Path(f"{main}{suffix}").exists() else None
        for suffix in ("", "-wal")
    }


def _eventually(operation):
    # Windows may release a killed process's handles and locks slightly late.
    deadline = monotonic() + WAIT_SECONDS
    while True:
        try:
            return operation()
        except DatabaseInUse:
            if monotonic() > deadline:
                raise
            sleep(0.05)


def _migrate_ledger(main: Path) -> migration.DatabaseMigration:
    with acquire_database_claim(main, exclusive=True) as claim:
        return migrate_database(main, history=False, claim=claim)


def _classify_cold(main: Path, *, history: bool) -> str:
    try:
        probe_database_file_contract(main, history=history)
    except DatabaseMigrationRequired:
        return "older"
    return "current"


@pytest.fixture
def released_ledger(tmp_path: Path) -> Path:
    return copy_released_role(tmp_path / "data", history=False)


def test_each_schema_version_embeds_exactly_its_pinned_formats() -> None:
    declared = {
        ("ledger", LEDGER_SCHEMA_VERSION): {name: FORMAT_VERSIONS[name] for name in LEDGER_FORMATS},
        ("history", HISTORY_SCHEMA_VERSION): {
            name: FORMAT_VERSIONS[name] for name in HISTORY_FORMATS
        },
    }
    # A frozen version's rows are literals in the product, never today's formats.
    frozen = {
        key: {
            name.removeprefix("format."): int(value)
            for name, value in rows if name.startswith("format.")
        }
        for key, (_digest, rows) in schema_module._FROZEN_VERSIONS.items()
    }
    assert {**frozen, **declared} == PINNED_FORMATS
    assert all(frozen[key] == declared[key] for key in frozen.keys() & declared.keys())


def test_every_supported_source_version_has_a_migration_step() -> None:
    for role, oldest, current in (
        ("ledger", RELEASED_LEDGER_SCHEMA_VERSION, LEDGER_SCHEMA_VERSION),
        ("history", RELEASED_HISTORY_SCHEMA_VERSION, HISTORY_SCHEMA_VERSION),
    ):
        version = oldest
        while version < current:
            step = MIGRATION_STEPS[(role, version)]
            assert (step.role, step.source_version) == (role, version)
            assert step.target_version > version
            version = step.target_version
        assert version == current
    assert {key[0] for key in MIGRATION_STEPS} == {"ledger", "history"}


@pytest.mark.parametrize("history", (False, True), ids=("ledger", "history"))
def test_released_database_classifies_older_and_altered_topology_is_refused(
    tmp_path: Path, history: bool,
) -> None:
    main = copy_released_role(tmp_path / "data", history=history)
    before = _bytes(main)
    with pytest.raises(DatabaseMigrationRequired, match="must be updated before use"):
        probe_database_file_contract(main, history=history)
    assert _bytes(main) == before
    with closing(sqlite3.connect(main)) as connection:
        with connection:
            connection.execute("DROP INDEX " + (
                "history_runs_started_idx" if history else "volumes_serial_idx"
            ))
    with pytest.raises(SchemaResetRequired, match="schema topology"):
        probe_database_file_contract(main, history=history)


@pytest.mark.parametrize(("history", "change"), [
    *(
        (history, change)
        for history in (False, True)
        for change in (
            "schema-version", "format-above", "unknown-role", "other-role",
            "missing-format", "wrong-format", "unknown-format",
        )
    ),
    (False, "missing-instance"),
    (False, "malformed-instance"),
    (False, "path-key-1"),
])
def test_current_metadata_is_newer_or_refused_without_change(
    tmp_path: Path, history: bool, change: str,
) -> None:
    main = (initialize_history if history else initialize_ledger)(tmp_path / "database.db")
    statement = {
        "schema-version": (
            "UPDATE schema_metadata SET value = ? WHERE key = 'schema_version'",
            (str((HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION) + 1),),
        ),
        "format-above": (
            "UPDATE schema_metadata SET value = ? WHERE key = 'format.recording'",
            (str(FORMAT_VERSIONS["recording"] + 1),),
        ),
        "unknown-role": (
            "UPDATE schema_metadata SET value = 'unknown' WHERE key = 'role'", (),
        ),
        "other-role": (
            "UPDATE schema_metadata SET value = ? WHERE key = 'role'",
            ("ledger" if history else "history",),
        ),
        "missing-instance": ("DELETE FROM schema_metadata WHERE key = 'instance_id'", ()),
        "malformed-instance": (
            "UPDATE schema_metadata SET value = ? WHERE key = 'instance_id'", ("A" * 32,),
        ),
        "missing-format": ("DELETE FROM schema_metadata WHERE key = 'format.numeric'", ()),
        "wrong-format": (
            "UPDATE schema_metadata SET value = '0' WHERE key = 'format.numeric'", (),
        ),
        "unknown-format": (
            "INSERT INTO schema_metadata(key, value) VALUES ('format.unknown', '1')", (),
        ),
        # A development ledger v5 written before path-key 2 needs a reset.
        "path-key-1": (
            "UPDATE schema_metadata SET value = '1' WHERE key = 'format.path-key'", (),
        ),
    }[change]
    with closing(sqlite3.connect(main)) as connection:
        with connection:
            assert connection.execute(*statement).rowcount == 1
    before = _bytes(main)
    newer = change in {"schema-version", "format-above"}
    swapped = change in {"other-role", "unknown-role"}
    expected = (
        DatabaseNewerVersion if newer else DatabaseRoleMismatch if swapped
        else SchemaResetRequired
    )
    repository = HistoryRepository if history else LedgerRepository
    for consumer in (
        lambda: probe_database_file_contract(main, history=history),
        lambda: repository(main),
        lambda: (initialize_history if history else initialize_ledger)(main),
    ):
        with pytest.raises(expected) as raised:
            consumer()
        assert type(raised.value) is expected
        text = str(raised.value).lower()
        if newer or swapped:
            assert ("newer namisync" in text) is newer
            assert ("look swapped" in text) is (change == "other-role")
            assert ("is not a namisync" in text) is (change == "unknown-role")
            assert not {"delete", "archive", "reset"} & set(text.replace(".", " ").split())
        else:
            assert "unsupported" in text and raised.value.facts is not None
            if change == "path-key-1":
                assert "(format.path-key)" in text
        assert _bytes(main) == before


def test_fresh_ledger_never_reuses_a_deleted_highest_id(tmp_path: Path) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    now = "2026-01-01T00:00:00.000000Z"
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            volume = connection.execute(
                "INSERT INTO volumes(serial, fs_type, first_seen_at, last_seen_at) "
                "VALUES ('serial', 'NTFS', ?, ?) RETURNING id", (now, now),
            ).fetchone()[0]
            insert = (
                "INSERT INTO locations(volume_id, volume_relative_path, "
                "volume_relative_path_key, created_at, last_seen_at) "
                "VALUES (?, ?, ?, ?, ?) RETURNING id"
            )
            connection.execute(insert, (volume, "a", "A", now, now))
            highest = connection.execute(insert, (volume, "b", "B", now, now)).fetchone()[0]
            connection.execute("DELETE FROM locations WHERE id = ?", (highest,))
            assert connection.execute(insert, (volume, "c", "C", now, now)).fetchone()[0] > highest
    with closing(sqlite3.connect(history)) as connection:
        assert connection.execute(
            "SELECT count(*) FROM sqlite_schema WHERE name = 'sqlite_sequence'"
        ).fetchone()[0] == 0


def test_history_run_ledger_instance_is_checked_and_write_once(tmp_path: Path) -> None:
    history = initialize_history(tmp_path / "history.db")
    insert = (
        "INSERT INTO history_runs(run_token, session_id, activity_kind, host_key, "
        "ledger_instance_id, created_at, current_state, context_hash, "
        "event_chain_hash, prefix_projection_hash) "
        "VALUES (?, 's', 'sync', 'h', ?, '2026-01-01T00:00:00.000000Z', 'running', "
        "x'00', x'00', zeroblob(32))"
    )
    with closing(connect_history_writer(history)) as connection:
        for malformed in ("A" * 32, "0" * 31, "g" * 32):
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(insert, ("bad", malformed))
        connection.execute(insert, ("run", "0" * 32))
        with pytest.raises(sqlite3.IntegrityError, match="ledger instance is immutable"):
            connection.execute(
                "UPDATE history_runs SET ledger_instance_id = ? WHERE run_token = 'run'",
                ("1" * 32,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="ledger instance is immutable"):
            connection.execute(
                "UPDATE history_runs SET ledger_instance_id = NULL WHERE run_token = 'run'"
            )


def test_migration_requires_the_held_exclusive_claim_of_its_database(
    released_ledger: Path, tmp_path: Path,
) -> None:
    other = tmp_path / "data" / "other.db"
    before = _bytes(released_ledger)
    with acquire_database_claim(released_ledger, exclusive=False) as shared:
        with pytest.raises(ValueError, match="exclusive maintenance claim"):
            migrate_database(released_ledger, history=False, claim=shared)
    with acquire_database_claim(other, exclusive=True) as foreign:
        with pytest.raises(ValueError, match="exclusive maintenance claim"):
            migrate_database(released_ledger, history=False, claim=foreign)
    released = acquire_database_claim(released_ledger, exclusive=True)
    released.release()
    with pytest.raises(ValueError, match="exclusive maintenance claim"):
        migrate_database(released_ledger, history=False, claim=released)
    assert _bytes(released_ledger) == before
    assert not list(released_ledger.parent.glob("*.backup-*"))


def test_failed_verification_rolls_back_and_names_its_verified_backup(
    released_ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = carried_rows(released_ledger, tmp_path / "before", history=False)

    def refuse(*args, **kwargs):
        raise sqlite3.DatabaseError("injected verification failure")

    monkeypatch.setattr(migration, "_verify", refuse)
    with acquire_database_claim(released_ledger, exclusive=True) as claim:
        with pytest.raises(DatabaseMigrationFailed) as raised:
            migrate_database(released_ledger, history=False, claim=claim)
    backup = raised.value.backup
    assert raised.value.path == released_ledger
    assert backup is not None and str(backup) in str(raised.value)
    assert "left unchanged" in str(raised.value)
    assert "delete" not in str(raised.value).lower()
    assert backup.name.startswith("ledger.db.backup-v4-")
    assert _classify_cold(released_ledger, history=False) == "older"
    assert carried_rows(released_ledger, tmp_path / "after", history=False) == old
    with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert classify_database(connection, history=False) == 4
    assert carried_rows(backup, tmp_path / "backup", history=False) == old
    assert [path.name for path in released_ledger.parent.glob("*.tmp*")] == []

    monkeypatch.undo()
    with acquire_database_claim(released_ledger, exclusive=True) as claim:
        second = migrate_database(released_ledger, history=False, claim=claim)
    assert second.backup is not None and second.backup != backup
    assert _classify_cold(released_ledger, history=False) == "current"


@pytest.mark.parametrize("supplied", ("0" * 32, None), ids=("stamped", "unstamped"))
def test_a_released_history_stamps_every_run_with_exactly_the_id_given(
    tmp_path: Path, supplied: str | None,
) -> None:
    main = copy_released_role(tmp_path / "data", history=True)
    with acquire_database_claim(main, exclusive=True) as claim:
        migrate_database(main, history=True, claim=claim, ledger_instance_id=supplied)
    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        stamps = [row[0] for row in connection.execute("SELECT ledger_instance_id FROM history_runs")]
    assert stamps and set(stamps) == {supplied}


@pytest.mark.parametrize(("supplied", "stamp"), (
    ("0" * 32, "f" * 32), ("0" * 32, None), (None, "f" * 32),
), ids=("other-ledger", "one-unstamped", "stray-stamp"))
def test_a_released_history_run_with_another_stamp_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, supplied: str | None, stamp: str | None,
) -> None:
    main = copy_released_role(tmp_path / "data", history=True)
    old = carried_rows(main, tmp_path / "before", history=True)
    drop_aside = migration._drop_aside

    def restamp_one_run(connection, step):
        # After the copy, before verification: one run differs from the id given.
        connection.execute(
            "UPDATE history_runs SET ledger_instance_id = ? "
            "WHERE id = (SELECT min(id) FROM history_runs)",
            (stamp,),
        )
        drop_aside(connection, step)

    monkeypatch.setattr(migration, "_drop_aside", restamp_one_run)
    with acquire_database_claim(main, exclusive=True) as claim:
        with pytest.raises(DatabaseMigrationFailed, match="left unchanged") as raised:
            migrate_database(main, history=True, claim=claim, ledger_instance_id=supplied)
    assert "stamps do not match" in str(raised.value)
    backup = raised.value.backup
    assert backup is not None and backup.name.startswith("history.db.backup-v8-")
    assert _classify_cold(main, history=True) == "older"
    assert carried_rows(main, tmp_path / "after", history=True) == old
    assert carried_rows(backup, tmp_path / "backup", history=True) == old


_LATER_INDEX = {
    "ledger": "CREATE INDEX later_step_idx ON mapping_correspondence(source_inventory_id)",
    "history": "CREATE INDEX later_step_idx ON history_runs(created_at)",
}


@pytest.fixture
def later_step(monkeypatch: pytest.MonkeyPatch):
    """Register a synthetic step from the current version, as a later release would.

    Returns the version it reaches. This build's reader contract knows no
    later version, so the caller's check of it is skipped for that role only;
    integrity, foreign keys and every step post-condition still run.
    """

    contract = migration._validate_reader_contract

    def register(role: str, *statements: str, keeps_version: bool = False) -> int:
        history = role == "history"
        current = HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION

        def apply(connection: sqlite3.Connection, context: migration.MigrationContext) -> None:
            for statement in statements:
                connection.execute(statement)
            if not keeps_version:
                connection.execute(
                    "UPDATE schema_metadata SET value = ? WHERE key = 'schema_version'",
                    (str(current + 1),),
                )

        monkeypatch.setitem(
            MIGRATION_STEPS, (role, current),
            migration.MigrationStep(role, current, current + 1, apply),
        )
        monkeypatch.setattr(
            migration, "HISTORY_SCHEMA_VERSION" if history else "LEDGER_SCHEMA_VERSION",
            current + 1,
        )

        def current_contract(connection: sqlite3.Connection, *, history: bool) -> None:
            if history != (role == "history"):
                contract(connection, history=history)

        monkeypatch.setattr(migration, "_validate_reader_contract", current_contract)
        return current + 1

    return register


def _facts(main: Path, *, history: bool) -> dict[str, object]:
    """What a step after 0.1.0 keeps, read from the file, with its version."""

    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        tables = [
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name <> 'schema_metadata' ORDER BY name"
            )
        ]
        facts: dict[str, object] = {
            "version": connection.execute(
                "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
            ).fetchone()[0],
            "counts": {
                table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in tables
            },
        }
        if history:
            facts["stamps"] = connection.execute(
                "SELECT id, ledger_instance_id FROM history_runs ORDER BY id"
            ).fetchall()
        else:
            facts["instance"] = connection.execute(
                "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
            ).fetchone()[0]
            facts["lineage"] = connection.execute(
                "SELECT * FROM ledger_lineage ORDER BY id"
            ).fetchall()
            facts["sequence"] = connection.execute(
                "SELECT name, seq FROM sqlite_sequence ORDER BY name"
            ).fetchall()
            facts["highest inventory id"] = connection.execute(
                "SELECT max(id) FROM inventory"
            ).fetchone()[0]
    return facts


def test_a_later_ledger_step_keeps_instance_lineage_sequence_and_counts(
    tmp_path: Path, later_step,
) -> None:
    ledger, history = copy_v5_pair(tmp_path / "data")
    before = _facts(ledger, history=False)
    history_files = _bytes(history)
    # The saved ledger deleted its highest inventory rows: a rebuild would
    # reset the sequence to the highest id left and issue those ids again.
    assert dict(before["sequence"])["inventory"] > before["highest inventory id"]
    assert before["lineage"]
    target = later_step("ledger", _LATER_INDEX["ledger"])

    result = _migrate_ledger(ledger)

    # From the saved v5 ledger through the real v6 and v7 steps to the synthetic one.
    assert result.source_version == 5
    assert result.backup is not None
    assert result.backup.name.startswith("ledger.db.backup-v5-")
    assert result.ledger_instance_id == before["instance"]
    after = _facts(ledger, history=False)
    assert after.pop("version") == str(target)
    before.pop("version")
    assert after == before
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute(
            "SELECT count(*) FROM sqlite_schema WHERE name = 'later_step_idx'"
        ).fetchone()[0] == 1
    assert _bytes(history) == history_files


_LATER_LEDGER_BREAKS = {
    "instance id": (
        f"UPDATE schema_metadata SET value = '{'0' * 32}' WHERE key = 'instance_id'",
    ),
    "lineage": ("UPDATE ledger_lineage SET at = '2000-01-01T00:00:00.000000Z'",),
    # What a rebuild that copies explicit ids does.
    "sqlite_sequence": (
        "UPDATE sqlite_sequence SET seq = (SELECT max(id) FROM inventory) "
        "WHERE name = 'inventory'",
    ),
    "row counts": (
        "DELETE FROM mapping_correspondence "
        "WHERE rowid = (SELECT min(rowid) FROM mapping_correspondence)",
    ),
    "new table": (
        "CREATE TABLE later_step_rows(value TEXT) STRICT",
        "INSERT INTO later_step_rows VALUES ('added')",
    ),
}


@pytest.mark.parametrize("broken", (*_LATER_LEDGER_BREAKS, "schema version"))
def test_a_later_ledger_step_breaking_a_post_condition_rolls_back(
    tmp_path: Path, later_step, broken: str,
) -> None:
    ledger, _history = copy_v5_pair(tmp_path / "data")
    before = _facts(ledger, history=False)
    files = _bytes(ledger)
    if broken == "schema version":
        later_step("ledger", _LATER_INDEX["ledger"], keeps_version=True)
    else:
        later_step("ledger", _LATER_INDEX["ledger"], *_LATER_LEDGER_BREAKS[broken])

    with pytest.raises(DatabaseMigrationFailed, match="left unchanged") as raised:
        _migrate_ledger(ledger)

    fact = "row counts" if broken == "new table" else broken
    assert re.search(
        f"the ledger step from v{LEDGER_SCHEMA_VERSION} to v{LEDGER_SCHEMA_VERSION + 1} "
        + ("did not leave schema version" if fact == "schema version"
           else f"changed its database's {fact}"),
        str(raised.value),
    )
    assert raised.value.backup is not None
    assert _bytes(ledger) == files
    assert _facts(ledger, history=False) == before


@pytest.mark.parametrize("stamps", (False, True), ids=("keeps", "restamps"))
def test_a_later_history_step_never_writes_the_callers_stamp(
    tmp_path: Path, later_step, stamps: bool,
) -> None:
    # The caller's stamp reaches only the 0.1.0 import; a later step that
    # writes it, past the write-once trigger, rolls back.
    _ledger, history = copy_v5_with_current_history(tmp_path / "data")
    before = _facts(history, history=True)
    files = _bytes(history)
    assert {stamp for _id, stamp in before["stamps"]} - {None}
    restamp = (
        "DROP TRIGGER history_runs_finalized_update",
        "DROP TRIGGER history_runs_ledger_instance_immutable",
        f"UPDATE history_runs SET ledger_instance_id = '{'c' * 32}'",
    )
    target = later_step("history", _LATER_INDEX["history"], *(restamp if stamps else ()))

    with acquire_database_claim(history, exclusive=True) as claim:
        if stamps:
            with pytest.raises(DatabaseMigrationFailed, match="left unchanged") as raised:
                migrate_database(history, history=True, claim=claim, ledger_instance_id="c" * 32)
            assert "changed its database's run stamps" in str(raised.value)
            assert _bytes(history) == files
        else:
            result = migrate_database(
                history, history=True, claim=claim, ledger_instance_id="c" * 32,
            )
            assert (result.source_version, result.ledger_instance_id) == (
                HISTORY_SCHEMA_VERSION, None,
            )
            before["version"] = str(target)
    assert _facts(history, history=True) == before


def test_a_later_step_leaving_a_dangling_reference_is_refused_by_the_callers_check(
    tmp_path: Path, later_step,
) -> None:
    # Every step post-condition holds (counts, instance, lineage, sequence);
    # only the caller's final foreign key check sees the broken reference.
    ledger, _history = copy_v5_pair(tmp_path / "data")
    before = _facts(ledger, history=False)
    files = _bytes(ledger)
    later_step(
        "ledger", _LATER_INDEX["ledger"],
        "UPDATE operations SET run_id = 999999 WHERE id = (SELECT min(id) FROM operations)",
    )

    with pytest.raises(DatabaseMigrationFailed, match="left unchanged") as raised:
        _migrate_ledger(ledger)

    assert "migrated database failed its foreign key check" in str(raised.value)
    assert _bytes(ledger) == files
    assert _facts(ledger, history=False) == before


# --- ledger v5 and v6 to v7 --------------------------------------------------


def _topology(main: Path) -> list[tuple]:
    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        return schema_module._without_statistics(schema_module._schema_topology(connection))


def test_a_v5_ledger_steps_to_v7_in_place_with_a_backup_in_the_maintenance_format(
    tmp_path: Path,
) -> None:
    ledger, _history = copy_v5_pair(tmp_path / "data")
    before = _facts(ledger, history=False)
    rows = v5_rows(ledger, tmp_path / "before", history=False)

    result = _migrate_ledger(ledger)

    assert (result.source_version, result.ledger_instance_id) == (5, before["instance"])
    after = _facts(ledger, history=False)
    assert (after.pop("version"), before.pop("version")) == ("7", "5")
    assert after == before
    assert v5_rows(ledger, tmp_path / "after", history=False) == rows
    assert _topology(ledger) == _topology(initialize_ledger(tmp_path / "fresh" / "ledger.db"))
    assert _classify_cold(ledger, history=False) == "current"

    # The backup is the v5 ledger in the maintenance format: standalone, with
    # one cut naming its own instance at the time its name records.
    backup = result.backup
    assert backup is not None
    stamp = re.fullmatch(r"ledger\.db\.backup-v5-(\d{8}T\d{12})Z", backup.name).group(1)
    with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert classify_database(connection, history=False) == 5
        cut = schema_module.ledger_backup_cut(connection)
        lineage = connection.execute(
            "SELECT id, kind, instance_id, at FROM ledger_lineage ORDER BY id"
        ).fetchall()
    assert cut is not None and decode_utc(cut).strftime("%Y%m%dT%H%M%S%f") == stamp
    assert lineage == [*before["lineage"], (lineage[-1][0], "backup-cut", before["instance"], cut)]
    copied = v5_rows(backup, tmp_path / "backup", history=False)
    assert {table: value for table, value in copied.items() if table != "ledger_lineage"} == {
        table: value for table, value in rows.items() if table != "ledger_lineage"
    }


# Ledger v7 keeps v6's topology. Only two metadata values change.
LEDGER_V6_TOPOLOGY = (
    "9419e58bd0f1d3606b4aee1b227baf5e4390b9ca527701725123c4f5d0c1653e", 34,
)
LEDGER_V6_METADATA = {
    "role": "ledger",
    "schema_version": "6",
    "format.event": "5",
    "format.evidence": "2",
    "format.identity": "1",
    "format.numeric": "1",
    "format.path-key": "2",
    "format.preimage": "1",
    "format.recording": "1",
}
LEDGER_V7_METADATA = {**LEDGER_V6_METADATA, "schema_version": "7", "format.evidence": "3"}


def test_saved_ledger_v6_steps_to_v7_without_rewriting_evidence(tmp_path: Path) -> None:
    # Produced at 53ced0cb by copy_v5_pair and migrate_database on its ledger.
    saved = Path(__file__).parents[1] / "assets" / "ledger_v6.db"
    ledger = tmp_path / "ledger.db"
    shutil.copyfile(saved, ledger)
    assert hashlib.sha256(ledger.read_bytes()).hexdigest() == (
        "83e987946623c6773cf0af1cc89d494565a4c225c7e89cbe510e0776426b76f3"
    )
    assert _classify_cold(ledger, history=False) == "older"
    before = _facts(ledger, history=False)
    rows = v5_rows(ledger, tmp_path / "before", history=False)
    assert rows["inventory"] and rows["recording_commands"]
    with closing(sqlite3.connect(ledger)) as connection:
        metadata = dict(connection.execute("SELECT key, value FROM schema_metadata"))
    assert metadata == {**LEDGER_V6_METADATA, "instance_id": before["instance"]}

    result = _migrate_ledger(ledger)

    assert result.source_version == 6
    assert result.backup.name.startswith("ledger.db.backup-v6-")
    assert _classify_cold(ledger, history=False) == "current"
    assert _facts(ledger, history=False) == {**before, "version": "7"}
    assert v5_rows(ledger, tmp_path / "after", history=False) == rows


def test_ledger_v7_is_pinned_so_the_next_change_must_be_a_step(tmp_path: Path) -> None:
    assert LEDGER_SCHEMA_VERSION == 7
    instance = "0" * 32
    assert dict(schema_module._metadata_rows(False, instance)) == {
        **LEDGER_V7_METADATA, "instance_id": instance,
    }
    stepped, _history = copy_v5_pair(tmp_path / "data")
    _migrate_ledger(stepped)
    for main in (initialize_ledger(tmp_path / "fresh" / "ledger.db"), stepped):
        topology = _topology(main)
        assert (schema_module._topology_digest(topology), len(topology)) == LEDGER_V6_TOPOLOGY
        with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
            metadata = dict(connection.execute("SELECT key, value FROM schema_metadata"))
        assert {key: value for key, value in metadata.items() if key != "instance_id"} == (
            LEDGER_V7_METADATA
        )


# --- History v10 and v11 to v12 -------------------------------------------------

# Each saved History predates its next step. History v12 is pinned as ledger
# v7 is above. Its successor moves its literals into ``_FROZEN_VERSIONS``.
HISTORY_V10_TOPOLOGY = (
    "0a4618cf0011d848388af43f9ea55ddfb0d679c0d655fe3dd81cf315b6fdcabd", 32,
)
HISTORY_V10_METADATA = {
    "role": "history",
    "schema_version": "10",
    "format.event": "5",
    "format.numeric": "1",
    "format.preimage": "1",
    "format.recording": "1",
}
HISTORY_V11_TOPOLOGY = (
    "c8cc4eae3811f1f937e3b20eb93795e6f7c411e112406152c6aa46ff50f70845", 33,
)
HISTORY_V11_METADATA = {**HISTORY_V10_METADATA, "schema_version": "11"}
HISTORY_V12_TOPOLOGY = (
    "ab169c754f684e694df8385cf2e7292e62a3aff086a00c0003557d866f1eade6", 35,
)
HISTORY_V12_METADATA = {**HISTORY_V11_METADATA, "schema_version": "12"}


def _history_rows(main: Path) -> dict[str, list[tuple]]:
    """Every row of every table but ``schema_metadata``, stored hashes included."""

    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        tables = [
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' AND name <> 'schema_metadata' ORDER BY name"
            )
        ]
        return {
            table: sorted(connection.execute(f"SELECT * FROM {table}").fetchall(), key=repr)
            for table in tables
        }


@pytest.mark.parametrize("version", (10, 11))
def test_the_saved_history_steps_to_v12_with_its_recorded_rows(
    tmp_path: Path, version: int,
) -> None:
    recorded = saved_history.PROVENANCE[version]
    assert sorted(path.name for path in saved_history.FIXTURES[version].iterdir()) == sorted(
        [*recorded["files"], "PROVENANCE.json"]
    )
    assert recorded["product_tree_clean"] is True
    assert all(step["exit"] == step["expected"] for step in recorded["steps"])
    history = saved_history.copy_history(tmp_path / "data", version)
    for name, identity in recorded["files"].items():
        data = (history.parent / name).read_bytes()
        assert (len(data), hashlib.sha256(data).hexdigest()) == (
            identity["size"], identity["sha256"],
        ), name

    assert _classify_cold(history, history=True) == "older"
    # The live History and its two maintenance backups.
    assert len(recorded["databases"]) == 3
    for name, expected in recorded["databases"].items():
        main = history.parent / name
        with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
            assert classify_database(connection, history=True) == version, name
            assert dict(connection.execute("SELECT key, value FROM schema_metadata")) == (
                expected["schema_metadata"]
            ), name
            assert {
                table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in expected["row_counts"]
            } == expected["row_counts"], name

    with closing(sqlite3.connect(history.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        runs = [
            dict(row) for row in connection.execute(
                """SELECT activity_kind, filesystem_status, ledger_instance_id, item_count,
                          (SELECT count(*) FROM history_events
                            WHERE run_id = run.id AND item_order IS NOT NULL) AS held_items,
                          (SELECT group_concat(stage, ',' ORDER BY stage) FROM history_prune_marks
                            WHERE run_id = run.id) AS prune_stages
                     FROM history_runs AS run ORDER BY id"""
            )
        ]
    assert runs == recorded["history_runs"]
    assert {run["activity_kind"] for run in runs} == {
        "sync", "inventory", "baseline", "verify", "rebaseline", "purge", "forget",
        "restore", "reset", "prune",
    }
    # Both pruning routes, and a run that still holds every item.
    assert {run["prune_stages"] for run in runs if run["item_count"]} == {"1,2", "1", None}
    assert any(
        run["held_items"] == run["item_count"] > 0 and run["prune_stages"] is None
        for run in runs
    )
    rows = _history_rows(history)

    with acquire_database_claim(history, exclusive=True) as claim:
        result = migrate_database(history, history=True, claim=claim)

    assert result.source_version == version
    assert result.backup is not None
    assert result.backup.name.startswith(f"history.db.backup-v{version}-")
    assert _history_rows(result.backup) == rows
    assert _history_rows(history) == {"history_notes": [], **rows, "history_desktop_runs": []}
    assert _classify_cold(history, history=True) == "current"
    # The product's reader accounts for every item a prune removed.
    with HistoryRepository(history) as repository:
        assert len(repository.list_summaries()) == len(runs)
        if version == 11:
            [(token, note)] = rows["history_notes"]
            summary = repository.get_summary(token)
            assert summary.note == note == "Last sync before migration"
            assert summary.earlier_related_run is summary.later_related_run is None
            assert len(repository.get_item_page(token).items) == summary.item_count > 0


def _assert_history(main: Path, topology: tuple[str, int], metadata: dict[str, str]) -> None:
    built = _topology(main)
    assert (schema_module._topology_digest(built), len(built)) == topology
    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        assert dict(connection.execute("SELECT key, value FROM schema_metadata")) == metadata


@pytest.mark.parametrize(("version", "topology", "metadata"), (
    (10, HISTORY_V10_TOPOLOGY, HISTORY_V10_METADATA),
    (11, HISTORY_V11_TOPOLOGY, HISTORY_V11_METADATA),
))
def test_the_frozen_history_is_what_the_saved_file_was_made_under(
    tmp_path: Path, version: int, topology: tuple[str, int], metadata: dict[str, str],
) -> None:
    digest, rows = schema_module._FROZEN_VERSIONS[("history", version)]
    assert (digest, dict(rows)) == (topology[0], metadata)
    with closing(sqlite3.connect(":memory:")) as connection:
        for statement in schema_module._frozen_statements(True, version):
            connection.execute(statement)
        built = schema_module._schema_topology(connection)
    assert (schema_module._topology_digest(built), len(built)) == topology
    _assert_history(saved_history.copy_history(tmp_path / "data", version), topology, metadata)


@pytest.mark.parametrize("source", ("fresh", "v8", "v9", "v10", "v11"))
def test_history_v12_is_pinned_so_the_next_change_must_be_a_step(
    tmp_path: Path, source: str,
) -> None:
    assert HISTORY_SCHEMA_VERSION == 12
    assert dict(schema_module._metadata_rows(True, None)) == HISTORY_V12_METADATA
    if source == "fresh":
        main = initialize_history(tmp_path / "data" / "history.db")
    else:
        if source == "v8":
            main = copy_released_role(tmp_path / "data", history=True)
        elif source == "v9":
            main = copy_v5_pair(tmp_path / "data")[1]
        else:
            main = saved_history.copy_history(tmp_path / "data", int(source[1:]))
        with acquire_database_claim(main, exclusive=True) as claim:
            assert f"v{migrate_database(main, history=True, claim=claim).source_version}" == source

    _assert_history(main, HISTORY_V12_TOPOLOGY, HISTORY_V12_METADATA)
    rows = _history_rows(main)
    assert rows["history_desktop_runs"] == []
    if source != "v11":
        assert rows["history_notes"] == []


def test_cascade_deletes_on_a_stepped_ledger_look_correspondence_up_by_both_indexes(
    tmp_path: Path,
) -> None:
    ledger, _history = copy_v5_pair(tmp_path / "data")
    _migrate_ledger(ledger)
    with closing(sqlite3.connect(ledger)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        plan = [
            row[3] for row in connection.execute(
                "EXPLAIN QUERY PLAN DELETE FROM inventory WHERE location_id = ?", (1,),
            )
        ]
    for index in ("mapping_correspondence_source_idx", "mapping_correspondence_target_idx"):
        assert any(f"USING COVERING INDEX {index} " in step for step in plan), plan


# The population wall (``MAX_POPULATION_ROWS``) is this test's size, with one
# pair a row. It caps neither: a location also keeps its missing rows, and each
# pairing adds its own pairs. ``_FORGET`` is forget's inventory statement.
# Forget deletes the pairings first, so it finds no pairs left to cascade;
# purge deletes acknowledged-missing rows whose pairs do cascade.
_CEILING = 150_000
_PROGRESS_GRAIN = 64
_FORGET = "DELETE FROM inventory WHERE location_id = ?"


def _populate_two_locations(connection: sqlite3.Connection, rows: int) -> tuple[int, int]:
    """A mapping between two new locations, ``rows`` files each, every file a pair."""

    stamp = "2026-12-19T00:00:00.000000Z"
    connection.execute("BEGIN IMMEDIATE")
    (volume,) = connection.execute("SELECT min(id) FROM volumes").fetchone()
    source, target = (
        connection.execute(
            "INSERT INTO locations(volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?)",
            (volume, f"scale-{side}", f"SCALE-{side.upper()}", stamp, stamp),
        ).lastrowid
        for side in ("source", "target")
    )
    mapping = connection.execute(
        "INSERT INTO mappings(source_location_id, target_location_id, created_at) "
        "VALUES (?, ?, ?)", (source, target, stamp),
    ).lastrowid
    for location in (source, target):
        connection.executemany(
            "INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind, "
            "presence, scope_token) VALUES (?, ?, ?, 'file', 'present', 'scale')",
            ((location, f"f{index:06d}.bin", f"F{index:06d}.BIN") for index in range(rows)),
        )
    connection.execute(
        "INSERT INTO mapping_correspondence(mapping_id, source_inventory_id, "
        "target_inventory_id, source_identity_volume_serial, source_identity_file_index, "
        "last_seen_at, run_token, op_token) "
        "SELECT ?, source_row.id, target_row.id, 'ABCD1234', '1', ?, 'run', 'op' "
        "FROM inventory AS source_row JOIN inventory AS target_row "
        "ON target_row.location_id = ? AND target_row.rel_path_key = source_row.rel_path_key "
        "WHERE source_row.location_id = ?",
        (mapping, stamp, target, source),
    )
    connection.execute("COMMIT")
    return source, target


def _longest_program(connection: sqlite3.Connection, statement: str) -> int:
    """The most instructions in the statement's program or any foreign key action's.

    ``EXPLAIN`` lists the main program, then each sub-program; each restarts
    at address 0.
    """

    lengths: list[int] = []
    for address, *_rest in connection.execute(f"EXPLAIN {statement}", (0,)):
        if address == 0:
            lengths.append(0)
        lengths[-1] += 1
    return max(lengths)


def _vm_steps(connection: sqlite3.Connection, statement: str, location: int, limit: int) -> int:
    """Run ``statement`` counting VM instructions; interrupt it past ``limit``.

    Returns an upper bound on the instructions executed: the handler runs
    after every ``_PROGRESS_GRAIN`` of them.
    """

    calls = 0

    def tick() -> int:
        nonlocal calls
        calls += 1
        return int(calls * _PROGRESS_GRAIN > limit)

    connection.set_progress_handler(tick, _PROGRESS_GRAIN)
    try:
        connection.execute(statement, (location,))
    except sqlite3.OperationalError as error:
        if "interrupted" not in str(error):
            raise
        pytest.fail(f"the delete passed its linear bound of {limit} VM steps")
    finally:
        connection.set_progress_handler(None, 0)
    return (calls + 1) * _PROGRESS_GRAIN


def test_forgetting_a_location_at_the_row_ceiling_on_a_stepped_ledger_is_linear(
    tmp_path: Path,
) -> None:
    """Deleting a location's inventory rows through the cascades is linear in what it deletes.

    Its pairs are still there, as a purge's are; a forget deletes the pairings
    first, so its own inventory delete has none left to cascade.

    The bound is derived from the compiled program, not measured. Every
    lookup in the plan is an index SEARCH, so each loop in the program and in
    its two cascade sub-programs runs once per matching row: the inventory
    rows are collected (k) and deleted (k); each deletion counts its
    correspondence children (m in all) and invokes both cascades (2k), whose
    own collect and delete loops run once per pair (2m). Each of those
    1 + 4k + 3m units (the 1 is the prologue) executes at most every
    instruction of its program once, so a delete of k rows with m pairs takes
    at most L(1 + 4k + 3m) VM steps, L being the longest program. Without the
    v6 indexes each cascade scans every pair, k times m.
    """

    assert _CEILING == MAX_POPULATION_ROWS
    ledger, _history = copy_v5_pair(tmp_path / "data")
    _migrate_ledger(ledger)  # v6 through the step, not created fresh
    with closing(sqlite3.connect(ledger, isolation_level=None)) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        source, target = _populate_two_locations(connection, _CEILING)
        plan = [row[3] for row in connection.execute(f"EXPLAIN QUERY PLAN {_FORGET}", (0,))]
        assert all(step.startswith("SEARCH ") for step in plan), plan
        for index in ("mapping_correspondence_source_idx", "mapping_correspondence_target_idx"):
            assert any(f"USING COVERING INDEX {index} " in step for step in plan), plan
        longest = _longest_program(connection, _FORGET)
        bound = longest * (1 + 4 * _CEILING + 3 * _CEILING)

        for location in (source, target):
            connection.execute("SAVEPOINT forget")
            steps = _vm_steps(connection, _FORGET, location, bound)
            assert connection.execute(
                "SELECT count(*) FROM inventory WHERE location_id = ?", (location,),
            ).fetchone()[0] == 0
            assert connection.execute(
                "SELECT count(*) FROM mapping_correspondence AS pair "
                "JOIN mappings AS mapping ON mapping.id = pair.mapping_id "
                "WHERE mapping.source_location_id = ?", (source,),
            ).fetchone()[0] == 0
            assert steps <= bound
            connection.execute("ROLLBACK TO forget")
            connection.execute("RELEASE forget")


def test_a_v5_backup_copied_into_place_is_refused_before_any_backup(tmp_path: Path) -> None:
    ledger, history = copy_v5_pair(tmp_path / "data", backups=True)
    saved = next(name for name in V5_BACKUPS if name.startswith("ledger.db.backup-"))
    for suffix in ("-wal", "-shm"):
        Path(f"{ledger}{suffix}").unlink()
    shutil.copyfile(ledger.parent / saved, ledger)
    files = {
        path.name: path.read_bytes() for path in ledger.parent.iterdir()
    }

    with pytest.raises(LedgerIsBackup, match="backup copied into place"):
        probe_database_file_contract(ledger, history=False)
    with hold_maintenance_claims(ledger, history) as claims:
        with pytest.raises(LedgerIsBackup, match="backup copied into place"):
            migrate_database(ledger, history=False, claim=claims.ledger)
        checked = check_database(
            ledger, history=False, claim=claims.ledger, other=history,
        )
    assert checked.state is DatabaseCheckState.IS_BACKUP
    assert {
        path.name: path.read_bytes() for path in ledger.parent.iterdir()
        if not path.name.endswith(".claim")
    } == files


@pytest.mark.parametrize("change", ("topology", "role", "path-key-1", "format"))
def test_a_v5_ledger_that_is_not_exactly_v5_is_refused_unchanged(
    tmp_path: Path, change: str,
) -> None:
    ledger, _history = copy_v5_pair(tmp_path / "data")
    statement = {
        "topology": ("DROP INDEX volumes_serial_idx", ()),
        "role": ("DELETE FROM schema_metadata WHERE key = 'role'", ()),
        "path-key-1": (
            "UPDATE schema_metadata SET value = '1' WHERE key = 'format.path-key'", (),
        ),
        # A frozen version's formats are literals, not today's values.
        "format": ("UPDATE schema_metadata SET value = '6' WHERE key = 'format.event'", ()),
    }[change]
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            connection.execute(*statement)
    files = _bytes(ledger)

    with pytest.raises(SchemaResetRequired) as raised:
        probe_database_file_contract(ledger, history=False)

    assert type(raised.value) is SchemaResetRequired
    assert str(raised.value) == {
        "topology": "unsupported ledger schema topology.",
        "role": "unsupported ledger schema metadata (role).",
        "path-key-1": "unsupported ledger schema metadata (format.path-key).",
        "format": "unsupported ledger schema metadata (format.event).",
    }[change]
    # Never a version this NamiSync says it updates.
    assert "schema version" not in str(raised.value)
    assert raised.value.facts.restorable is (change != "path-key-1")
    assert _bytes(ledger) == files


def test_the_0_1_0_import_refuses_statements_that_no_longer_build_v5(
    released_ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The import's statements are derived from today's; built from today's
    # unchanged they would carry v6's indexes, and the pinned digest refuses.
    old = carried_rows(released_ledger, tmp_path / "before", history=False)
    step = MIGRATION_STEPS[("ledger", RELEASED_LEDGER_SCHEMA_VERSION)]
    monkeypatch.setitem(
        MIGRATION_STEPS, ("ledger", RELEASED_LEDGER_SCHEMA_VERSION),
        dataclasses.replace(step, statements=schema_module._schema_statements(False)),
    )

    with pytest.raises(DatabaseMigrationFailed, match="left unchanged") as raised:
        _migrate_ledger(released_ledger)

    assert "the ledger step from v4 to v5 did not build the v5 schema" in str(raised.value)
    assert _classify_cold(released_ledger, history=False) == "older"
    assert carried_rows(released_ledger, tmp_path / "after", history=False) == old


def test_steps_run_only_inside_their_callers_transaction(tmp_path: Path) -> None:
    ledger, _history = copy_v5_pair(tmp_path / "data")
    connection = migration._open_exclusive(ledger)
    try:
        with pytest.raises(ValueError, match="caller's transaction"):
            migration.run_steps(
                connection, "ledger", RELEASED_LEDGER_SCHEMA_VERSION, LEDGER_SCHEMA_VERSION,
                migration.MigrationContext(),
            )
    finally:
        connection.close()


def test_backup_never_replaces_an_existing_file(
    released_ledger: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    moment = datetime(2026, 11, 25, 1, 2, 3, 456789, tzinfo=timezone.utc)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    monkeypatch.setattr(migration, "datetime", FixedClock)
    occupied = released_ledger.with_name("ledger.db.backup-v4-20261125T010203456789Z")
    occupied.write_bytes(b"someone else's file")
    before = _bytes(released_ledger)
    with acquire_database_claim(released_ledger, exclusive=True) as claim:
        with pytest.raises(DatabaseBackupFailed) as raised:
            migrate_database(released_ledger, history=False, claim=claim)
    assert type(raised.value.__cause__) is FileExistsError
    assert "could not write a verified backup" in str(raised.value)
    assert "changed nothing" in str(raised.value)
    assert raised.value.facts == DatabaseFacts(
        "ledger", restorable=False, cause=DatabaseCause.UPDATE_UNWRITTEN,
    )
    assert occupied.read_bytes() == b"someone else's file"
    assert _bytes(released_ledger) == before
    assert sorted(path.name for path in released_ledger.parent.iterdir()) == sorted(
        ["ledger.db", "ledger.db-wal", "ledger.db-shm", "ledger.db.claim", occupied.name]
    )


def test_a_v5_backup_failure_asks_for_little_more_than_the_database_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The v5 step changes the ledger in place, so it needs little beyond its
    # backup; only the 0.1.0 rebuild needs about three times the size.
    moment = datetime(2026, 12, 19, 1, 2, 3, 456789, tzinfo=timezone.utc)

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment

    ledger, _history = copy_v5_pair(tmp_path / "data")
    monkeypatch.setattr(migration, "datetime", FixedClock)
    occupied = ledger.with_name("ledger.db.backup-v5-20261219T010203456789Z")
    occupied.write_bytes(b"someone else's file")
    before = _bytes(ledger)
    with acquire_database_claim(ledger, exclusive=True) as claim:
        with pytest.raises(DatabaseBackupFailed) as raised:
            migrate_database(ledger, history=False, claim=claim)
    assert type(raised.value.__cause__) is FileExistsError
    assert raised.value.facts == DatabaseFacts("ledger", cause=DatabaseCause.UPDATE_UNWRITTEN)
    assert "a little more than the database's size beside it" in cli_error(raised.value)
    assert occupied.read_bytes() == b"someone else's file"
    assert _bytes(ledger) == before


def test_backup_temporary_never_reuses_or_removes_an_existing_file(
    released_ledger: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(migration.secrets, "token_hex", lambda size: "0" * (size * 2))
    occupied = released_ledger.with_name("ledger.db.migration-0000000000000000.tmp")
    occupied.write_bytes(b"someone else's file")
    before = _bytes(released_ledger)
    with acquire_database_claim(released_ledger, exclusive=True) as claim:
        with pytest.raises(DatabaseBackupFailed) as raised:
            migrate_database(released_ledger, history=False, claim=claim)
    assert type(raised.value.__cause__) is FileExistsError
    assert "changed nothing" in str(raised.value)
    assert occupied.read_bytes() == b"someone else's file"
    assert _bytes(released_ledger) == before
    assert not list(released_ledger.parent.glob("*.backup-*"))


@pytest.mark.parametrize("mode", ("open", "reader", "read-transaction", "writer"))
def test_open_main_handles_refuse_migration_until_their_process_dies(
    released_ledger: Path, mode: str,
) -> None:
    child = Child(_HOLD_SQLITE, str(released_ledger), mode)
    try:
        assert child.read() == "held"
        before = _bytes(released_ledger)
        with acquire_database_claim(released_ledger, exclusive=True) as claim:
            with pytest.raises(DatabaseInUse, match="open in another NamiSync process"):
                migrate_database(released_ledger, history=False, claim=claim)
        assert _bytes(released_ledger) == before
        assert not list(released_ledger.parent.glob("*.backup-*"))
    finally:
        child.kill()
    assert _eventually(lambda: _migrate_ledger(released_ledger)).backup is not None


def test_desktop_style_pin_refuses_migration_though_sqlite_could_open(
    released_ledger: Path,
) -> None:
    child = Child(_PIN_LIKE_DESKTOP, str(released_ledger))
    try:
        assert child.read() == "held"
        # The pin shares read and write, so SQLite alone would not notice it.
        assert run_child(_TRY_READ, str(released_ledger)) == "read"
        before = _bytes(released_ledger)
        with acquire_database_claim(released_ledger, exclusive=True) as claim:
            with pytest.raises(DatabaseInUse):
                migrate_database(released_ledger, history=False, claim=claim)
        assert _bytes(released_ledger) == before
    finally:
        child.kill()
    assert _eventually(lambda: _migrate_ledger(released_ledger)).backup is not None


@pytest.mark.parametrize("mode", ("reader", "read-transaction", "writer"))
def test_exclusive_lock_is_refused_under_another_connection_and_then_shuts_others_out(
    released_ledger: Path, mode: str,
) -> None:
    # The second gate, for a process that opened the database after the
    # delete-access probe: SQLite's exclusive lock.
    child = Child(_HOLD_SQLITE, str(released_ledger), mode)
    try:
        assert child.read() == "held"
        with pytest.raises(DatabaseInUse):
            migration._open_exclusive(released_ledger)
    finally:
        child.kill()
    connection = _eventually(lambda: migration._open_exclusive(released_ledger))
    try:
        assert run_child(_TRY_READ, str(released_ledger)).startswith("refused database is locked")
        assert run_child(_TRY_WRITE, str(released_ledger)).startswith("refused database is locked")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("PRAGMA user_version = 3")
        connection.execute("COMMIT")
        assert run_child(_TRY_READ, str(released_ledger)).startswith("refused database is locked")
        backup = sqlite3.connect(":memory:")
        connection.backup(backup)
        assert backup.execute("SELECT count(*) FROM locations").fetchone()[0] == 5
        backup.close()
    finally:
        connection.close()
    assert run_child(_TRY_READ, str(released_ledger)) == "read"


def test_migrating_a_current_database_is_a_no_op(tmp_path: Path) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    before = (_bytes(ledger), _bytes(history))
    with hold_maintenance_claims(ledger, history) as claims:
        ledger_result = migrate_database(ledger, history=False, claim=claims.ledger)
        history_result = migrate_database(
            history, history=True, claim=claims.history,
            ledger_instance_id=ledger_result.ledger_instance_id,
        )
    assert ledger_result.backup is None and history_result.backup is None
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro&immutable=1", uri=True)) as connection:
        assert ledger_result.ledger_instance_id == connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
        ).fetchone()[0]
    assert (_bytes(ledger), _bytes(history)) == before


@pytest.mark.parametrize("history", (False, True), ids=("ledger", "history"))
def test_copy_lists_equal_the_released_catalog_columns(tmp_path: Path, history: bool) -> None:
    # Derived from the fixture's own catalog, never from the step: a column
    # missing from a copy list would otherwise be dropped silently.
    catalog = released_columns(tmp_path / "catalog", history=history)
    step = MIGRATION_STEPS[("history", 8) if history else ("ledger", 4)]
    assert dict(step.tables) == catalog
    assert [table for table, _ in step.tables] == list(catalog)


_SEEN = "2026-11-24T18:00:00.000000Z"
_LATER = "2026-11-24T19:00:00.000000Z"


def _add_fold_rows(main: Path) -> dict[str, int]:
    """Add rows keyed as v0.1.0 did (Python ``upper()``) to a released ledger copy.

    Location ``iota`` and ``capital`` name one NTFS directory; ``iota`` was
    seen earlier, so it goes with its mapping, run, operations, inventory and
    correspondence. In location ``names`` four pairs land on one key each.
    """

    with closing(sqlite3.connect(main)) as connection, connection:
        def insert(sql: str, *values) -> int:
            return connection.execute(sql + " RETURNING id", values).fetchone()[0]

        def location(path: str, key: str, seen: str) -> int:
            return insert(
                "INSERT INTO locations(volume_id, volume_relative_path, "
                "volume_relative_path_key, created_at, last_seen_at) VALUES (1, ?, ?, ?, ?)",
                path, key, _SEEN, seen,
            )

        def row(location_id: int, path: str, key: str, presence: str, seen: str | None) -> int:
            return insert(
                "INSERT INTO inventory(location_id, rel_path, rel_path_key, entry_kind, "
                "presence, scope_token, last_observed_at) VALUES (?, ?, ?, 'file', ?, 's', ?)",
                location_id, path, key, presence, seen,
            )

        def mapping(source: int, target: int) -> int:
            return insert(
                "INSERT INTO mappings(source_location_id, target_location_id, created_at) "
                "VALUES (?, ?, ?)", source, target, _SEEN,
            )

        def correspondence(mapping_id: int, source: int, target: int, token: str) -> None:
            connection.execute(
                "INSERT INTO mapping_correspondence(mapping_id, source_inventory_id, "
                "target_inventory_id, source_identity_volume_serial, "
                "source_identity_file_index, last_seen_at, run_token, op_token) "
                "VALUES (?, ?, ?, 'AC4C5542', '7', ?, ?, 'op')",
                (mapping_id, source, target, _SEEN, token),
            )

        ids = {
            "iota": location("ᾳroot", "ᾳROOT", _SEEN),
            "capital": location("ᾼroot", "ᾼROOT", _LATER),
            "dotless": location("ız", "IZ", _SEEN),
            "target": location("fold-target", "FOLD-TARGET", _SEEN),
            "names": location("fold-names", "FOLD-NAMES", _SEEN),
        }
        ids["iota-row"] = row(ids["iota"], "a.txt", "A.TXT", "present", _SEEN)
        ids["target-row"] = row(ids["target"], "a.txt", "A.TXT", "present", _SEEN)
        ids["iota-mapping"] = mapping(ids["iota"], ids["target"])
        correspondence(ids["iota-mapping"], ids["iota-row"], ids["target-row"], "iota-run")
        ids["iota-run"] = insert(
            "INSERT INTO runs(run_token, activity_kind, host_id, mapping_id, "
            "source_location_id, target_location_id, started_at, start_payload_hash) "
            "VALUES ('iota-run', 'sync', 1, ?, ?, ?, ?, zeroblob(32))",
            ids["iota-mapping"], ids["iota"], ids["target"], _SEEN,
        )
        insert(
            "INSERT INTO operations(run_id, op_token, kind, target_rel_path, outcome, "
            "recorded_at, payload_hash) VALUES (?, 'op', 'copy', 'a.txt', 'succeeded', ?, "
            "zeroblob(32))", ids["iota-run"], _SEEN,
        )
        names = ids["names"]
        # Present beats missing, though the missing row holds the key already.
        ids["present"] = row(names, "ᾳ.txt", "ᾳ.TXT", "present", _SEEN)
        ids["missing"] = row(names, "ᾼ.txt", "ᾼ.TXT", "missing", _LATER)
        # Neither present: the more recently observed stays.
        ids["older"] = row(names, "ῃ.txt", "ῃ.TXT", "missing", _SEEN)
        ids["newer"] = row(names, "ῌ.txt", "ῌ.TXT", "missing", _LATER)
        # Both present and observed together: the lower id stays.
        ids["first"] = row(names, "ῳ.txt", "ῳ.TXT", "present", _SEEN)
        ids["second"] = row(names, "ῼ.txt", "ῼ.TXT", "present", _SEEN)
        # Never observed at all loses to an observed row.
        ids["observed"] = row(names, "ᾀ.txt", "ᾀ.TXT", "missing", _SEEN)
        ids["unobserved"] = row(names, "ᾈ.txt", "ᾈ.TXT", "missing", None)
        # Keys that only change.
        ids["dotless-row"] = row(names, "ız", "IZ", "present", _SEEN)
        ids["micro"] = row(names, "5µm.txt", "5ΜM.TXT", "present", _SEEN)
        ids["ascii"] = row(names, "plain.txt", "PLAIN.TXT", "present", _SEEN)
        # The dropped row's correspondence goes with it.
        ids["names-mapping"] = mapping(names, ids["target"])
        correspondence(ids["names-mapping"], ids["missing"], ids["target-row"], "names-run")
    return ids


def test_released_path_keys_are_rebuilt_with_the_ntfs_fold(tmp_path: Path) -> None:
    main = copy_released_role(tmp_path / "data", history=False)
    fixture = carried_rows(main, tmp_path / "fixture", history=False)
    ids = _add_fold_rows(main)
    prepared = carried_rows(main, tmp_path / "prepared", history=False)

    result = _migrate_ledger(main)

    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        locations = dict(connection.execute(
            "SELECT id, volume_relative_path_key FROM locations WHERE id >= ?", (ids["iota"],),
        ))
        keys = dict(connection.execute(
            "SELECT id, rel_path_key FROM inventory WHERE location_id = ?", (ids["names"],),
        ))
        surviving = {
            table: {row[0] for row in connection.execute(f"SELECT id FROM {table}")}
            for table in ("mappings", "runs", "inventory")
        }
        correspondence = connection.execute(
            "SELECT mapping_id, source_inventory_id FROM mapping_correspondence "
            "WHERE mapping_id >= ?", (ids["iota-mapping"],),
        ).fetchall()
        operations = connection.execute(
            "SELECT count(*) FROM operations WHERE run_id = ?", (ids["iota-run"],),
        ).fetchone()[0]
        metadata = dict(connection.execute("SELECT key, value FROM schema_metadata"))
    assert metadata["format.path-key"] == "2"
    # The later-seen location keeps the shared key; the other went with its
    # mapping, run, operations, inventory and correspondence.
    assert locations == {
        ids["capital"]: "ᾼROOT",
        ids["dotless"]: "ıZ",
        ids["target"]: "FOLD-TARGET",
        ids["names"]: "FOLD-NAMES",
    }
    assert ids["iota-mapping"] not in surviving["mappings"]
    assert ids["iota-run"] not in surviving["runs"] and operations == 0
    assert ids["iota-row"] not in surviving["inventory"]
    assert ids["target-row"] in surviving["inventory"]
    assert keys == {
        ids["present"]: "ᾼ.TXT",
        ids["newer"]: "ῌ.TXT",
        ids["first"]: "ῼ.TXT",
        ids["observed"]: "ᾈ.TXT",
        ids["dotless-row"]: "ıZ",
        ids["micro"]: "5µM.TXT",
        ids["ascii"]: "PLAIN.TXT",
    }
    # The dropped row's correspondence went with it.
    assert correspondence == []
    # Every released row is kept unchanged; the backup holds every dropped row.
    after = carried_rows(main, tmp_path / "after", history=False)
    for table, rows in fixture.items():
        assert set(rows) <= set(after[table]), table
    assert result.backup is not None
    assert carried_rows(result.backup, tmp_path / "backup", history=False) == prepared
    assert _classify_cold(main, history=False) == "current"


def test_rekeyed_rows_satisfy_the_current_reader(tmp_path: Path) -> None:
    main = copy_released_role(tmp_path / "data", history=False)
    ids = _add_fold_rows(main)
    _migrate_ledger(main)
    with LedgerRepository(main) as repository:
        assert len(repository.get_inventory(ids["names"])) == 7
        # Looked up by today's fold: ᾼ finds the ᾳ row; Iz no longer finds ız.
        found = repository.get_inventory(ids["names"], ["ᾼ.txt", "ız", "Iz"])
    assert {(row.rel_path, row.rel_path_key) for row in found} == {
        ("ᾳ.txt", "ᾼ.TXT"), ("ız", "ıZ"),
    }


@pytest.mark.parametrize(("table", "victim"), (
    ("inventory", "ascii"), ("locations", "dotless"), ("mappings", "names-mapping"),
))
def test_a_transform_removing_a_row_without_a_collision_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, table: str, victim: str,
) -> None:
    # Fault control: the counts a rebuild may keep come from the source rows,
    # not from the transform, so one more removal of a row with no collision
    # and no dependents rolls back, though keys, integrity and foreign keys pass.
    main = copy_released_role(tmp_path / "data", history=False)
    ids = _add_fold_rows(main)
    prepared = carried_rows(main, tmp_path / "prepared", history=False)
    step = MIGRATION_STEPS[("ledger", RELEASED_LEDGER_SCHEMA_VERSION)]

    def remove_one_more(connection, instance_id):
        step.transform(connection, instance_id)
        connection.execute(f"DELETE FROM {table} WHERE id = ?", (ids[victim],))

    monkeypatch.setitem(
        MIGRATION_STEPS, ("ledger", RELEASED_LEDGER_SCHEMA_VERSION),
        dataclasses.replace(step, transform=remove_one_more),
    )
    with acquire_database_claim(main, exclusive=True) as claim:
        with pytest.raises(DatabaseMigrationFailed, match="left unchanged") as raised:
            migrate_database(main, history=False, claim=claim)
    assert "row counts differ" in str(raised.value)
    assert _classify_cold(main, history=False) == "older"
    assert carried_rows(main, tmp_path / "after", history=False) == prepared


def _checkpointed_ledger(tmp_path: Path) -> Path:
    """A released ledger copy whose WAL is folded into its main file."""

    main = copy_released_role(tmp_path / "data", history=False)
    with closing(sqlite3.connect(main)) as connection:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
    return main


def test_foreign_key_violation_in_the_source_refuses_and_keeps_the_old_database(
    released_ledger: Path, tmp_path: Path,
) -> None:
    # Written with foreign keys off, as no released writer could.
    with closing(sqlite3.connect(released_ledger)) as connection:
        with connection:
            connection.execute(
                "INSERT INTO operations(run_id, op_token, kind, target_rel_path, outcome, "
                "recorded_at, payload_hash) VALUES (9999, 'orphan', 'copy', 'x', "
                "'succeeded', '2026-01-01T00:00:00.000000Z', zeroblob(32))"
            )
    assert _classify_cold(released_ledger, history=False) == "older"
    old = carried_rows(released_ledger, tmp_path / "before", history=False)

    with acquire_database_claim(released_ledger, exclusive=True) as claim:
        with pytest.raises(DatabaseDamagedError, match="left it unchanged") as raised:
            migrate_database(released_ledger, history=False, claim=claim)

    # Found on the backup copy, so no backup is published for it (B21 closure).
    assert "(foreign key violations)" in str(raised.value)
    # No backup made by namisync backup can exist for a 0.1.0 ledger.
    assert raised.value.facts == DatabaseFacts("ledger", restorable=False)
    assert not list(released_ledger.parent.glob("*.backup-v*"))
    assert _classify_cold(released_ledger, history=False) == "older"
    assert carried_rows(released_ledger, tmp_path / "after", history=False) == old


def test_backup_that_fails_verification_publishes_and_migrates_nothing(
    tmp_path: Path,
) -> None:
    main = _checkpointed_ledger(tmp_path)
    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        root = connection.execute(
            "SELECT rootpage FROM sqlite_schema WHERE name = 'mappings_active_pair_uq'"
        ).fetchone()[0]
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
    # Drop one entry from the partial index's leaf page: a real corruption
    # that the catalog, the classification and count(*) never read, and
    # that the backup copies page for page.
    data = bytearray(main.read_bytes())
    offset = (root - 1) * page_size
    assert data[offset] == 0x0A
    cells = int.from_bytes(data[offset + 3:offset + 5], "big")
    assert cells >= 1
    data[offset + 3:offset + 5] = (cells - 1).to_bytes(2, "big")
    main.write_bytes(bytes(data))
    with closing(sqlite3.connect(main.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
    assert _classify_cold(main, history=False) == "older"
    before = _bytes(main)

    with acquire_database_claim(main, exclusive=True) as claim:
        with pytest.raises(DatabaseDamagedError) as raised:
            migrate_database(main, history=False, claim=claim)

    # Damage guidance: the backup is a page copy, so space or access advice
    # cannot help, and nothing directs the user to discard the files; the
    # damaged direction leads to check and restore.
    text = str(raised.value)
    assert text == (
        f"The ledger database {main} is damaged (its backup copy failed SQLite's "
        "integrity check), so NamiSync could not update it and left it unchanged."
    )
    assert raised.value.facts == DatabaseFacts("ledger", restorable=False)
    assert not re.search(r"free space|three times|write access|delete|archive|reset", text, re.I)
    assert _bytes(main) == before
    assert _classify_cold(main, history=False) == "older"
    assert not list(main.parent.glob("*.backup-*"))
    assert not list(main.parent.glob("*.tmp*"))


@pytest.mark.parametrize("version", ("v4", "v5"))
def test_table_damage_the_cold_classification_never_reads_refuses_as_damaged(
    tmp_path: Path, version: str,
) -> None:
    # B21 closure: SQLite's own corrupt error from reading the tables, before
    # any backup, was an access failure; it is the damaged direction now.
    copy = copy_released_pair if version == "v4" else copy_v5_pair
    main, _history = copy(tmp_path / "data")
    damage_table_pages(main)
    assert _classify_cold(main, history=False) == "older"
    before = _bytes(main)

    with acquire_database_claim(main, exclusive=True) as claim:
        with pytest.raises(DatabaseDamagedError) as raised:
            migrate_database(main, history=False, claim=claim)

    assert str(raised.value) == (
        f"The ledger database {main} is damaged (DatabaseError: database disk image is "
        "malformed), so NamiSync could not update it and left it unchanged."
    )
    assert raised.value.facts == DatabaseFacts("ledger", restorable=version != "v4")
    # Its contents are as they were; the exclusive open may leave an empty -wal.
    assert _bytes(main) == {**before, "-wal": _bytes(main)["-wal"]}
    assert _bytes(main)["-wal"] in (None, b"")
    assert not list(main.parent.glob("*.backup-v*"))
    assert not list(main.parent.glob("*.tmp*"))


def test_a_source_with_dangling_references_refuses_as_damaged_before_any_backup(
    tmp_path: Path,
) -> None:
    # Checked on the backup copy, so no backup is published per attempt and
    # the update never runs only to fail its own foreign key check.
    main, _history = copy_v5_pair(tmp_path / "data")
    with closing(sqlite3.connect(main)) as connection:
        with connection:
            connection.execute(
                "UPDATE operations SET run_id = 999 WHERE id = (SELECT min(id) FROM operations)"
            )
    before = _bytes(main)

    with acquire_database_claim(main, exclusive=True) as claim:
        with pytest.raises(DatabaseDamagedError) as raised:
            migrate_database(main, history=False, claim=claim)

    assert str(raised.value) == (
        f"The ledger database {main} is damaged (some of its rows refer to rows that "
        "are not there (foreign key violations)), so NamiSync could not update it and "
        "left it unchanged."
    )
    assert raised.value.facts == DatabaseFacts("ledger")
    assert _bytes(main) == {**before, "-wal": _bytes(main)["-wal"]}
    assert _bytes(main)["-wal"] in (None, b"")
    assert not list(main.parent.glob("*.backup-v*"))
    assert not list(main.parent.glob("*.tmp*"))


@pytest.mark.parametrize("history", (False, True), ids=("ledger", "history"))
def test_released_version_with_a_role_row_is_not_older_and_supported(
    tmp_path: Path, history: bool,
) -> None:
    main = copy_released_role(tmp_path / "data", history=history)
    with closing(sqlite3.connect(main)) as connection:
        with connection:
            connection.execute(
                "INSERT INTO schema_metadata(key, value) VALUES ('role', ?)",
                ("history" if history else "ledger",),
            )
    before = _bytes(main)
    with pytest.raises(SchemaResetRequired, match="schema version (4|8)"):
        probe_database_file_contract(main, history=history)
    assert _bytes(main) == before


@pytest.mark.parametrize("released", (True, False), ids=("released", "current"))
def test_swapped_paths_are_refused_as_swapped_without_reset_or_newer(
    tmp_path: Path, released: bool,
) -> None:
    if released:
        ledger, history = copy_released_pair(tmp_path / "data")
    else:
        ledger = initialize_ledger(tmp_path / "data" / "ledger.db")
        history = initialize_history(tmp_path / "data" / "history.db")
    before = (_bytes(ledger), _bytes(history))
    for path, expected_history in ((ledger, True), (history, False)):
        with pytest.raises(DatabaseRoleMismatch) as raised:
            probe_database_file_contract(path, history=expected_history)
        text = str(raised.value).lower()
        assert "look swapped" in text and "--" not in text
        assert raised.value.facts == DatabaseFacts(
            "history" if expected_history else "ledger", cause=DatabaseCause.SWAPPED,
        )
        assert not re.search(r"newer|delete|archive|reset", text)
    assert (_bytes(ledger), _bytes(history)) == before


def test_a_failed_commit_is_reported_as_unconfirmed(
    released_ledger: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_commit(connection):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(migration, "_commit", fail_commit)
    with acquire_database_claim(released_ledger, exclusive=True) as claim:
        with pytest.raises(DatabaseMigrationFailed) as raised:
            migrate_database(released_ledger, history=False, claim=claim)
    text = str(raised.value)
    assert "could not be confirmed" in text
    assert "checks the databases again at the next start" in text
    assert "left unchanged" not in text and str(raised.value.backup) in text


@pytest.mark.parametrize("history", (False, True), ids=("ledger", "history"))
def test_role_less_database_above_current_is_unsupported_not_newer(
    tmp_path: Path, history: bool,
) -> None:
    # Only a database whose role row names this role can be from a newer NamiSync.
    main = copy_released_role(tmp_path / "data", history=history)
    newer = (HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION) + 1
    with closing(sqlite3.connect(main)) as connection:
        with connection:
            connection.execute(
                "UPDATE schema_metadata SET value = ? WHERE key = 'schema_version'", (str(newer),),
            )
    with pytest.raises(SchemaResetRequired, match=f"schema version {newer}") as raised:
        probe_database_file_contract(main, history=history)
    assert type(raised.value) is SchemaResetRequired
    assert "newer" not in str(raised.value).lower()
