"""Forward migration of an older NamiSync database to the current schema.

One database at a time, under its held exclusive maintenance claim: prove
through the files that no other process has it open, hold SQLite's exclusive
locking mode, publish a verified backup (from ledger v5 on in the maintenance
backup format), then run every step from the database's version to the
current one in one transaction, verified against the current contract before
COMMIT. Any failure rolls back and leaves the old database.

A step transforms; its caller owns policy. ``run_steps`` applies the
registered steps inside a transaction its caller opened and checks each
step's post-conditions. The frozen import of a NamiSync 0.1.0 database
(``ReleasedImport``) rebuilds the schema, may remove rows the new schema
cannot hold, and for the ledger creates the instance id v4 lacks; every later
step (``MigrationStep``) keeps the instance id, lineage, row counts,
``sqlite_sequence`` and History's run stamps.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import partial
import os
from pathlib import Path
import secrets
import sqlite3
from typing import Callable, Mapping

from namisync.core.database_work import DatabaseWorkPhase, DatabaseWorkReporter
from namisync.core.pathing import fold_validated_path, to_extended_length_path

from .claims import DatabaseClaim, DatabaseInUse, require_exclusive_claim
from .connections import sqlite_uri, validate_database_path
from .contracts import DatabaseDamagedError, is_damage
from .schema import (
    HISTORY_SCHEMA_VERSION,
    HISTORY_V10_PRUNING,
    HISTORY_V11_NOTES,
    HISTORY_V12_DESKTOP_RUNS,
    LEDGER_SCHEMA_VERSION,
    LEDGER_V6_INDEXES,
    RELEASED_HISTORY_SCHEMA_VERSION,
    RELEASED_LEDGER_SCHEMA_VERSION,
    DatabaseAdmissionError,
    DatabaseCause,
    DatabaseFacts,
    _FROZEN_VERSIONS,
    _frozen_metadata_rows,
    _frozen_statements,
    _has_topology,
    _refuse_live_backup,
    _validate_reader_contract,
    classify_database,
    has_backup_cut,
    ledger_instance_id as _stored_instance_id,
    new_instance_id,
    record_backup_cut,
)
from .timestamps import encode_utc


_ASIDE_PREFIX = "_migration_old_"
_DELETE = 0x00010000
_FILE_SHARE_READ_WRITE_DELETE = 0x00000007
_OPEN_EXISTING = 3
_ERROR_SHARING_VIOLATION = 32
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


@dataclass(frozen=True, slots=True)
class MigrationContext:
    """What a step's caller decided for this database; steps never decide it."""

    # The ledger instance a NamiSync 0.1.0 History's runs are stamped with, or
    # None to leave them unstamped. Only the frozen History v8 import reads it.
    stamp: str | None = None


@dataclass(frozen=True, slots=True)
class MigrationStep:
    """One schema step after 0.1.0, applied in place by ``run_steps``.

    ``apply`` runs inside its caller's transaction and must leave
    ``schema_version`` at ``target_version``. The runner then requires that it
    kept a ledger's instance id, lineage rows and ``sqlite_sequence``, a
    History's run stamps, and every table's row count, with any new table
    empty; a step that breaks one fails and its caller rolls back.
    """

    role: str
    source_version: int
    target_version: int
    apply: Callable[[sqlite3.Connection, MigrationContext], None]


@dataclass(frozen=True, slots=True)
class ReleasedImport:
    """The frozen import of one NamiSync 0.1.0 database into its first M2 schema.

    It rebuilds the schema from ``statements`` and ``metadata``, copies each
    listed column unchanged, ids included, then runs its own operations and
    checks its own result. It is the only step that may remove rows, and the
    ledger's is the only step that creates an instance id, which v4 lacks.
    """

    role: str
    source_version: int
    target_version: int
    # Each source table with the columns copied unchanged, ids included.
    tables: tuple[tuple[str, tuple[str, ...]], ...]
    # The target version's schema statements and its metadata rows, given the
    # ledger's instance id (None for History).
    statements: tuple[str, ...]
    metadata: Callable[[str | None], tuple[tuple[str, str], ...]]
    # The import's own operations, given the instance id of the ledger the
    # database belongs to: ``transform`` runs after the copy, before the
    # triggers; ``verify`` checks its result before COMMIT.
    transform: Callable[[sqlite3.Connection, str | None], None] | None = None
    verify: Callable[[sqlite3.Connection, str | None], None] | None = None
    # For a transform that removes rows: the count each listed table must then
    # hold, derived from the source rows still set aside, not from what the
    # transform reports. Every other table keeps each source row.
    expected: Callable[[sqlite3.Connection], Mapping[str, int]] | None = None

    def apply(self, connection: sqlite3.Connection, context: MigrationContext) -> None:
        # v4 has no instance id, so its import creates one; a 0.1.0 History's
        # runs take the stamp the caller decided, or none.
        ledger = self.role == "ledger"
        instance_id = new_instance_id() if ledger else context.stamp
        counts = _row_counts(connection, (table for table, _ in self.tables))
        _rename_aside(connection, self)
        _create_tables(connection, self.statements)
        _copy_rows(connection, self)
        if self.transform is not None:
            self.transform(connection, instance_id)
        expected = dict(counts)
        if self.expected is not None:
            expected.update(self.expected(connection))
        _drop_aside(connection, self)
        _create_triggers(connection, self.statements)
        _write_metadata(connection, self.metadata(instance_id if ledger else None))
        # The statements are derived from today's; the target's pinned digest
        # proves they still build exactly the frozen version.
        if not _has_topology(connection, _FROZEN_VERSIONS[(self.role, self.target_version)][0]):
            raise sqlite3.DatabaseError(
                f"{_step_name(self)} did not build the v{self.target_version} schema"
            )
        # The kept counts are proven only together with the foreign key check.
        # It runs here, before the path-key and stamp checks, so a dangling
        # reference is refused for what it is; the caller checks again.
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise sqlite3.DatabaseError("migrated database failed its foreign key check")
        if _row_counts(connection, expected) != expected:
            raise sqlite3.DatabaseError("migrated row counts differ from the source")
        if self.verify is not None:
            self.verify(connection, instance_id)


