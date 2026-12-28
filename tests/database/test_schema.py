from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import os
import sqlite3
from pathlib import Path
from threading import Barrier

import pytest

import namisync.db.history as history_module
import namisync.db.repositories as repositories_module
import namisync.db.schema as schema_module
from namisync.core.pathing import to_extended_length_path
from namisync.db.connections import (
    DatabaseLocationError,
    connect_history_reader,
    connect_history_writer,
    connect_ledger_reader,
    connect_ledger_writer,
    validate_database_path,
)
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.history import HistoryRepository
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import (
    HISTORY_FORMATS,
    HISTORY_NOTE_CHARACTERS,
    HISTORY_SCHEMA_VERSION,
    LEDGER_FORMATS,
    LEDGER_SCHEMA_VERSION,
    RELEASED_HISTORY_CONTRACT_ID,
    RELEASED_HISTORY_SCHEMA_VERSION,
    RELEASED_LEDGER_CONTRACT_ID,
    RELEASED_LEDGER_SCHEMA_VERSION,
    SchemaResetRequired,
    initialize_history,
    initialize_ledger,
    reset_databases,
)
from namisync.core.formats import FORMAT_VERSIONS

from _db_fixtures import NOW, seed_history_run
from _place_aliases import ALIAS_KINDS, REFUSED_SPELLINGS, PlaceAliases


def _pragma(connection: sqlite3.Connection, name: str):
    return connection.execute(f"PRAGMA {name}").fetchone()[0]


@contextmanager
def _schema_connection(history: bool):
    script = schema_module._schema_script(history)
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript(script)
        yield connection


@pytest.mark.parametrize("history", (False, True))
def test_owner_accepts_both_spellings_only_for_its_own_role_and_path(
    tmp_path: Path, history: bool,
) -> None:
    main = (initialize_history if history else initialize_ledger)(tmp_path / "main.db")
    extended = to_extended_length_path(str(main))
    with closing(DatabaseConnectionOwner(extended, history=history)) as owner:
        assert owner.path == main
        with closing(owner.open_writer(main)), closing(owner.open_reader(extended)):
            with pytest.raises(ValueError, match="path and role"):
                owner.require_role(main, history=not history)
            with pytest.raises(ValueError, match="path and role"):
                owner.open_writer(tmp_path / "other.db")
        assert not (tmp_path / "other.db").exists()


def test_current_schema_versions_and_released_source_markers_are_pinned() -> None:
    assert (
        LEDGER_SCHEMA_VERSION,
        HISTORY_SCHEMA_VERSION,
        RELEASED_LEDGER_SCHEMA_VERSION,
        RELEASED_HISTORY_SCHEMA_VERSION,
        RELEASED_LEDGER_CONTRACT_ID,
        RELEASED_HISTORY_CONTRACT_ID,
    ) == (
        7,
        12,
        4,
        8,
        "m1-ledger-v4-event-v5-evidence-v2",
        "m1-history-v8-event-v5-recording-v1",
    )


def test_ledger_connections_enforce_safety_pragmas_and_readonly(tmp_path: Path) -> None:
    path = tmp_path / "ledger.db"
    initialize_ledger(path, busy_timeout_ms=2_750)

    writer = connect_ledger_writer(path, busy_timeout_ms=2_750)
    reader = connect_ledger_reader(path, busy_timeout_ms=2_750)
    try:
        assert _pragma(writer, "foreign_keys") == 1
        assert _pragma(writer, "journal_mode") == "wal"
        assert _pragma(writer, "busy_timeout") == 2_750
        assert _pragma(reader, "foreign_keys") == 1
        assert _pragma(reader, "journal_mode") == "wal"
        assert _pragma(reader, "busy_timeout") == 2_750
        assert _pragma(reader, "query_only") == 1
        with pytest.raises(sqlite3.OperationalError):
            reader.execute("INSERT INTO hosts(host_key, display_name, first_seen_at, last_seen_at) VALUES ('x', 'x', '2026-01-01T00:00:00.000000Z', '2026-01-01T00:00:00.000000Z')")
    finally:
        reader.close()
        writer.close()