# v0.1.0 keyed paths with Python's ``upper()``; path-key v2 folds with the NTFS
# table, so every key is rebuilt from its stored spelling. Rows that then share
# a key name one entry on NTFS and cannot both stay. In one location the row
# whose entry is present stays (``presence = 'present'``), then the more
# recently observed, then the lower id; of two locations on one volume the
# more recently seen stays, then the lower id. The other row goes with every
# row that depends on it. The backup published first keeps them all, and a
# collision never refuses the migration.
_MAPPINGS_OF_LOCATION = ":location IN (source_location_id, target_location_id)"
_RUNS_OF_LOCATION = (
    "source_location_id = :location OR target_location_id = :location OR mapping_id IN "
    f"(SELECT id FROM mappings WHERE {_MAPPINGS_OF_LOCATION})"
)
# (table, condition), in deletion order: dependents before what they reference.
_DROP_LOCATION = (
    ("operations", f"run_id IN (SELECT id FROM runs WHERE {_RUNS_OF_LOCATION})"),
    ("runs", _RUNS_OF_LOCATION),
    ("mapping_correspondence", (
        f"mapping_id IN (SELECT id FROM mappings WHERE {_MAPPINGS_OF_LOCATION}) "
        "OR source_inventory_id IN (SELECT id FROM inventory WHERE location_id = :location) "
        "OR target_inventory_id IN (SELECT id FROM inventory WHERE location_id = :location)"
    )),
    ("inventory", "location_id = :location"),
    ("mappings", _MAPPINGS_OF_LOCATION),
    ("locations", "id = :location"),
)
_DROP_INVENTORY_ROW = (
    ("mapping_correspondence", ":row IN (source_inventory_id, target_inventory_id)"),
    ("inventory", "id = :row"),
)
_PATH_KEY_COLUMNS = (
    ("locations", "volume_relative_path", "volume_relative_path_key"),
    ("inventory", "rel_path", "rel_path_key"),
)


def _drop(
    connection: sqlite3.Connection,
    statements: tuple[tuple[str, str], ...],
    parameters: dict[str, int],
) -> None:
    for table, condition in statements:
        connection.execute(f"DELETE FROM {table} WHERE {condition}", parameters)


def _rewrite_keys(
    connection: sqlite3.Connection, table: str, column: str, keys: list[tuple[str, int]],
) -> None:
    # Park each changing key on a value no path key can hold (a path never
    # contains ``:``), so no row takes another's old key while it still has it.
    connection.executemany(
        f"UPDATE {table} SET {column} = ':' || id WHERE id = ?",
        [(row_id,) for _key, row_id in keys],
    )
    connection.executemany(f"UPDATE {table} SET {column} = ? WHERE id = ?", keys)


def _rekey_v4_paths(connection: sqlite3.Connection, instance_id: str | None) -> None:
    locations: dict[tuple[int, str], list[tuple[str, int]]] = {}
    changed: list[tuple[str, int]] = []
    for row_id, volume_id, path, key, seen in connection.execute(
        "SELECT id, volume_id, volume_relative_path, volume_relative_path_key, last_seen_at "
        "FROM locations"
    ).fetchall():
        new_key = fold_validated_path(path)
        locations.setdefault((volume_id, new_key), []).append((seen, -row_id))
        if new_key != key:
            changed.append((new_key, row_id))
    dropped: set[int] = set()
    for members in locations.values():
        for _seen, negative_id in sorted(members, reverse=True)[1:]:
            dropped.add(-negative_id)
            _drop(connection, _DROP_LOCATION, {"location": -negative_id})
    _rewrite_keys(connection, "locations", "volume_relative_path_key", [
        (key, row_id) for key, row_id in changed if row_id not in dropped
    ])

    # Inventory may be large and almost every key stays: only a changing key
    # can meet another, either a changing one or the row holding it now.
    rows: dict[tuple[int, str], list[int]] = {}
    changed = []
    for row_id, location_id, path, key in connection.execute(
        "SELECT id, location_id, rel_path, rel_path_key FROM inventory"
    ).fetchall():
        new_key = fold_validated_path(path)
        if new_key != key:
            rows.setdefault((location_id, new_key), []).append(row_id)
            changed.append((new_key, row_id))
    moving = {row_id for _key, row_id in changed}
    dropped = set()
    for (location_id, new_key), members in rows.items():
        holder = connection.execute(
            "SELECT id FROM inventory WHERE location_id = ? AND rel_path_key = ?",
            (location_id, new_key),
        ).fetchone()
        if holder is not None and holder[0] not in moving:
            members = [*members, holder[0]]
        if len(members) < 2:
            continue
        ranked = sorted(connection.execute(
            "SELECT presence = 'present', last_observed_at IS NOT NULL, "
            "coalesce(last_observed_at, ''), -id FROM inventory "
            f"WHERE id IN ({', '.join('?' * len(members))})",
            members,
        ).fetchall(), reverse=True)
        for *_rank, negative_id in ranked[1:]:
            dropped.add(-negative_id)
            _drop(connection, _DROP_INVENTORY_ROW, {"row": -negative_id})
    _rewrite_keys(connection, "inventory", "rel_path_key", [
        (key, row_id) for key, row_id in changed if row_id not in dropped
    ])


_FOLD_FUNCTION = "namisync_migration_path_key"
# What the rebuild may keep, counted from the source rows set aside: one
# location per volume and folded path, one inventory row per kept location and
# folded path, and each other row whose referenced rows are all kept. The
# foreign key check then rules out a kept row that references a removed one, so
# any further removal leaves a count short.
_KEPT_V4_ROWS = {
    "locations": (
        "SELECT count(*) FROM (SELECT DISTINCT volume_id, "
        f"{_FOLD_FUNCTION}(volume_relative_path) FROM {_ASIDE_PREFIX}locations)"
    ),
    "inventory": (
        f"SELECT count(*) FROM (SELECT DISTINCT location_id, {_FOLD_FUNCTION}(rel_path) "
        f"FROM {_ASIDE_PREFIX}inventory WHERE location_id IN (SELECT id FROM locations))"
    ),
    "mappings": (
        f"SELECT count(*) FROM {_ASIDE_PREFIX}mappings "
        "WHERE source_location_id IN (SELECT id FROM locations) "
        "AND target_location_id IN (SELECT id FROM locations)"
    ),
    "runs": (
        f"SELECT count(*) FROM {_ASIDE_PREFIX}runs "
        "WHERE (mapping_id IS NULL OR mapping_id IN (SELECT id FROM mappings)) "
        "AND (source_location_id IS NULL OR source_location_id IN (SELECT id FROM locations)) "
        "AND (target_location_id IS NULL OR target_location_id IN (SELECT id FROM locations))"
    ),
    "operations": (
        f"SELECT count(*) FROM {_ASIDE_PREFIX}operations "
        "WHERE run_id IN (SELECT id FROM runs)"
    ),
    "mapping_correspondence": (
        f"SELECT count(*) FROM {_ASIDE_PREFIX}mapping_correspondence "
        "WHERE mapping_id IN (SELECT id FROM mappings) "
        "AND source_inventory_id IN (SELECT id FROM inventory) "
        "AND target_inventory_id IN (SELECT id FROM inventory)"
    ),
}


def _kept_v4_rows(connection: sqlite3.Connection) -> dict[str, int]:
    connection.create_function(_FOLD_FUNCTION, 1, fold_validated_path, deterministic=True)
    try:
        return {
            table: int(connection.execute(query).fetchone()[0])
            for table, query in _KEPT_V4_ROWS.items()
        }
    finally:
        connection.create_function(_FOLD_FUNCTION, 1, None)


def _verify_v4_path_keys(connection: sqlite3.Connection, instance_id: str | None) -> None:
    for table, spelling, key in _PATH_KEY_COLUMNS:
        for path, stored in connection.execute(f"SELECT {spelling}, {key} FROM {table}"):
            if stored != fold_validated_path(path):
                raise sqlite3.DatabaseError(
                    f"migrated {table} path keys do not match their spellings"
                )


# Targets fixed at ledger v5 and History v9 (M2-B21): their statements are the
# current ones without every later addition, their metadata rows the frozen
# literals, and the import checks the result against the pinned digest;
# ``run_steps`` checks each leaves exactly that version.
_LEDGER_V4 = ReleasedImport("ledger", RELEASED_LEDGER_SCHEMA_VERSION, 5, (
    ("hosts", ("id", "host_key", "display_name", "first_seen_at", "last_seen_at")),
    ("volumes", (
        "id", "serial", "fs_type", "label", "device_id", "first_seen_at",
        "last_seen_at",
    )),
    ("locations", (
        "id", "volume_id", "volume_relative_path", "volume_relative_path_key",
        "created_at", "last_seen_at", "rebound_at",
    )),
    ("mappings", (
        "id", "source_location_id", "target_location_id", "created_at", "deleted_at",
    )),
    ("inventory", (
        "id", "location_id", "rel_path", "rel_path_key", "entry_kind", "presence",
        "observed_size", "observed_mtime_ns", "file_identity_volume_serial",
        "file_identity_file_index", "observed_nlink", "observed_attributes",
        "observed_created_ns", "hardlink_group", "last_observed_at",
        "observation_host_id", "scope_token", "content_algorithm", "content_digest",
        "content_size", "hash_provenance", "content_observed_at", "attested_kind",
        "attested_size", "attested_mtime_ns", "attested_file_identity_volume_serial",
        "attested_file_identity_file_index", "attested_nlink", "attested_attributes",
        "attested_created_ns", "last_verified_at", "verification_invalidated_at",
        "verification_invalidated_reason", "missing_since", "acknowledged_at",
        "reappeared_at", "unsupported_reason",
    )),
    ("runs", (
        "id", "run_token", "activity_kind", "host_id", "mapping_id",
        "source_location_id", "target_location_id", "plan_fingerprint",
        "selection_digest", "started_at", "ended_at", "filesystem_status",
        "recording_status", "start_payload_hash", "finish_payload_hash",
    )),
    ("operations", (
        "id", "run_id", "op_token", "kind", "source_rel_path", "target_rel_path",
        "outcome", "content_bytes", "trash_rel_path", "recorded_at", "payload_hash",
    )),
    ("mapping_correspondence", (
        "mapping_id", "source_inventory_id", "target_inventory_id",
        "source_identity_volume_serial", "source_identity_file_index",
        "target_identity_volume_serial", "target_identity_file_index", "last_seen_at",
        "run_token", "op_token",
    )),
    ("recording_commands", (
        "command_key", "command_kind", "payload_hash", "disposition", "recorded_at",
    )),
    ("annotations", (
        "id", "entity_kind", "entity_id", "key", "value", "created_at", "updated_at",
    )),
), _frozen_statements(False, 5), partial(_frozen_metadata_rows, False, 5),
    transform=_rekey_v4_paths, verify=_verify_v4_path_keys, expected=_kept_v4_rows)