def test_history_connections_enforce_wal_foreign_keys_and_readonly(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.db"
    initialize_history(path, busy_timeout_ms=2_750)

    writer = connect_history_writer(path, busy_timeout_ms=2_750)
    reader = connect_history_reader(path, busy_timeout_ms=2_750)
    try:
        assert _pragma(writer, "foreign_keys") == 1
        assert _pragma(writer, "journal_mode") == "wal"
        assert _pragma(writer, "busy_timeout") == 2_750
        assert _pragma(writer, "recursive_triggers") == 1
        assert _pragma(reader, "foreign_keys") == 1
        assert _pragma(reader, "journal_mode") == "wal"
        assert _pragma(reader, "query_only") == 1
        with pytest.raises(sqlite3.OperationalError):
            reader.execute("DELETE FROM history_runs")
    finally:
        reader.close()
        writer.close()


def test_a_desktop_family_needs_a_recorded_run_and_is_unique_per_run(tmp_path: Path) -> None:
    path = initialize_history(tmp_path / "history.db")
    seed_history_run(path, "seeded", ledger_instance_id=None, created_at=NOW, started_at=NOW)
    insert = "INSERT INTO history_desktop_runs(run_id, family) VALUES (?, ?)"
    with closing(connect_history_writer(path)) as connection:
        run_id, = connection.execute("SELECT id FROM history_runs").fetchone()
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint"):
            connection.execute(insert, (run_id + 1, "first"))
        with pytest.raises(sqlite3.IntegrityError, match="NOT NULL constraint"):
            connection.execute(insert, (run_id, None))
        connection.execute(insert, (run_id, "first"))
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint"):
            connection.execute(insert, (run_id, "second"))


def test_history_notes_are_bounded_and_name_a_recorded_run(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    initialize_history(path)
    seed_history_run(path, "seeded", ledger_instance_id=None, created_at=NOW, started_at=NOW)
    insert = "INSERT INTO history_notes(run_token, note) VALUES (?, ?)"
    astral = "\U0001f600"

    assert HISTORY_NOTE_CHARACTERS == 256
    with closing(connect_history_writer(path)) as connection:
        # The bound counts code points: 256 astral ones are 512 UTF-16 units.
        for note in ("", "x" * 257, astral * 257):
            with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint"):
                connection.execute(insert, ("seeded", note))
        with pytest.raises(sqlite3.IntegrityError, match="NOT NULL constraint"):
            connection.execute(insert, ("seeded", None))
        # Product connections enforce foreign keys, so no note outlives no run.
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint"):
            connection.execute(insert, ("unrecorded", "note"))
        for note in ("x", "x" * 256, astral * 256):
            connection.execute(insert, ("seeded", note))
            with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint"):
                connection.execute(insert, ("seeded", "a second note"))
            assert [tuple(row) for row in connection.execute("SELECT * FROM history_notes")] == [
                ("seeded", note),
            ]
            connection.execute("DELETE FROM history_notes")


def test_fresh_ledger_contains_schema_freeze_bones(tmp_path: Path) -> None:
    path = tmp_path / "ledger.db"
    initialize_ledger(path)

    connection = connect_ledger_reader(path)
    try:
        version = connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
        ).fetchone()[0]
        assert int(version) == LEDGER_SCHEMA_VERSION
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {
            "hosts",
            "volumes",
            "locations",
            "mappings",
            "inventory",
            "mapping_correspondence",
            "runs",
            "operations",
            "recording_commands",
            "annotations",
        } <= tables

        inventory_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(inventory)")
        }
        assert {
            "file_identity_volume_serial",
            "file_identity_file_index",
            "hardlink_group",
            "content_algorithm",
            "content_digest",
            "content_size",
            "hash_provenance",
            "content_observed_at",
            "attested_size",
            "attested_mtime_ns",
            "attested_file_identity_volume_serial",
            "attested_file_identity_file_index",
            "last_verified_at",
            "verification_invalidated_at",
            "verification_invalidated_reason",
            "missing_since",
            "acknowledged_at",
            "reappeared_at",
            "unsupported_reason",
        } <= inventory_columns
    finally:
        connection.close()


def test_inventory_verification_invalidation_constraints_are_enforced(
    tmp_path: Path,
) -> None:
    path = tmp_path / "ledger.db"
    initialize_ledger(path)
    connection = connect_ledger_writer(path)
    now = "2026-01-01T00:00:00.000000Z"
    try:
        with connection:
            host_id = connection.execute(
                "INSERT INTO hosts(host_key, display_name, first_seen_at, last_seen_at) "
                "VALUES ('host', 'host', ?, ?) RETURNING id",
                (now, now),
            ).fetchone()[0]
            volume_id = connection.execute(
                "INSERT INTO volumes(serial, fs_type, first_seen_at, last_seen_at) "
                "VALUES ('serial', 'NTFS', ?, ?) RETURNING id",
                (now, now),
            ).fetchone()[0]
            location_id = connection.execute(
                """INSERT INTO locations(
                       volume_id, volume_relative_path,
                       volume_relative_path_key, created_at, last_seen_at
                   ) VALUES (?, 'root', 'ROOT', ?, ?) RETURNING id""",
                (volume_id, now, now),
            ).fetchone()[0]
            row_id = connection.execute(
                """INSERT INTO inventory(
                       location_id, rel_path, rel_path_key, entry_kind, presence,
                       observed_size, observed_mtime_ns, observed_nlink,
                       observed_attributes, last_observed_at,
                       observation_host_id, scope_token
                   ) VALUES (?, 'a.txt', 'A.TXT', 'file', 'present',
                             1, 1, 1, 0, ?, ?, 'scope')
                   RETURNING id""",
                (location_id, now, host_id),
            ).fetchone()[0]

        invalid_updates = (
            (
                "UPDATE inventory SET verification_invalidated_at = ? WHERE id = ?",
                (now, row_id),
            ),
            (
                """UPDATE inventory
                      SET verification_invalidated_at = ?,
                          verification_invalidated_reason = 'metadata-drift'
                    WHERE id = ?""",
                (now, row_id),
            ),
            (
                "UPDATE inventory SET last_verified_at = ? WHERE id = ?",
                (now, row_id),
            ),
        )
        for statement, parameters in invalid_updates:
            with pytest.raises(sqlite3.IntegrityError):
                with connection:
                    connection.execute(statement, parameters)

        with connection:
            connection.execute(
                """UPDATE inventory SET
                       content_algorithm = 'xxh3_128',
                       content_digest = zeroblob(16), content_size = 1,
                       hash_provenance = 'verify', content_observed_at = ?,
                       attested_kind = 'file', attested_size = 1,
                       attested_mtime_ns = 1, attested_nlink = 1,
                       attested_attributes = 0, last_verified_at = ?
                     WHERE id = ?""",
                (now, now, row_id),
            )

        with pytest.raises(sqlite3.IntegrityError):
            with connection:
                connection.execute(
                    "UPDATE inventory SET observed_size = 2 WHERE id = ?",
                    (row_id,),
                )

        with connection:
            connection.execute(
                """UPDATE inventory
                      SET observed_size = 2,
                          verification_invalidated_at = ?,
                          verification_invalidated_reason = 'metadata-drift'
                    WHERE id = ?""",
                (now, row_id),
            )
        row = connection.execute(
            """SELECT observed_size, verification_invalidated_reason
                 FROM inventory WHERE id = ?""",
            (row_id,),
        ).fetchone()
        assert tuple(row) == (2, "metadata-drift")
    finally:
        connection.close()