# v0.1.0 recorded no ledger on its runs: they take the instance id the pair
# upgrade passes, that of the ledger it migrated from 0.1.0 in the same call,
# or none.
def _stamp_v8_runs(connection: sqlite3.Connection, instance_id: str | None) -> None:
    if instance_id is not None:
        connection.execute("UPDATE history_runs SET ledger_instance_id = ?", (instance_id,))


def _verify_v8_stamps(connection: sqlite3.Connection, instance_id: str | None) -> None:
    if connection.execute(
        "SELECT count(*) FROM history_runs WHERE ledger_instance_id IS NOT ?", (instance_id,),
    ).fetchone()[0]:
        raise sqlite3.DatabaseError("migrated history run stamps do not match their ledger")


_HISTORY_V8 = ReleasedImport("history", RELEASED_HISTORY_SCHEMA_VERSION, 9, (
    ("history_runs", (
        "id", "run_token", "session_id", "activity_kind", "host_key", "subject_kind",
        "subject_id", "source_context", "target_context", "created_at", "started_at",
        "ended_at", "current_state", "current_phase", "last_committed_seq",
        "item_count", "duplicate_item_count", "rejected_event_count",
        "last_committed_at", "context_hash", "event_chain_hash",
        "prefix_projection_hash", "terminal_payload_hash", "succeeded_count",
        "skipped_count", "failed_count", "canceled_count", "deferred_count",
        "blocked_count", "filesystem_status", "recording_status", "audit_status",
        "disposition", "canceled", "bytes_done", "bytes_total",
        "recording_degraded_items", "recording_issues_json", "omitted_detail_count",
        "review_reason", "review_tree_kind", "review_population", "review_axis",
        "review_row_limit", "review_byte_limit", "error_type", "error_message",
    )),
    ("history_events", (
        "run_id", "event_seq", "event_at", "schema_version", "body_type",
        "event_disposition", "envelope_json", "payload_hash", "receipt_hash",
        "item_identity_hash", "item_payload_hash", "duplicate_of_seq",
        "rejection_reason", "item_order", "item_type", "phase", "item_id", "kind",
        "path", "result", "reason", "recording", "recording_reason",
        "recording_detail", "detail_omitted_count",
    )),
    ("history_phases", (
        "run_id", "phase_order", "phase", "status", "items_done", "items_total",
        "bytes_done", "bytes_total", "error",
    )),
), _frozen_statements(True, 9), partial(_frozen_metadata_rows, True, 9),
    transform=_stamp_v8_runs, verify=_verify_v8_stamps)


def _add_correspondence_indexes(
    connection: sqlite3.Connection, context: MigrationContext,
) -> None:
    # In place: the cascades from inventory look correspondence up by either
    # side, so forget and purge no longer scan it per deleted row.
    for statement in LEDGER_V6_INDEXES:
        connection.execute(statement)
    connection.execute("UPDATE schema_metadata SET value = '6' WHERE key = 'schema_version'")


def _allow_adopted_evidence(connection: sqlite3.Connection, context: MigrationContext) -> None:
    # Evidence v3 extends the provenance vocabulary. Existing values keep their meaning.
    connection.execute("UPDATE schema_metadata SET value = '3' WHERE key = 'format.evidence'")
    connection.execute("UPDATE schema_metadata SET value = '7' WHERE key = 'schema_version'")


def _add_history_pruning(connection: sqlite3.Connection, context: MigrationContext) -> None:
    for statement in HISTORY_V10_PRUNING:
        connection.execute(statement)
    connection.execute("UPDATE schema_metadata SET value = '10' WHERE key = 'schema_version'")


def _add_history_notes(connection: sqlite3.Connection, context: MigrationContext) -> None:
    for statement in HISTORY_V11_NOTES:
        connection.execute(statement)
    connection.execute("UPDATE schema_metadata SET value = '11' WHERE key = 'schema_version'")


def _add_history_desktop_runs(connection: sqlite3.Connection, context: MigrationContext) -> None:
    for statement in HISTORY_V12_DESKTOP_RUNS:
        connection.execute(statement)
    connection.execute("UPDATE schema_metadata SET value = '12' WHERE key = 'schema_version'")


_LEDGER_V5 = MigrationStep("ledger", 5, 6, _add_correspondence_indexes)
_LEDGER_V6 = MigrationStep("ledger", 6, 7, _allow_adopted_evidence)
_HISTORY_V9 = MigrationStep("history", 9, 10, _add_history_pruning)
_HISTORY_V10 = MigrationStep("history", 10, 11, _add_history_notes)
_HISTORY_V11 = MigrationStep("history", 11, 12, _add_history_desktop_runs)
# (role, source schema version) -> the step from it. Every version from the
# oldest supported source to the current one must have an entry (tested).
MIGRATION_STEPS: Mapping[tuple[str, int], MigrationStep | ReleasedImport] = {
    ("ledger", _LEDGER_V4.source_version): _LEDGER_V4,
    ("ledger", _LEDGER_V5.source_version): _LEDGER_V5,
    ("ledger", _LEDGER_V6.source_version): _LEDGER_V6,
    ("history", _HISTORY_V8.source_version): _HISTORY_V8,
    ("history", _HISTORY_V9.source_version): _HISTORY_V9,
    ("history", _HISTORY_V10.source_version): _HISTORY_V10,
    ("history", _HISTORY_V11.source_version): _HISTORY_V11,
}


class DatabaseMigrationFailed(DatabaseAdmissionError):
    """Migration rolled back or could not be confirmed; its backup is kept."""

    reason = "migration-failed"

    def __init__(
        self, message: str, path: Path, backup: Path | None, facts: DatabaseFacts | None = None,
    ) -> None:
        super().__init__(message, facts=facts)
        self.path = path
        self.backup = backup


class DatabaseBackupFailed(DatabaseAdmissionError):
    """No verified backup could be published, so nothing was migrated."""

    reason = "backup-failed"

    def __init__(self, message: str, path: Path, facts: DatabaseFacts) -> None:
        super().__init__(message, facts=facts)
        self.path = path


class _BackupVerificationFailed(Exception):
    """The page-for-page backup failed verification: the source is damaged."""


class _CommitUnconfirmed(Exception):
    """COMMIT itself failed, so the update may or may not be durable."""


@dataclass(frozen=True, slots=True)
class DatabaseMigration:
    """One database's outcome: what it migrated from, its backup, and a ledger's instance."""

    source_version: int | None
    backup: Path | None
    ledger_instance_id: str | None


def migrate_database(
    path: str | Path,
    *,
    history: bool,
    claim: DatabaseClaim,
    ledger_instance_id: str | None = None,
    report: DatabaseWorkReporter | None = None,
) -> DatabaseMigration:
    """Migrate one supported older database in place, or confirm it is current.

    ``claim`` must be this database's held exclusive maintenance claim. A
    ledger migrating from 0.1.0 receives a new instance id; every later step
    keeps the one it has. The result carries the instance id the ledger
    stores. ``ledger_instance_id`` is the caller's stamp decision, which the
    pair operation passes only for the ledger it migrated from 0.1.0 in the
    same call: the 0.1.0 History import stamps every run with it, and with
    none leaves them unstamped so they never join a ledger they were not
    recorded with. No other step reads it. A ledger from v5 on whose lineage
    names its own instance, a backup copied into place, is refused with
    ``LedgerIsBackup`` before any backup. A damaged source (SQLite reports it
    corrupt while its tables are read or copied, or the copy fails its
    checks, foreign keys included) raises ``DatabaseDamagedError`` and
    publishes no backup.

    ``report`` is told each phase as it starts (backup, its check, the
    update, the final check), with this database's role. It must not raise;
    ``upgrade_database_pair`` passes one that cannot. A current database
    reports nothing.
    """

    resolved = validate_database_path(path)
    require_exclusive_claim(
        claim, resolved, "migration requires this database's held exclusive maintenance claim",
    )
    require_no_open_handles(resolved)
    connection = _open_exclusive(resolved)
    role = "history" if history else "ledger"
    version: int | None = None
    try:
        try:
            version = classify_database(connection, history=history)
            current = HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION
            if version == current:
                # Already current: close as any ordinary last connection does.
                connection.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, False)
                return DatabaseMigration(
                    None, None, None if history else _stored_instance_id(connection),
                )
            if not history and version != RELEASED_LEDGER_SCHEMA_VERSION:
                # A backup copied over the live ledger is refused before any backup.
                _refuse_live_backup(connection)
            # Every table is read here, so damage the cold classification never
            # reached (it reads the schema only) is met before any backup.
            counts = _row_counts(connection, _tables(connection))
        except sqlite3.Error as error:
            if is_damage(error):
                raise _source_damaged(
                    role, resolved, version, f"{type(error).__name__}: {error}",
                ) from error
            raise
        if report is None:
            report = _report_nothing
        report(DatabaseWorkPhase.BACKING_UP, role)
        try:
            backup = _publish_backup(
                connection, resolved, role, version, counts,
                checking=lambda: report(DatabaseWorkPhase.CHECKING_BACKUP, role),
            )
        except (_BackupVerificationFailed, OSError, sqlite3.Error) as error:
            verification = isinstance(error, _BackupVerificationFailed)
            if verification or is_damage(error):
                # The backup is a page-for-page copy, so it fails only for a
                # damaged source; space or permissions advice cannot help.
                raise _source_damaged(
                    role, resolved, version,
                    str(error) if verification else f"{type(error).__name__}: {error}",
                ) from error
            raise DatabaseBackupFailed(
                f"NamiSync could not write a verified backup of the {role} "
                f"database {resolved} ({type(error).__name__}: {error}), so it "
                "changed nothing.",
                resolved,
                DatabaseFacts(
                    role, restorable=not _rebuilds(role, version),
                    cause=DatabaseCause.UPDATE_UNWRITTEN,
                ),
            ) from error
        report(DatabaseWorkPhase.UPDATING, role)
        try:
            instance_id = _migrate(
                connection, role, version, current, MigrationContext(ledger_instance_id),
                checking=lambda: report(DatabaseWorkPhase.CHECKING_UPDATE, role),
            )
        except _CommitUnconfirmed as error:
            cause = error.__cause__
            raise DatabaseMigrationFailed(
                f"Updating the {role} database {resolved} could not be "
                f"confirmed: its final commit reported {type(cause).__name__}: "
                f"{cause}. It may already be updated; NamiSync checks the databases "
                f"again at the next start. Its backup is {backup}.",
                resolved,
                backup,
            ) from cause
        except Exception as error:
            raise DatabaseMigrationFailed(
                f"Updating the {role} database {resolved} failed and it was "
                f"left unchanged ({type(error).__name__}: {error}). Its backup is "
                f"{backup}.",
                resolved,
                backup,
                DatabaseFacts(role),
            ) from error
        # Closing now checkpoints the committed WAL into the main file and
        # removes it; v0.1.0's stale -shm is reinitialized by the next opener.
        connection.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, False)
        return DatabaseMigration(version, backup, instance_id)
    finally:
        connection.close()