def test_schema_rejects_correspondence_rows_from_unrelated_locations(tmp_path: Path) -> None:
    path = tmp_path / "ledger.db"
    initialize_ledger(path)
    connection = connect_ledger_writer(path)
    now = "2026-01-01T00:00:00.000000Z"
    try:
        with connection:
            host_id = connection.execute(
                "INSERT INTO hosts(host_key, display_name, first_seen_at, last_seen_at) VALUES ('host', 'host', ?, ?) RETURNING id",
                (now, now),
            ).fetchone()[0]
            volume_id = connection.execute(
                "INSERT INTO volumes(serial, fs_type, first_seen_at, last_seen_at) VALUES ('serial', 'NTFS', ?, ?) RETURNING id",
                (now, now),
            ).fetchone()[0]
            locations = [
                connection.execute(
                    "INSERT INTO locations(volume_id, volume_relative_path, volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?) RETURNING id",
                    (volume_id, value, value.upper(), now, now),
                ).fetchone()[0]
                for value in ("source", "target", "unrelated")
            ]
            mapping_id = connection.execute(
                "INSERT INTO mappings(source_location_id, target_location_id, created_at) VALUES (?, ?, ?) RETURNING id",
                (locations[0], locations[1], now),
            ).fetchone()[0]
            rows = [
                connection.execute(
                    """INSERT INTO inventory(
                           location_id, rel_path, rel_path_key, entry_kind, presence,
                           observed_size, observed_mtime_ns, observed_nlink,
                           observed_attributes, last_observed_at, observation_host_id,
                           scope_token
                       ) VALUES (?, 'a.txt', 'A.TXT', 'file', 'present', 1, 1, 1, 0, ?, ?, 'scope')
                       RETURNING id""",
                    (location_id, now, host_id),
                ).fetchone()[0]
                for location_id in locations
            ]

        with pytest.raises(sqlite3.IntegrityError, match="correspondence location mismatch"):
            with connection:
                connection.execute(
                    """INSERT INTO mapping_correspondence(
                           mapping_id, source_inventory_id, target_inventory_id,
                           source_identity_volume_serial, source_identity_file_index,
                           last_seen_at, run_token, op_token
                       ) VALUES (?, ?, ?, 'serial', 1, ?, 'run', 'op')""",
                    (mapping_id, rows[0], rows[2], now),
                )
    finally:
        connection.close()


def test_database_path_is_refused_inside_managed_root(tmp_path: Path) -> None:
    managed = tmp_path / "managed"
    managed.mkdir()
    with pytest.raises(DatabaseLocationError):
        validate_database_path(managed / "ledger.db", managed_roots=(managed,))

    outside = tmp_path / "local" / "ledger.db"
    assert validate_database_path(outside, managed_roots=(managed,)) == outside.resolve()


@pytest.mark.skipif(os.name != "nt", reason="Windows path aliases")
@pytest.mark.parametrize("kind", ALIAS_KINDS)
def test_database_placement_refuses_every_alias_of_a_place_inside_a_managed_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    # M2-B16: placement compared spellings, so an admin-share spelling of a
    # path inside a root was admitted and the ledger was created there.
    aliases = PlaceAliases(tmp_path, monkeypatch)
    managed = aliases.home / "managed"
    (managed / "sub").mkdir(parents=True)
    for inside in (managed / "ledger.db", managed / "sub" / "history.db", managed / "new" / "x.db"):
        with pytest.raises(DatabaseLocationError):
            validate_database_path(aliases.spell(kind, inside), managed_roots=(managed,))
        with pytest.raises(DatabaseLocationError):
            validate_database_path(inside, managed_roots=(aliases.spell(kind, managed),))
    neighbour = aliases.home / "managed-x" / "ledger.db"
    assert validate_database_path(
        aliases.spell(kind, neighbour), managed_roots=(managed,),
    ) is not None
    assert sorted(path.name for path in managed.rglob("*")) == ["sub"]


@pytest.mark.skipif(os.name != "nt", reason="Windows path aliases")
@pytest.mark.parametrize("name", sorted(REFUSED_SPELLINGS))
def test_database_placement_still_refuses_spellings_the_lexical_layer_refuses(
    tmp_path: Path, name: str,
) -> None:
    managed = tmp_path / "managed"
    managed.mkdir()
    with pytest.raises(ValueError):
        validate_database_path(
            REFUSED_SPELLINGS[name](str(tmp_path / "ledger.db")), managed_roots=(managed,),
        )


@pytest.mark.skipif(os.name != "nt", reason="Windows extended-length paths")
def test_database_guard_resolves_deep_managed_roots_without_prefix_leak(
    tmp_path: Path,
) -> None:
    managed = tmp_path / ("m" * 90) / ("n" * 90) / ("o" * 90)
    assert len(str(managed)) > 260
    os.makedirs(to_extended_length_path(str(managed)))

    with pytest.raises(DatabaseLocationError):
        validate_database_path(
            managed / "ledger.db", managed_roots=(managed,)
        )

    outside = tmp_path / "local" / "ledger.db"
    resolved = validate_database_path(outside, managed_roots=(managed,))
    assert resolved == outside.resolve()
    assert not str(resolved).startswith("\\\\?\\")


def _seed_schema_version(path: Path, version: int) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "CREATE TABLE schema_metadata "
            "(key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT"
        )
        connection.execute(
            "INSERT INTO schema_metadata(key, value) "
            "VALUES ('schema_version', ?)",
            (str(version),),
        )
        connection.execute("CREATE TABLE legacy_marker (value TEXT) STRICT")
        connection.execute("INSERT INTO legacy_marker(value) VALUES ('preserve')")
        connection.commit()
    finally:
        connection.close()


@pytest.mark.parametrize("version", [1, 2, 3, 4, 5, 6, 7])
def test_superseded_history_versions_are_refused_without_mutation(
    tmp_path: Path, version: int
) -> None:
    path = tmp_path / f"history-v{version}.db"
    _seed_schema_version(path, version)

    with pytest.raises(
        SchemaResetRequired,
        match=f"unsupported history schema version .*history v{HISTORY_SCHEMA_VERSION}",
    ):
        initialize_history(path)

    connection = sqlite3.connect(path)
    try:
        retained_version = int(
            connection.execute(
                "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
            ).fetchone()[0]
        )
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    finally:
        connection.close()

    assert retained_version == version
    assert tables == {"schema_metadata", "legacy_marker"}
    assert not path.with_name(path.name + "-wal").exists()
    assert not path.with_name(path.name + "-shm").exists()
    check = sqlite3.connect(path)
    try:
        assert check.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    finally:
        check.close()


@pytest.mark.parametrize("version", [1, 2, 3])
def test_superseded_ledger_versions_are_refused_without_mutation(
    tmp_path: Path,
    version: int,
) -> None:
    path = tmp_path / f"ledger-v{version}.db"
    _seed_schema_version(path, version)

    with pytest.raises(
        SchemaResetRequired,
        match=f"unsupported ledger schema version .*ledger v7 and history v{HISTORY_SCHEMA_VERSION}",
    ):
        initialize_ledger(path)

    connection = sqlite3.connect(path)
    try:
        retained_version = int(
            connection.execute(
                "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
            ).fetchone()[0]
        )
        marker = connection.execute("SELECT value FROM legacy_marker").fetchone()[0]
    finally:
        connection.close()

    assert retained_version == version
    assert marker == "preserve"
    assert not path.with_name(path.name + "-wal").exists()
    assert not path.with_name(path.name + "-shm").exists()
    check = sqlite3.connect(path)
    try:
        assert check.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    finally:
        check.close()