def _report_nothing(_phase: DatabaseWorkPhase, _role: str | None) -> None:
    pass


def _source_damaged(
    role: str, path: Path, version: int | None, detail: str,
) -> DatabaseDamagedError:
    """The database to be updated is itself damaged, so no retry helps.

    A NamiSync 0.1.0 database is not restorable: NamiSync's own backups are
    of later versions.
    """

    return DatabaseDamagedError(
        f"The {role} database {path} is damaged ({detail}), so NamiSync could not "
        "update it and left it unchanged.",
        facts=DatabaseFacts(
            role, restorable=version is None or not _rebuilds(role, version),
        ),
    )


def _in_use(path: Path) -> DatabaseInUse:
    return DatabaseInUse(
        f"Database {path} is open in another NamiSync process, possibly an "
        "earlier version, so it cannot be updated now. Close every other "
        "NamiSync window and command, then start this again.",
        path,
    )


_kernel32: ctypes.WinDLL | None = None


def _bindings() -> ctypes.WinDLL:
    global _kernel32
    if _kernel32 is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
        ]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        _kernel32 = kernel32
    return _kernel32


def require_no_open_handles(path: str | Path) -> None:
    """Refuse while any other handle without delete sharing is open on the main.

    Every SQLite connection and a desktop's pinned database handle share read
    and write but not delete, so this open fails while either exists.
    """

    path = validate_database_path(path)
    handle = _bindings().CreateFileW(
        to_extended_length_path(str(path)), _DELETE,
        _FILE_SHARE_READ_WRITE_DELETE, None, _OPEN_EXISTING, 0, None,
    )
    if handle == _INVALID_HANDLE_VALUE:
        error = ctypes.get_last_error()
        if error == _ERROR_SHARING_VIOLATION:
            raise _in_use(path)
        raise ctypes.WinError(error)
    if not _bindings().CloseHandle(handle):
        raise ctypes.WinError(ctypes.get_last_error())


def _open_exclusive(path: Path) -> sqlite3.Connection:
    """One connection holding SQLite's exclusive lock until it closes."""

    connection = sqlite3.connect(
        sqlite_uri(path) + "?mode=rw", uri=True, timeout=0, isolation_level=None,
    )
    try:
        # Neither pragma can change inside a transaction. Foreign keys stay off
        # so renaming and dropping the old tables neither cascades nor fails;
        # foreign_key_check proves the copy before COMMIT.
        connection.execute("PRAGMA foreign_keys = OFF")
        # A refusal, a no-op or a rollback closes without folding the WAL into
        # the main file, so the files stay as found; success re-enables it.
        connection.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        connection.execute("PRAGMA locking_mode = EXCLUSIVE")
        connection.execute("BEGIN EXCLUSIVE")
        connection.execute("COMMIT")
    except sqlite3.OperationalError as error:
        connection.close()
        if error.sqlite_errorcode & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise _in_use(path) from error
        raise
    except BaseException:
        connection.close()
        raise
    return connection


def _row_counts(connection: sqlite3.Connection, tables) -> dict[str, int]:
    return {
        table: int(connection.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0])
        for table in tables
    }