def test_event_v5_coordinated_reset_recreates_exact_database_epoch(
    tmp_path: Path,
) -> None:
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    _seed_schema_version(ledger, 1)
    _seed_schema_version(history, 2)
    ledger.with_name(ledger.name + "-journal").write_bytes(b"stale-ledger")
    history.with_name(history.name + "-journal").write_bytes(b"stale-history")

    assert reset_databases(ledger, history) == (ledger.resolve(), history.resolve())

    ledger_reader = connect_ledger_reader(ledger)
    history_reader = connect_history_reader(history)
    try:
        ledger_version = int(
            ledger_reader.execute(
                "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
            ).fetchone()[0]
        )
        history_version = int(
            history_reader.execute(
                "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
            ).fetchone()[0]
        )
        ledger_metadata = dict(
            ledger_reader.execute("SELECT key, value FROM schema_metadata")
        )
        history_metadata = dict(
            history_reader.execute("SELECT key, value FROM schema_metadata")
        )
        ledger_tables = {
            row[0]
            for row in ledger_reader.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        history_tables = {
            row[0]
            for row in history_reader.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        run_columns = {
            row[1] for row in history_reader.execute("PRAGMA table_info(history_runs)")
        }
        event_column_rows = tuple(
            history_reader.execute("PRAGMA table_xinfo(history_events)")
        )
        event_columns = {row[1] for row in event_column_rows}
        phase_columns = {
            row[1] for row in history_reader.execute("PRAGMA table_info(history_phases)")
        }
        phase_count = int(
            history_reader.execute("SELECT COUNT(*) FROM history_phases").fetchone()[0]
        )
    finally:
        history_reader.close()
        ledger_reader.close()

    assert ledger_version == LEDGER_SCHEMA_VERSION == 7
    assert history_version == HISTORY_SCHEMA_VERSION
    instance_id = ledger_metadata.pop("instance_id")
    assert len(instance_id) == 32 and not instance_id.strip("0123456789abcdef")
    assert ledger_metadata == {
        "role": "ledger",
        "schema_version": "7",
        **{f"format.{name}": str(FORMAT_VERSIONS[name]) for name in LEDGER_FORMATS},
    }
    assert history_metadata == {
        "role": "history",
        "schema_version": str(HISTORY_SCHEMA_VERSION),
        **{f"format.{name}": str(FORMAT_VERSIONS[name]) for name in HISTORY_FORMATS},
    }
    assert not ledger.with_name(ledger.name + "-journal").exists()
    assert not history.with_name(history.name + "-journal").exists()
    assert {"history_runs", "history_events", "history_phases"} <= history_tables
    assert "history_items" not in history_tables
    assert {
        "created_at",
        "started_at",
        "ended_at",
        "current_state",
        "current_phase",
        "last_committed_seq",
        "item_count",
        "duplicate_item_count",
        "rejected_event_count",
        "last_committed_at",
        "context_hash",
        "event_chain_hash",
        "prefix_projection_hash",
        "terminal_payload_hash",
        "recording_degraded_items",
        "recording_issues_json",
        "omitted_detail_count",
        "review_reason",
        "review_tree_kind",
        "review_population",
        "review_axis",
        "review_row_limit",
        "review_byte_limit",
    } <= run_columns
    assert {
        "event_seq",
        "event_at",
        "schema_version",
        "body_type",
        "event_disposition",
        "envelope_json",
        "payload_hash",
        "receipt_hash",
        "item_identity_hash",
        "item_payload_hash",
        "duplicate_of_seq",
        "rejection_reason",
        "item_order",
        "item_type",
        "phase",
        "item_id",
        "result",
        "recording",
        "recording_reason",
        "recording_detail",
        "detail_omitted_count",
    } <= event_columns
    generated_event_columns = {
        row[1] for row in event_column_rows if int(row[6]) == 3
    }
    assert generated_event_columns == set()
    assert {
        "phase_order",
        "phase",
        "status",
        "items_done",
        "items_total",
        "bytes_done",
        "bytes_total",
        "error",
    } <= phase_columns
    assert phase_count == 0


@pytest.mark.parametrize(
    ("initializer", "version", "name"),
    [
        (initialize_ledger, LEDGER_SCHEMA_VERSION, "ledger"),
        (initialize_history, HISTORY_SCHEMA_VERSION, "history"),
    ],
)
def test_transitional_current_version_without_contract_is_refused_read_only(
    tmp_path: Path, initializer, version: int, name: str
) -> None:
    path = tmp_path / f"{name}-transitional.db"
    _seed_schema_version(path, version)

    with pytest.raises(
        SchemaResetRequired,
        match=f"unsupported {name} schema",
    ):
        initializer(path)

    connection = sqlite3.connect(path)
    try:
        metadata = dict(connection.execute("SELECT key, value FROM schema_metadata"))
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        connection.close()
    assert metadata == {"schema_version": str(version)}
    assert tables == {"schema_metadata", "legacy_marker"}
    assert journal_mode == "delete"
    assert not path.with_name(path.name + "-wal").exists()
    assert not path.with_name(path.name + "-shm").exists()


@pytest.mark.parametrize(
    ("initializer", "version", "name"),
    [
        (initialize_ledger, LEDGER_SCHEMA_VERSION, "ledger"),
        (initialize_history, HISTORY_SCHEMA_VERSION, "history"),
    ],
)
def test_unexpected_metadata_is_refused_without_backfill(
    tmp_path: Path, initializer, version: int, name: str
) -> None:
    path = tmp_path / f"{name}-mismatch.db"
    _seed_schema_version(path, version)
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "INSERT INTO schema_metadata(key, value) VALUES ('contract_id', 'wrong')"
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(SchemaResetRequired, match="schema metadata"):
        initializer(path)

    connection = sqlite3.connect(path)
    try:
        assert connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'contract_id'"
        ).fetchone()[0] == "wrong"
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    finally:
        connection.close()


def test_reopening_complete_contract_is_schema_noop(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    reset_databases(ledger, history)

    before: list[tuple[int, tuple[tuple[object, ...], ...]]] = []
    for path in (ledger, history):
        connection = sqlite3.connect(path)
        try:
            before.append(
                (
                    int(connection.execute("PRAGMA schema_version").fetchone()[0]),
                    tuple(
                        connection.execute(
                            """SELECT type, name, sql FROM sqlite_master
                                WHERE name NOT LIKE 'sqlite_%'
                                ORDER BY type, name"""
                        )
                    ),
                )
            )
        finally:
            connection.close()

    initialize_ledger(ledger)
    initialize_history(history)

    after: list[tuple[int, tuple[tuple[object, ...], ...]]] = []
    for path in (ledger, history):
        connection = sqlite3.connect(path)
        try:
            after.append(
                (
                    int(connection.execute("PRAGMA schema_version").fetchone()[0]),
                    tuple(
                        connection.execute(
                            """SELECT type, name, sql FROM sqlite_master
                                WHERE name NOT LIKE 'sqlite_%'
                                ORDER BY type, name"""
                        )
                    ),
                )
            )
        finally:
            connection.close()
    assert after == before


@pytest.mark.parametrize("history", [False, True], ids=["ledger-v7", f"history-v{HISTORY_SCHEMA_VERSION}"])
@pytest.mark.parametrize("layout", ["fresh", "populated", "relocated"])
def test_exact_schema_topology_accepts_complete_definitions_without_writes(
    history: bool, layout: str,
) -> None:
    script = schema_module._schema_script(history)
    with closing(sqlite3.connect(":memory:")) as connection:
        if layout == "relocated":
            connection.execute("CREATE TABLE padding (value BLOB)")
            connection.execute("INSERT INTO padding VALUES (zeroblob(32768))")
        connection.executescript(script)
        if layout == "populated":
            connection.execute("INSERT INTO schema_metadata VALUES ('fixture', 'preserve')")
        elif layout == "relocated":
            connection.execute("DROP TABLE padding")
        connection.commit()
        before = connection.serialize()
        connection.row_factory = sqlite3.Row
        connection.set_authorizer(
            lambda action, *_: (
                sqlite3.SQLITE_OK
                if action in {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ}
                else sqlite3.SQLITE_DENY
            )
        )
        assert schema_module._validate_schema_topology(connection, history=history) is None
        connection.set_authorizer(None)
        assert connection.serialize() == before
        assert not connection.in_transaction
        if layout == "relocated":
            pages = tuple(connection.execute("SELECT rootpage FROM sqlite_schema"))
            connection.execute("VACUUM")
            assert tuple(connection.execute("SELECT rootpage FROM sqlite_schema")) != pages
            schema_module._validate_schema_topology(connection, history=history)


@pytest.mark.parametrize("history", [False, True], ids=["ledger-v7", f"history-v{HISTORY_SCHEMA_VERSION}"])
def test_exact_schema_topology_is_main_only_and_preserves_caller_transaction(history: bool) -> None:
    with _schema_connection(history) as connection:
        connection.execute("ATTACH DATABASE ':memory:' AS unrelated")
        connection.execute("CREATE TABLE unrelated.untrusted (value TEXT)")
        connection.execute("CREATE TEMP TABLE untrusted (value TEXT)")
        connection.execute("BEGIN")
        connection.execute("INSERT INTO schema_metadata VALUES ('fixture', 'uncommitted')")
        before = connection.serialize()
        schema_module._validate_schema_topology(connection, history=history)
        assert connection.in_transaction
        assert connection.serialize() == before
        connection.rollback()
        assert connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'fixture'"
        ).fetchone() is None


@pytest.mark.parametrize("history", [False, True], ids=["ledger-v7", f"history-v{HISTORY_SCHEMA_VERSION}"])
@pytest.mark.parametrize("shape", [
    "empty", "metadata-table-only", "missing-table", "missing-index", "missing-trigger",
    "missing-autoindex", "poisoned-table", "extra-table", "extra-view",
    "extra-index", "extra-trigger", "sqlite-wildcard-lookalike",
])
def test_exact_schema_topology_refuses_incomplete_or_extra_objects(
    history: bool, shape: str,
) -> None:
    script = schema_module._schema_script(history)
    if shape == "metadata-table-only":
        first_table = "history_runs" if history else "hosts"
        script = script.split(f"CREATE TABLE {first_table}", 1)[0] + "COMMIT;"
    with closing(sqlite3.connect(":memory:")) as connection:
        if shape != "empty":
            connection.executescript(script)
        if shape == "missing-table":
            connection.execute("DROP TABLE " + ("history_phases" if history else "annotations"))
        elif shape in {"missing-index", "missing-trigger"}:
            kind = shape.removeprefix("missing-")
            name = connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = ? AND sql IS NOT NULL LIMIT 1",
                (kind,),
            ).fetchone()[0]
            connection.execute(f'DROP {kind} "{name}"')
        elif shape == "missing-autoindex":
            connection.execute("PRAGMA writable_schema = ON")
            connection.execute(
                "DELETE FROM sqlite_schema WHERE name = 'sqlite_autoindex_schema_metadata_1'"
            )
        elif shape == "poisoned-table":
            connection.execute("ALTER TABLE schema_metadata ADD COLUMN untrusted TEXT")
        elif shape.startswith("extra-") or shape == "sqlite-wildcard-lookalike":
            connection.executescript({
                "extra-table": "CREATE TABLE untrusted (value TEXT)",
                "extra-view": "CREATE VIEW untrusted AS SELECT * FROM schema_metadata",
                "extra-index": "CREATE INDEX untrusted ON schema_metadata(value)",
                "extra-trigger": (
                    "CREATE TRIGGER untrusted AFTER INSERT ON schema_metadata "
                    "BEGIN SELECT 1; END"
                ),
                "sqlite-wildcard-lookalike": "CREATE TABLE sqliteXextra (value TEXT)",
            }[shape])
        connection.commit()
        before = connection.serialize() if shape != "empty" else None
        with pytest.raises(SchemaResetRequired, match="schema topology"):
            schema_module._validate_schema_topology(connection, history=history)
        if before is not None:
            assert connection.serialize() == before


@pytest.mark.parametrize("history", [False, True], ids=["ledger-v7", f"history-v{HISTORY_SCHEMA_VERSION}"])
@pytest.mark.parametrize("change", [
    "type", "nullability", "unique", "default", "strict", "check", "foreign-key",
    "index-expression", "index-order", "index-predicate", "trigger-body", "literal-case",
    "literal-whitespace",
])
def test_exact_schema_topology_refuses_definition_drift(history: bool, change: str) -> None:
    script = schema_module._schema_script(history)
    literal = "finalized history runs are immutable" if history else "correspondence location mismatch"
    before, after = {
        "type": ("value TEXT NOT NULL", "value ANY NOT NULL"),
        "nullability": ("value TEXT NOT NULL", "value TEXT"),
        "unique": (
            ("run_token TEXT NOT NULL UNIQUE", "run_token TEXT NOT NULL")
            if history else ("host_key TEXT NOT NULL UNIQUE", "host_key TEXT NOT NULL")
        ),
        "default": ("DEFAULT 0", "DEFAULT 1"),
        "strict": (") STRICT;", ");"),
        "check": (
            ("last_committed_seq BETWEEN 0 AND 9007199254740991", "last_committed_seq >= 0")
            if history else ("CHECK(source_location_id <> target_location_id)", "CHECK(1)")
        ),
        "foreign-key": (
            ("REFERENCES history_runs(id) ON DELETE CASCADE", "REFERENCES history_runs(id)")
            if history else ("REFERENCES volumes(id)", "REFERENCES volumes(id) ON DELETE CASCADE")
        ),
        "index-expression": (
            ("COALESCE(started_at, created_at)", "COALESCE(created_at, started_at)")
            if history else ("ON volumes(serial)", "ON volumes(lower(serial))")
        ),
        "index-order": (
            ("created_at) DESC, id DESC", "created_at) ASC, id DESC")
            if history else ("ON operations(run_id, id)", "ON operations(id, run_id)")
        ),
        "index-predicate": (
            ("WHERE item_order IS NOT NULL;", "WHERE item_order > 0;")
            if history else ("WHERE deleted_at IS NULL;", "WHERE deleted_at IS NOT NULL;")
        ),
        "trigger-body": (f"RAISE(ABORT, '{literal}')", "RAISE(IGNORE)"),
        "literal-case": (literal, literal.upper()),
        "literal-whitespace": (literal, literal.replace(" ", "  ")),
    }[change]
    assert before in script
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript(script.replace(before, after, 1))
        with pytest.raises(SchemaResetRequired, match="schema topology"):
            schema_module._validate_schema_topology(connection, history=history)