def _tables(connection: sqlite3.Connection) -> list[str]:
    """Every table of the database, SQLite's own excepted."""

    return [
        str(row[0]) for row in connection.execute(
            "SELECT name FROM main.sqlite_schema WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]


def _publish_backup(
    connection: sqlite3.Connection, path: Path, role: str, version: int, counts: dict[str, int],
    *, checking: Callable[[], None],
) -> Path:
    """Copy, verify, flush and publish a backup that never replaces a file.

    From ledger v5 on, the backup is in the maintenance backup format: its
    copy, and only the copy, records a ``backup-cut`` naming its own instance,
    so it restores like a maintenance backup and is never taken for a live
    ledger. A 0.1.0 ledger has no lineage, and its backup stays as it was.
    ``checking`` is called once the copy is written, before it is verified.
    """

    now = datetime.now(timezone.utc)
    at = encode_utc(now)
    cut = role == "ledger" and version != RELEASED_LEDGER_SCHEMA_VERSION
    expected = dict(counts)
    instance_id = None
    if cut:
        instance_id = _stored_instance_id(connection)
        expected["ledger_lineage"] += 1

    def verify(target: sqlite3.Connection) -> None:
        checking()
        if cut:
            record_backup_cut(target, at)
        if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise _BackupVerificationFailed("its backup copy failed SQLite's integrity check")
        # Checked on the copy, so a source with dangling references is refused
        # as damaged before a backup is published, not after the update.
        if target.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise _BackupVerificationFailed(
                "some of its rows refer to rows that are not there (foreign key violations)"
            )
        try:
            classified = classify_database(target, history=role == "history")
        except DatabaseAdmissionError as error:
            raise _BackupVerificationFailed(
                f"its backup copy does not read as a {role} database at version {version}"
            ) from error
        if classified != version:
            raise _BackupVerificationFailed(
                f"its backup copy does not read as a {role} database at version {version}"
            )
        if _row_counts(target, expected) != expected:
            raise _BackupVerificationFailed("its backup copy's row counts do not match its own")
        if cut and not has_backup_cut(target, instance_id, at):
            raise _BackupVerificationFailed("its backup copy's cut does not name its own instance")

    def published() -> Path:
        stamp = now.strftime("%Y%m%dT%H%M%S%fZ")
        return path.with_name(f"{path.name}.backup-v{version}-{stamp}")

    return publish_verified_copy(
        connection,
        path.with_name(f"{path.name}.migration-{secrets.token_hex(8)}.tmp"),
        verify,
        published,
    )


def publish_verified_copy(
    source: sqlite3.Connection,
    temporary: Path,
    finish: Callable[[sqlite3.Connection], None],
    published: Callable[[], Path],
) -> Path:
    """Copy a database into a standalone file, verify, flush and publish it.

    Migration and maintenance publish every backup this way. ``temporary`` is
    created exclusively; ``finish`` runs on the copy once it is in rollback-
    journal mode and raises to refuse it; ``published`` names the final file
    after the flush. The rename never replaces a file, and a failure removes
    only the temporary this call created.
    """

    # Create it exclusively: a file already at this name is never reused, and
    # cleanup below removes only what this call created.
    os.close(os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    try:
        target = sqlite3.connect(
            sqlite_uri(temporary) + "?mode=rw", uri=True, isolation_level=None,
        )
        try:
            source.backup(target)
            # A standalone file: the copied header still names WAL.
            if target.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                raise sqlite3.OperationalError("backup kept its write-ahead log")
            finish(target)
        finally:
            target.close()
        with temporary.open("r+b") as written:
            os.fsync(written.fileno())
        backup = published()
        # Windows rename never replaces an existing file.
        os.rename(temporary, backup)
    except BaseException:
        for leftover in (temporary, Path(f"{temporary}-journal")):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return backup


def _migrate(
    connection: sqlite3.Connection,
    role: str,
    source: int,
    target: int,
    context: MigrationContext,
    *,
    checking: Callable[[], None],
) -> str | None:
    """Run every step in one transaction, verify the result and commit it.

    Returns the instance id a ledger stores, None for History. ``checking``
    is called after the steps, before the result is verified.
    """

    connection.execute("BEGIN IMMEDIATE")
    try:
        run_steps(connection, role, source, target, context)
        checking()
        _verify(connection, history=role == "history")
        instance_id = None if role == "history" else _stored_instance_id(connection)
        try:
            _commit(connection)
        except Exception as error:
            raise _CommitUnconfirmed() from error
    except BaseException:
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise
    return instance_id


def run_steps(
    connection: sqlite3.Connection,
    role: str,
    source: int,
    target: int,
    context: MigrationContext,
) -> None:
    """Apply the registered steps of ``role`` from version ``source`` to ``target``.

    Runs inside a transaction the caller opened, with foreign keys off; it
    never commits. The caller commits or rolls back, and verifies the result
    (integrity, foreign keys, the contract it requires) before committing.
    Each step must leave ``schema_version`` at its target. Every step but the
    0.1.0 import must also keep what ``MigrationStep`` names; a step that
    fails or breaks a post-condition raises ``sqlite3.DatabaseError`` here.
    """

    if not connection.in_transaction:
        raise ValueError("migration steps run inside their caller's transaction")
    version = source
    while version < target:
        step = MIGRATION_STEPS[(role, version)]
        if isinstance(step, ReleasedImport):
            # Rebuilds, may remove rows and checks its own result.
            step.apply(connection, context)
        else:
            kept = _kept_state(connection, role)
            step.apply(connection, context)
            _require_kept(connection, role, kept, step)
        stored = connection.execute(
            "SELECT value FROM schema_metadata WHERE key = 'schema_version'"
        ).fetchall()
        if stored != [(str(step.target_version),)]:
            raise sqlite3.DatabaseError(
                f"{_step_name(step)} did not leave schema version {step.target_version}"
            )
        version = step.target_version


def _step_name(step: MigrationStep | ReleasedImport) -> str:
    return f"the {step.role} step from v{step.source_version} to v{step.target_version}"


def _rebuilds(role: str, version: int) -> bool:
    """Whether migrating from ``version`` starts with the 0.1.0 import's rebuild."""

    return isinstance(MIGRATION_STEPS[(role, version)], ReleasedImport)


def _kept_state(connection: sqlite3.Connection, role: str) -> dict[str, object]:
    """What a step after 0.1.0 must keep, in the order a change is reported."""

    if role == "history":
        state: dict[str, object] = {
            "run stamps": connection.execute(
                "SELECT id, ledger_instance_id FROM history_runs ORDER BY id"
            ).fetchall(),
        }
    else:
        state = {
            "instance id": connection.execute(
                "SELECT value FROM schema_metadata WHERE key = 'instance_id'"
            ).fetchall(),
            "lineage": connection.execute(
                "SELECT id, kind, instance_id, at FROM ledger_lineage ORDER BY id"
            ).fetchall(),
            "sqlite_sequence": connection.execute(
                "SELECT name, seq FROM sqlite_sequence ORDER BY name"
            ).fetchall(),
        }
    # schema_metadata is the step's own to change; the caller verifies it.
    state["row counts"] = _row_counts(
        connection, (table for table in _tables(connection) if table != "schema_metadata"),
    )
    return state


def _expected_counts(before: dict[str, int], tables) -> dict[str, int]:
    """Every earlier table keeps its count and each new table starts empty."""

    return dict.fromkeys(tables, 0) | before


def _require_kept(
    connection: sqlite3.Connection,
    role: str,
    kept: dict[str, object],
    step: MigrationStep,
) -> None:
    after = _kept_state(connection, role)
    for fact, value in kept.items():
        if fact == "row counts":
            value = _expected_counts(value, after[fact])
        if after[fact] != value:
            raise sqlite3.DatabaseError(f"{_step_name(step)} changed its database's {fact}")


def _rename_aside(connection: sqlite3.Connection, step: ReleasedImport) -> None:
    """Drop the old triggers and indexes, then move every old table aside."""

    for kind in ("trigger", "index"):
        names = [
            str(row[0]) for row in connection.execute(
                "SELECT name FROM main.sqlite_schema WHERE type = ? AND sql IS NOT NULL "
                "ORDER BY name",
                (kind,),
            )
        ]
        for name in names:
            connection.execute(f'DROP {kind.upper()} "{name}"')
    for table in ("schema_metadata", *(table for table, _ in step.tables)):
        connection.execute(f"ALTER TABLE {table} RENAME TO {_ASIDE_PREFIX}{table}")


def _create_tables(connection: sqlite3.Connection, statements: tuple[str, ...]) -> None:
    # Triggers come after the copy: the rows were admitted under the same
    # guards, and history's append guards would refuse events of finalized runs.
    for statement in statements:
        if not statement.startswith("CREATE TRIGGER"):
            connection.execute(statement)


def _copy_rows(connection: sqlite3.Connection, step: ReleasedImport) -> None:
    for table, columns in step.tables:
        _copy_table(connection, table, columns)


def _copy_table(connection: sqlite3.Connection, table: str, columns: tuple[str, ...]) -> None:
    listed = ", ".join(columns)
    connection.execute(
        f"INSERT INTO {table}({listed}) SELECT {listed} FROM {_ASIDE_PREFIX}{table}"
    )


def _drop_aside(connection: sqlite3.Connection, step: ReleasedImport) -> None:
    for table in ("schema_metadata", *(table for table, _ in step.tables)):
        connection.execute(f"DROP TABLE {_ASIDE_PREFIX}{table}")


def _create_triggers(connection: sqlite3.Connection, statements: tuple[str, ...]) -> None:
    for statement in statements:
        if statement.startswith("CREATE TRIGGER"):
            connection.execute(statement)


def _write_metadata(
    connection: sqlite3.Connection, rows: tuple[tuple[str, str], ...],
) -> None:
    connection.executemany("INSERT INTO schema_metadata(key, value) VALUES (?, ?)", rows)


def _verify(connection: sqlite3.Connection, *, history: bool) -> None:
    """The caller's check of the whole result, once, after every step."""

    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise sqlite3.DatabaseError("migrated database failed its integrity check")
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.DatabaseError("migrated database failed its foreign key check")
    # The full current reader contract: role, version, formats, instance id
    # and the exact topology of a freshly created database.
    _validate_reader_contract(connection, history=history)


def _commit(connection: sqlite3.Connection) -> None:
    connection.execute("COMMIT")