def test_exact_schema_topology_refuses_loss_of_without_rowid() -> None:
    script = schema_module._schema_script(True)
    assert script.count("STRICT, WITHOUT ROWID") == 3
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.executescript(script.replace("STRICT, WITHOUT ROWID", "STRICT", 1))
        with pytest.raises(SchemaResetRequired, match="schema topology"):
            schema_module._validate_schema_topology(connection, history=True)


@pytest.mark.parametrize("history", [False, True], ids=["ledger-v7", f"history-v{HISTORY_SCHEMA_VERSION}"])
@pytest.mark.parametrize("statistics", ["analyze", "stat4"])
def test_exact_schema_topology_allows_only_declared_statistics_tables(
    history: bool, statistics: str,
) -> None:
    with _schema_connection(history) as connection:
        if statistics == "analyze":
            connection.execute("ANALYZE")
            assert connection.execute(
                "SELECT sql FROM sqlite_schema WHERE name = 'sqlite_stat1'"
            ).fetchone() == ("CREATE TABLE sqlite_stat1(tbl,idx,stat)",)
        else:
            # Pin optional STAT4's catalog shape even on builds without STAT4.
            connection.execute("PRAGMA writable_schema = ON")
            connection.execute(
                "INSERT INTO sqlite_schema(type,name,tbl_name,rootpage,sql) VALUES(?,?,?,?,?)",
                ("table", "sqlite_stat4", "sqlite_stat4", 0,
                 "CREATE TABLE sqlite_stat4(tbl,idx,neq,nlt,ndlt,sample)"),
            )
        connection.commit()
        before = connection.serialize()
        schema_module._validate_schema_topology(connection, history=history)
        assert connection.serialize() == before


@pytest.mark.parametrize("history", [False, True], ids=["ledger-v7", f"history-v{HISTORY_SCHEMA_VERSION}"])
@pytest.mark.parametrize("poison", [
    "type", "owner", "definition", "duplicate", "undeclared-table", "index", "trigger",
])
def test_exact_schema_topology_refuses_statistics_spoofing(history: bool, poison: str) -> None:
    with _schema_connection(history) as connection:
        connection.execute("ANALYZE")
        row = connection.execute(
            "SELECT type,name,tbl_name,rootpage,sql FROM sqlite_schema WHERE name = 'sqlite_stat1'"
        ).fetchone()
        connection.execute("PRAGMA writable_schema = ON")
        if poison in {"type", "owner", "definition"}:
            column, value = {
                "type": ("type", "view"),
                "owner": ("tbl_name", "schema_metadata"),
                "definition": ("sql", "CREATE TABLE sqlite_stat1(tbl,idx,stat,untrusted)"),
            }[poison]
            connection.execute(
                f"UPDATE sqlite_schema SET {column} = ? WHERE name = 'sqlite_stat1'", (value,)
            )
        else:
            added = {
                "duplicate": row,
                "undeclared-table": (
                    "table", "sqlite_stat3", "sqlite_stat3", 0,
                    "CREATE TABLE sqlite_stat3(tbl,idx,neq,nlt,ndlt,sample)",
                ),
                "index": ("index", "untrusted", "sqlite_stat1", 0,
                          "CREATE INDEX untrusted ON sqlite_stat1(tbl)"),
                "trigger": ("trigger", "untrusted", "sqlite_stat1", 0,
                            "CREATE TRIGGER untrusted AFTER INSERT ON sqlite_stat1 BEGIN SELECT 1; END"),
            }[poison]
            connection.execute(
                "INSERT INTO sqlite_schema(type,name,tbl_name,rootpage,sql) VALUES(?,?,?,?,?)", added,
            )
        connection.commit()
        before = connection.serialize()
        with pytest.raises(SchemaResetRequired, match="schema topology"):
            schema_module._validate_schema_topology(connection, history=history)
        assert connection.serialize() == before


@pytest.mark.parametrize("history", [False, True], ids=["ledger-v7", f"history-v{HISTORY_SCHEMA_VERSION}"])
def test_exact_schema_topology_does_not_replace_marker_value_validation(history: bool) -> None:
    validate = (
        schema_module.validate_history_reader_contract
        if history else schema_module.validate_ledger_reader_contract
    )
    with _schema_connection(history) as connection:
        assert connection.execute(
            "UPDATE schema_metadata SET value = 'wrong' WHERE key = 'format.numeric'"
        ).rowcount == 1
        schema_module._validate_schema_topology(connection, history=history)
        with pytest.raises(SchemaResetRequired, match=r"schema metadata \(format.numeric\)"):
            validate(connection)


def test_concurrent_first_admissions_build_and_close_one_reference_per_role(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    connect = sqlite3.connect
    references = []

    def tracked(path, *args, **kwargs):
        if path != ":memory:":
            return connect(path, *args, **kwargs)
        reference = connect(path, check_same_thread=False)
        references.append(reference)
        return reference

    monkeypatch.setattr(schema_module, "_EXPECTED_TOPOLOGIES", {})
    monkeypatch.setattr(sqlite3, "connect", tracked)
    start = Barrier(4, timeout=10)

    def admit(use_history: bool) -> None:
        start.wait()
        if use_history:
            HistoryRepository(history).close()
        else:
            LedgerRepository(ledger).close()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(admit, [False, True, False, True]))
    assert len(references) == 2
    for reference in references:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            reference.execute("SELECT 1")


@pytest.mark.parametrize("history", [False, True])
def test_warm_reference_rechecks_changed_catalog_and_replaced_metadata(
    tmp_path: Path, history: bool,
) -> None:
    initialize = initialize_history if history else initialize_ledger
    repository = HistoryRepository if history else LedgerRepository
    path = initialize(tmp_path / "current.db")
    repository(path).close()
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("CREATE TABLE extra (value)")
    before = _sqlite_artifact_snapshot(path)
    with pytest.raises(SchemaResetRequired, match="schema topology"):
        repository(path)
    assert _sqlite_artifact_snapshot(path) == before

    replacement = initialize(tmp_path / "replacement.db")
    with closing(sqlite3.connect(replacement)) as connection:
        connection.execute("UPDATE schema_metadata SET value = 'wrong' WHERE key = 'format.numeric'")
        connection.commit()
    replacement.replace(path)
    before = _sqlite_artifact_snapshot(path)
    with pytest.raises(SchemaResetRequired, match="format.numeric"):
        repository(path)
    assert _sqlite_artifact_snapshot(path) == before


def test_exact_schema_topology_is_selected_by_all_admission_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from namisync.db.contracts import probe_database_file_contract
    from namisync.workflows.database_pair import validate_database_pair

    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    validate = schema_module._validate_schema_topology
    observed = []

    def tracked(connection, *, history):
        observed.append(history)
        return validate(connection, history=history)

    monkeypatch.setattr(schema_module, "_validate_schema_topology", tracked)
    with closing(connect_ledger_reader(ledger)) as ledger_reader, closing(
        connect_history_reader(history)
    ) as history_reader:
        for expected, action in (
            ({False}, lambda: initialize_ledger(tmp_path / "fresh-ledger.db")),
            ({True}, lambda: initialize_history(tmp_path / "fresh-history.db")),
            ({False}, lambda: initialize_ledger(ledger)),
            ({True}, lambda: initialize_history(history)),
            ({False}, lambda: schema_module.validate_ledger_reader_contract(ledger_reader)),
            ({True}, lambda: schema_module.validate_history_reader_contract(history_reader)),
            ({False}, lambda: LedgerRepository(ledger).close()),
            ({True}, lambda: HistoryRepository(history).close()),
            ({False}, lambda: probe_database_file_contract(ledger, history=False)),
            ({True}, lambda: probe_database_file_contract(history, history=True)),
            ({False, True}, lambda: validate_database_pair(ledger, history)),
        ):
            observed.clear()
            action()
            assert set(observed) == expected


def _sqlite_artifact_snapshot(path: Path) -> dict[str, bytes | None]:
    return {
        suffix: (
            candidate.read_bytes() if candidate.exists() else None
        )
        for suffix in ("", "-wal", "-shm", "-journal")
        for candidate in (path.with_name(path.name + suffix),)
    }


@pytest.mark.parametrize(
    ("repository_type", "version", "name"),
    [
        (LedgerRepository, LEDGER_SCHEMA_VERSION, "ledger"),
        (HistoryRepository, HISTORY_SCHEMA_VERSION, "history"),
    ],
)
@pytest.mark.parametrize(
    "shape",
    ["old", "markerless", "mismatched", "unversioned", "empty"],
)
def test_read_repositories_refuse_incompatible_contracts_without_mutation(
    tmp_path: Path,
    repository_type,
    version: int,
    name: str,
    shape: str,
) -> None:
    path = tmp_path / f"{name}-{shape}.db"
    if shape == "empty":
        sqlite3.connect(path).close()
    elif shape == "unversioned":
        connection = sqlite3.connect(path)
        try:
            connection.execute("CREATE TABLE legacy_marker (value TEXT)")
            connection.execute(
                "INSERT INTO legacy_marker(value) VALUES ('preserve')"
            )
            connection.commit()
        finally:
            connection.close()
    else:
        _seed_schema_version(
            path,
            version - 1 if shape == "old" else version,
        )
        if shape == "mismatched":
            connection = sqlite3.connect(path)
            try:
                connection.execute(
                    """INSERT INTO schema_metadata(key, value)
                       VALUES ('contract_id', 'wrong')"""
                )
                connection.commit()
            finally:
                connection.close()
    before = _sqlite_artifact_snapshot(path)

    with pytest.raises(
        SchemaResetRequired, match="unsupported (ledger|history) schema"
    ):
        repository_type(path)

    assert _sqlite_artifact_snapshot(path) == before


@pytest.mark.parametrize(
    ("repository_type", "module", "connect_name"),
    [
        (LedgerRepository, repositories_module, "connect_ledger_reader"),
        (HistoryRepository, history_module, "connect_history_reader"),
    ],
)
def test_read_repositories_close_reader_when_contract_validation_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    repository_type,
    module,
    connect_name: str,
) -> None:
    path = tmp_path / f"{repository_type.__name__}.db"
    (initialize_ledger if repository_type is LedgerRepository else initialize_history)(path)
    connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)

    class TrackedReader:
        closed = False

        def execute(self, statement: str, parameters=()):
            return connection.execute(statement, parameters)

        def close(self) -> None:
            self.closed = True
            connection.close()

    reader = TrackedReader()
    monkeypatch.setattr(module, connect_name, lambda *args, **kwargs: reader)

    def refuse_after_open(_connection) -> None:
        raise SchemaResetRequired("injected post-open contract change")

    monkeypatch.setattr(
        module,
        "validate_ledger_reader_contract" if repository_type is LedgerRepository else "validate_history_reader_contract",
        refuse_after_open,
    )

    with pytest.raises(SchemaResetRequired):
        repository_type(path)

    assert reader.closed


@pytest.mark.parametrize("initialize", [initialize_ledger, initialize_history])
def test_existing_database_initializer_still_rejects_negative_busy_timeout(
    tmp_path: Path, initialize,
) -> None:
    path = initialize(tmp_path / "existing.db")
    before = _sqlite_artifact_snapshot(path)

    with pytest.raises(ValueError, match="busy timeout cannot be negative"):
        initialize(path, busy_timeout_ms=-1)

    assert _sqlite_artifact_snapshot(path) == before
