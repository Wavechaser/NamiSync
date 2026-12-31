"""Check, backup, restore, reset and backup rotation of one database.

Each operation runs under its database's held exclusive maintenance claim,
which refuses every NamiSync writer. A backup is a verified standalone copy
published beside the database; a ledger backup records its own cut. Restore
replaces a database only from a verified backup at the current schema, or at a
later version than 0.1.0's that its private image updates to the current one: a
database that checks ``ok`` is backed up and overwritten in place in one SQLite
transaction, and any other is renamed aside and kept. Backups, restore sources
and restore images pass one content check (``_content_fault``), so every
published maintenance backup is one restore accepts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from hashlib import blake2s
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from typing import Callable, Collection, Literal, TypeVar

from namisync.core.scalars import MAX_SIGNED_64

from .claims import DatabaseClaim, DatabaseInUse, claim_path, require_exclusive_claim
from .connections import DEFAULT_BUSY_TIMEOUT_MS, is_sqlite_busy, sqlite_uri, validate_database_path
from .contracts import (
    DatabaseMissingError,
    _read_artifact,
    _validate_file_contract,
    is_damage,
    retry_database_validation,
)
from .migration import (
    DatabaseBackupFailed,
    MigrationContext,
    _BackupVerificationFailed,
    _expected_counts,
    _row_counts,
    publish_verified_copy,
    require_no_open_handles,
    run_steps,
)
from .schema import (
    HISTORY_SCHEMA_VERSION,
    LEDGER_SCHEMA_VERSION,
    RELEASED_HISTORY_SCHEMA_VERSION,
    RELEASED_LEDGER_SCHEMA_VERSION,
    DatabaseAdmissionError,
    DatabaseCause,
    DatabaseFacts,
    DatabaseNewerVersion,
    DatabaseRoleMismatch,
    LedgerIsBackup,
    SchemaResetRequired,
    _metadata_rows,
    _role,
    _schema_statements,
    _validate_reader_contract,
    classify_database,
    has_backup_cut,
    ledger_backup_cut,
    ledger_instance_id,
    new_instance_id,
    record_backup_cut,
)
from .timestamps import decode_utc, encode_utc


BACKUP_KEEP = 3
_PROBLEM_LINES = 20
# Pages per backup step into a live database. The destination's write
# transaction spans every step and commits only at the end, so the step size
# changes no outcome; between steps a lock refusal can abort the copy.
_COPY_PAGES = 1024
_SIDECARS = ("-wal", "-shm", "-journal")
_STAMP = "%Y%m%dT%H%M%S%f"
# Earlier maintenance backups carry only the UTC stamp.
_MAINTENANCE_BACKUP = re.compile(r"\.backup-(?:g([1-9][0-9]*)-)?([0-9]{8}T[0-9]{12})Z")
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_Result = TypeVar("_Result")


class DatabaseCheckState(StrEnum):
    OK = "ok"
    # Admitted and passing integrity_check, but foreign_key_check reports
    # rows: still usable, but no backup of it would restore, so backup refuses
    # it and restore sets it aside.
    FOREIGN_KEY_VIOLATIONS = "foreign-key-violations"
    MISSING = "missing"
    DAMAGED = "damaged"
    OLDER = "older"
    NEWER = "newer"
    WRONG_ROLE = "wrong-role"
    UNSUPPORTED = "unsupported"
    IS_BACKUP = "is-backup"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class DatabaseCheck:
    """One database's state and, when it is not usable, why."""

    role: str
    state: DatabaseCheckState
    problems: tuple[str, ...] = ()
    # Classified as NamiSync 0.1.0's version of its role, before any problem
    # was met: no backup made by namisync backup can exist for it.
    released: bool = False
    # What decides the next step of a state whose problem is its refusal.
    facts: DatabaseFacts | None = None


@dataclass(frozen=True, slots=True)
class BackupRotation:
    """Rotated backups removed, and each removal that failed with its error.

    ``unlisted`` is the folder and the error when it could not be looked
    through for older backups, so none was removed or failed.
    """

    removed: tuple[Path, ...] = ()
    failures: tuple[tuple[Path, str], ...] = ()
    unlisted: tuple[Path, str] | None = None


@dataclass(frozen=True, slots=True)
class ResetReview:
    role: str
    path: Path
    state: DatabaseCheckState
    problems: tuple[str, ...]
    counts: dict[str, int] | None
    token: str


@dataclass(frozen=True, slots=True)
class DatabaseReset:
    role: str
    kept: Path
    kept_as: str
    instance_id: str | None


@dataclass(frozen=True, slots=True)
class DatabaseRestore:
    """A completed restore: its source, how the replaced database was kept, its lineage."""

    role: str
    source: Path
    # The pre-restore backup ("backup"), the renamed database ("replaced"),
    # or None when no database was there.
    kept: Path | None
    kept_as: str | None
    # A ledger's new instance id, and the instance and cut of the backup.
    instance_id: str | None
    restored_instance_id: str | None
    cut_at: datetime | None
    # The backup's schema version when the restore updated it to the current
    # one; None when the backup was current.
    updated_from: int | None = None
    # When the backup was the very file at the database path (a backup moved
    # into place): where it was set aside, now the backup's only copy.
    source_moved_to: Path | None = None


class DatabaseRestoreRefused(DatabaseAdmissionError):
    """Restore refused before changing anything; ``reason`` names why.

    The message does not say that nothing changed: the type does.
    """

    def __init__(
        self, reason: str, message: str, path: Path, facts: DatabaseFacts | None = None,
    ) -> None:
        super().__init__(message, facts=facts)
        self.reason = reason
        self.path = path


class DatabaseRestoreFailed(DatabaseAdmissionError):
    """Restore failed; ``unconfirmed`` when the database may already have changed.

    ``kept`` names a pre-restore backup or replaced main that this call left,
    including a main still aside after a failed rollback.
    """

    def __init__(
        self, message: str, path: Path, *, unconfirmed: bool, kept: Path | None = None,
        facts: DatabaseFacts | None = None,
    ) -> None:
        super().__init__(message, facts=facts)
        self.path = path
        self.unconfirmed = unconfirmed
        self.kept = kept


class DatabaseRestoreInUse(DatabaseInUse):
    """The in-place copy met another lock holder; its pre-restore backup is ``kept``.

    The message does not repeat ``kept``.
    """

    def __init__(self, message: str, path: Path, *, kept: Path | None) -> None:
        super().__init__(message, path)
        self.kept = kept


class DatabaseCreationFailed(DatabaseAdmissionError):
    """A missing database could not be created; nothing was published at its path."""

    def __init__(self, message: str, path: Path) -> None:
        super().__init__(message)
        self.path = path


class _CopyBusy(Exception):
    """Another connection holds a lock the in-place copy needs."""


@dataclass(frozen=True, slots=True)
class _SourceFacts:
    version: int
    counts: dict[str, int]
    lineage: tuple[tuple, ...]
    instance_id: str | None
    cut_at: datetime | None


def _require_claim(path: str | Path, claim: DatabaseClaim) -> Path:
    resolved = validate_database_path(path)
    require_exclusive_claim(
        claim, resolved, "maintenance requires this database's held exclusive maintenance claim",
    )
    return resolved


def _stamp(now: datetime) -> str:
    encode_utc(now)  # refuses a naive or non-UTC time
    return now.strftime(_STAMP) + "Z"


def _sidecar(path: Path, suffix: str) -> Path:
    return Path(f"{path}{suffix}")


def _exists(path: Path) -> bool:
    return os.path.lexists(path)


def _read_cold(path: Path, inspect: Callable[[sqlite3.Connection], _Result]) -> _Result:
    """Read a live database without writing it or its sidecars."""

    results: list[_Result] = []

    def validate(connection: sqlite3.Connection) -> None:
        results.clear()
        results.append(inspect(connection))

    retry_database_validation(lambda: _validate_file_contract(path, validate))
    return results[-1]


def _open_read_only(path: Path, *, immutable: bool = False) -> sqlite3.Connection:
    connection = sqlite3.connect(
        sqlite_uri(path) + ("?mode=ro&immutable=1" if immutable else "?mode=ro"),
        uri=True, isolation_level=None, timeout=DEFAULT_BUSY_TIMEOUT_MS / 1_000,
    )
    try:
        connection.execute("PRAGMA query_only = ON")
    except BaseException:
        connection.close()
        raise
    return connection


def _tables(connection: sqlite3.Connection) -> tuple[str, ...]:
    return tuple(
        str(row[0]) for row in connection.execute(
            "SELECT name FROM main.sqlite_schema WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    )


def _lineage(connection: sqlite3.Connection) -> tuple[tuple, ...]:
    return tuple(
        tuple(row) for row in connection.execute(
            "SELECT id, kind, instance_id, at FROM ledger_lineage ORDER BY id"
        )
    )


def _problems(connection: sqlite3.Connection) -> tuple[list[str], list[str]]:
    """integrity_check problems, then foreign key violations, 20 in all."""

    integrity = [
        str(row[0]) for row in connection.execute(
            f"PRAGMA integrity_check({_PROBLEM_LINES})"
        )
    ]
    if integrity == ["ok"]:
        integrity = []
    violations: list[str] = []
    remaining = _PROBLEM_LINES - len(integrity)
    if remaining > 0:
        # fetchmany(0) would return every row.
        cursor = connection.execute("PRAGMA foreign_key_check")
        for table, rowid, parent, _ in cursor.fetchmany(remaining):
            violations.append(f"foreign key violation: {table} row {rowid} references {parent}")
    return integrity, violations


def _content_fault(connection: sqlite3.Connection) -> str | None:
    """The one content check of a backup, a restore source and a restore image.

    ``"integrity"`` when ``integrity_check`` fails, ``"foreign-keys"`` when
    ``foreign_key_check`` reports a row, otherwise None.
    """

    if connection.execute("PRAGMA integrity_check(1)").fetchall() != [("ok",)]:
        return "integrity"
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        return "foreign-keys"
    return None


class _ForeignKeyViolations(_BackupVerificationFailed):
    """The backup copy has foreign key violations, so restore would refuse it."""


# --- check -------------------------------------------------------------------


def check_database(
    path: str | Path, *, history: bool, claim: DatabaseClaim, other: Path,
) -> DatabaseCheck:
    """Classify one database without writing it, then run SQLite's own checks.

    ``integrity_check`` and ``foreign_key_check`` run, bounded to the first 20
    problems, when the database is of this role at the current or a
    supported older version. A ledger from v5 on whose lineage names its own
    instance is reported as a backup copied into place, at any version.
    """

    resolved = _require_claim(path, claim)
    role = _role(history)
    released_version = (
        RELEASED_HISTORY_SCHEMA_VERSION if history else RELEASED_LEDGER_SCHEMA_VERSION
    )
    # The version classified before SQLite's checks, kept when they then raise.
    classified: list[int] = []

    def result(
        state: DatabaseCheckState, *problems: str, facts: DatabaseFacts | None = None,
    ) -> DatabaseCheck:
        released = bool(classified) and classified[-1] == released_version
        return DatabaseCheck(role, state, tuple(problems), released, facts)

    try:
        try:
            if not database_exists(resolved, history=history, other=other):
                return result(DatabaseCheckState.MISSING)
        except DatabaseMissingError as error:
            return result(DatabaseCheckState.MISSING, *(
                f"{sidecar.name} is present without its database" for sidecar in error.sidecars
            ), facts=error.facts)
        if _exists(_sidecar(resolved, "-journal")):
            return result(
                DatabaseCheckState.DAMAGED,
                f"{resolved.name}-journal is present beside the database; NamiSync "
                "databases never leave a rollback journal",
            )
        if not stat.S_ISREG(resolved.lstat().st_mode):
            return result(DatabaseCheckState.UNAVAILABLE, f"{resolved} is not a regular file")
    except OSError as error:
        return result(DatabaseCheckState.UNAVAILABLE, f"{type(error).__name__}: {error}")

    current = HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION

    def inspect(connection: sqlite3.Connection) -> tuple[int, list[str], list[str], bool]:
        classified.clear()
        version = classify_database(connection, history=history)
        classified.append(version)
        integrity, violations = _problems(connection)
        # From v5 on a ledger records its cuts, so a backup copied into place
        # is one at any supported version; a 0.1.0 ledger has no lineage.
        is_backup = (
            not history and version != RELEASED_LEDGER_SCHEMA_VERSION
            and ledger_backup_cut(connection) is not None
        )
        return version, integrity, violations, is_backup

    try:
        version, integrity, violations, is_backup = _read_cold(resolved, inspect)
    except DatabaseRoleMismatch as error:
        return result(DatabaseCheckState.WRONG_ROLE, str(error), facts=error.facts)
    except DatabaseNewerVersion as error:
        return result(DatabaseCheckState.NEWER, str(error))
    except SchemaResetRequired as error:
        # No facts: the pair decides which databases a reset discards.
        return result(DatabaseCheckState.UNSUPPORTED, str(error))
    except (DatabaseAdmissionError, OSError, sqlite3.Error, ValueError) as error:
        if is_damage(error):
            return result(DatabaseCheckState.DAMAGED, f"{type(error).__name__}: {error}")
        return result(DatabaseCheckState.UNAVAILABLE, f"{type(error).__name__}: {error}")
    if integrity:
        return result(DatabaseCheckState.DAMAGED, *integrity, *violations)
    if is_backup:
        # Before older: an update refuses such a ledger rather than migrate it.
        return result(
            DatabaseCheckState.IS_BACKUP,
            "the ledger is a NamiSync backup copied into place: its lineage records "
            "a backup of its own instance",
            *violations,
        )
    if version != current:
        return result(DatabaseCheckState.OLDER, *violations)
    if violations:
        return result(DatabaseCheckState.FOREIGN_KEY_VIOLATIONS, *violations)
    return result(DatabaseCheckState.OK)


def database_is_older(path: str | Path, *, history: bool, claim: DatabaseClaim) -> bool:
    """Whether a database classifies as a supported older version of its role.

    Read cold, through the ordinary file contract, so the file is hashed
    and a live set is snapshotted; but no ``integrity_check`` or
    ``foreign_key_check``. False for anything else, missing or unreadable
    included; ``check_database`` says what that is.
    """

    resolved = _require_claim(path, claim)
    current = HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION
    try:
        if (
            not _exists(resolved) or _exists(_sidecar(resolved, "-journal"))
            or not stat.S_ISREG(resolved.lstat().st_mode)
        ):
            return False
        version = _read_cold(resolved, lambda connection: classify_database(
            connection, history=history,
        ))
    except (DatabaseAdmissionError, OSError, sqlite3.Error, ValueError):
        return False
    return version != current


def read_ledger_instance(path: str | Path, *, claim: DatabaseClaim) -> str | None:
    """The instance id of the ledger at ``path`` at any supported version.

    Read cold, without writes; None when there is no ledger there, it cannot
    be read, or it is a 0.1.0 one, which has none.
    """

    resolved = _require_claim(path, claim)

    def inspect(connection: sqlite3.Connection) -> str:
        classify_database(connection, history=False)
        return ledger_instance_id(connection)

    try:
        return _read_cold(resolved, inspect)
    except (DatabaseAdmissionError, OSError, sqlite3.Error, ValueError):
        return None


# --- backup ------------------------------------------------------------------


def _backup_failed(
    role: str, path: Path, error: BaseException, *, reading: bool = False,
) -> DatabaseBackupFailed:
    if is_sqlite_busy(error):
        return DatabaseBackupFailed(
            f"The {role} database {path} is busy. Wait for other work to finish, "
            f"then retry. No {role} backup was written.",
            path,
            DatabaseFacts(role),
        )
    if isinstance(error, _ForeignKeyViolations):
        # Restore refuses such a copy, so it must not enter rotation and
        # displace a backup that restores.
        return DatabaseBackupFailed(
            f"The {role} database {path} has rows that refer to rows that are not "
            f"there (foreign key violations), so no {role} backup was written: restore "
            "would refuse a copy of it, and keeping one could displace an earlier "
            "backup that restores. Keep the database files and their -wal and -shm "
            "sidecars.",
            path,
            DatabaseFacts(role, cause=DatabaseCause.FOREIGN_KEYS),
        )
    if isinstance(error, _BackupVerificationFailed) or is_damage(error):
        # The backup is a page-for-page copy, so it fails only for a damaged
        # source; space or permissions advice cannot help.
        detail = (
            str(error) if isinstance(error, _BackupVerificationFailed)
            else f"{type(error).__name__}: {error}"
        )
        return DatabaseBackupFailed(
            f"The {role} database {path} failed SQLite's integrity check ({detail}) "
            f"while NamiSync was backing it up, so no {role} backup was written. Keep the "
            "database files and their -wal and -shm sidecars for inspection.",
            path,
            DatabaseFacts(role, cause=DatabaseCause.DAMAGED),
        )
    if reading:
        return DatabaseBackupFailed(
            f"NamiSync could not read the {role} database {path} "
            f"({type(error).__name__}: {error}), so no {role} backup was written. "
            "Check access to the database and its sidecars, then retry.",
            path,
            DatabaseFacts(role),
        )
    return DatabaseBackupFailed(
        f"NamiSync could not write a verified backup of the {role} database {path} "
        f"({type(error).__name__}: {error}), so no {role} backup was written. Check write "
        "access to that folder and its free space (a backup needs as much free "
        "space as the database), then try again.",
        path,
        DatabaseFacts(role),
    )


def _maintenance_order(main: str, name: str) -> tuple[int, datetime] | None:
    if os.path.normcase(name[:len(main)]) != os.path.normcase(main):
        return None
    match = _MAINTENANCE_BACKUP.fullmatch(name[len(main):])
    if match is None:
        return None
    try:
        at = datetime.strptime(match[2], _STAMP).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return int(match[1] or 0), at


def _removable_spelling(main: str, name: str, generation: int) -> bool:
    # Legacy backups require the exact spelling of the main name.
    return generation != 0 or name.startswith(main)


def _regular_file(info: os.stat_result) -> bool:
    return stat.S_ISREG(info.st_mode) and not (
        getattr(info, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT
    )


def _next_generation(main: Path, other: Path | None) -> int:
    # Count matching names even when they are ineligible for removal.
    highest = 0
    for name in os.listdir(main.parent):
        order = _maintenance_order(main.name, name)
        if order is not None and main.parent / name != other:
            highest = max(highest, order[0])
    return highest + 1


def backup_database(
    path: str | Path, *, history: bool, claim: DatabaseClaim, now: datetime,
    other: Path | None = None, archive: bool = False,
) -> Path:
    """Publish a verified copy in the next generation or as a permanent archive.

    ``now`` must be read after both maintenance claims are held. A ledger
    backup's copy, and only the copy, gains a ``backup-cut`` row naming its
    own instance at ``now``, so it classifies as a ledger that is a backup.
    The source is read through a read-only connection; SQLite may create its
    usual ``-wal`` and ``-shm`` sidecars but never changes the main file.
    """

    resolved = _require_claim(path, claim)
    role = _role(history)
    stamp = _stamp(now)
    cut_at = encode_utc(now)
    try:
        source = _open_read_only(resolved)
    except (OSError, sqlite3.Error) as error:
        raise _backup_failed(role, resolved, error, reading=True) from error
    try:
        try:
            # Keep the row counts and the copy on the same committed snapshot.
            source.execute("BEGIN")
            # A backup in place, an older or unusable source refuses typed.
            _validate_reader_contract(source, history=history)
            counts = _row_counts(source, _tables(source))
            instance_id = None if history else ledger_instance_id(source)
        except DatabaseAdmissionError:
            raise
        except (OSError, sqlite3.Error) as error:
            raise _backup_failed(role, resolved, error, reading=True) from error
        try:
            kind = "archive" if archive else f"backup-g{_next_generation(resolved, other)}"
            name = resolved.with_name(f"{resolved.name}.{kind}-{stamp}")
            expected = dict(counts)
            if not history:
                expected["ledger_lineage"] += 1

            def finish(copy: sqlite3.Connection) -> None:
                if not history:
                    record_backup_cut(copy, cut_at)
                _verify_backup(copy, history=history, expected=expected,
                               instance_id=instance_id, cut_at=cut_at)

            return publish_verified_copy(
                source,
                resolved.with_name(f"{resolved.name}.backup-{secrets.token_hex(8)}.tmp"),
                finish,
                lambda: name,
            )
        except DatabaseAdmissionError:
            raise
        except (_BackupVerificationFailed, OSError, sqlite3.Error) as error:
            raise _backup_failed(role, resolved, error) from error
    finally:
        source.close()


def _verify_backup(
    copy: sqlite3.Connection,
    *,
    history: bool,
    expected: dict[str, int],
    instance_id: str | None,
    cut_at: str,
) -> None:
    fault = _content_fault(copy)
    if fault == "integrity":
        raise _BackupVerificationFailed("the backup failed its integrity check")
    if fault == "foreign-keys":
        raise _ForeignKeyViolations("the backup failed its foreign key check")
    stamped = False
    try:
        _validate_reader_contract(copy, history=history)
    except LedgerIsBackup:
        # Expected: the backup's cut names its own instance.
        stamped = not history
    except DatabaseAdmissionError as error:
        raise _BackupVerificationFailed(
            "the backup does not classify as a current database of its role"
        ) from error
    if stamped == history:
        raise _BackupVerificationFailed("the backup does not record its own cut")
    if _row_counts(copy, expected) != expected or set(_tables(copy)) != set(expected):
        raise _BackupVerificationFailed("the backup row counts differ from the source")
    if not history and not has_backup_cut(copy, instance_id, cut_at):
        raise _BackupVerificationFailed("the backup's cut does not name its own instance")


# --- rotation ----------------------------------------------------------------


def rotate_backups(
    path: str | Path, *, claim: DatabaseClaim, keep: int, protect: Collection[Path],
) -> BackupRotation:
    """Remove the oldest maintenance backups beyond ``keep``, never a ``protect`` path.

    ``claim`` must be this database's held exclusive maintenance claim. The
    population is regular files in the maintenance grammar. Legacy names
    retain their exact main spelling requirement. Exclude protected live paths.
    A failed removal or listing is reported, never raised.
    """

    if keep < 1:
        raise ValueError("rotation keeps at least one backup")
    resolved = _require_claim(path, claim)
    protected = {os.path.normcase(validate_database_path(kept)) for kept in protect}
    try:
        entries = list(os.scandir(resolved.parent))
    except OSError as error:
        return BackupRotation(unlisted=(resolved.parent, f"{type(error).__name__}: {error}"))
    others: list[tuple[int, datetime, Path]] = []
    for entry in entries:
        order = _maintenance_order(resolved.name, entry.name)
        if order is None or not _removable_spelling(resolved.name, entry.name, order[0]):
            continue
        if os.path.normcase(resolved.parent / entry.name) in protected:
            continue
        try:
            observed = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if not _regular_file(observed):
            continue
        others.append((*order, resolved.parent / entry.name))
    others.sort(reverse=True)
    removed: list[Path] = []
    failures: list[tuple[Path, str]] = []
    for _, _, candidate in others[keep:]:
        try:
            candidate.unlink()
        except OSError as error:
            failures.append((candidate, f"{type(error).__name__}: {error}"))
        else:
            removed.append(candidate)
    return BackupRotation(tuple(removed), tuple(failures))


# --- files NamiSync leaves beside a database -----------------------------------


# The writers that name a temporary ``<main>.<kind>-<16 lowercase hex>.tmp``
# beside their database, each under that same database's held exclusive claim
# for as long as the temporary exists: backup_database (also restore's
# pre-restore backup), create_database, restore_database and migration's
# _publish_backup. SQLite may leave a journal or WAL beside one.
_TEMPORARY = re.compile(
    r"\.(backup|create|restore|migration)-[0-9a-f]{16}\.tmp(?:-journal|-wal|-shm)?"
)
# migration._publish_backup's published name: source version and UTC stamp.
_MIGRATION_BACKUP = re.compile(r"\.backup-v([1-9][0-9]{0,5})-([0-9]{8}T[0-9]{12})Z")
_KEPT_FILE = re.compile(r"\.(archive|replaced-reset|replaced)-([0-9]{8}T[0-9]{12})Z(-journal|-wal|-shm)?")


@dataclass(frozen=True, slots=True)
class DatabaseTemporary:
    """A temporary of an interrupted NamiSync operation, never used again."""

    path: Path
    kind: str
    size: int
    deletion: str | None = None


@dataclass(frozen=True, slots=True)
class MigrationBackup:
    """A backup an update kept beside its database; nothing removes it."""

    path: Path
    role: str
    version: int
    at: datetime
    size: int


@dataclass(frozen=True, slots=True)
class MaintenanceBackup:
    """A file named as a maintenance backup; only restore's checks prove it is one."""

    path: Path
    at: datetime
    size: int
    generation: int = 0
    deletion: str | None = None


@dataclass(frozen=True, slots=True)
class DatabaseArchive:
    path: Path
    at: datetime
    size: int


@dataclass(frozen=True, slots=True)
class CurrentDatabaseFiles:
    """Separate file observations. A running writer may change either one."""

    size: int | Literal["missing", "unavailable"]
    mtime_ns: int | None
    wal_size: int | Literal["missing", "unavailable"]


def current_database_files(main: Path) -> CurrentDatabaseFiles:
    """Read only metadata for the Database page, independently of any check."""

    def observe(path: Path) -> os.stat_result | Literal["missing", "unavailable"]:
        try:
            info = path.lstat()
        except FileNotFoundError:
            return "missing"
        except OSError:
            return "unavailable"
        return info if _regular_file(info) else "unavailable"

    file = observe(main)
    wal = observe(_sidecar(main, "-wal"))
    modified = None if isinstance(file, str) else file.st_mtime_ns
    return CurrentDatabaseFiles(
        file if isinstance(file, str) else file.st_size,
        modified if modified is not None and 0 <= modified <= MAX_SIGNED_64 else None,
        wal if isinstance(wal, str) else wal.st_size,
    )


@dataclass(frozen=True, slots=True)
class DatabaseLeftovers:
    """NamiSync's own temporaries, backups and set-aside files beside one database.

    ``maintenance_backups`` is newest first. ``set_aside`` is what a restore or
    reset renamed aside, sidecars included. ``replacement`` is, only beside a
    missing database, the one set-aside main that may be its original.
    """

    role: str
    temporaries: tuple[DatabaseTemporary, ...] = ()
    migration_backups: tuple[MigrationBackup, ...] = ()
    maintenance_backups: tuple[MaintenanceBackup, ...] = ()
    archive_backups: tuple[DatabaseArchive, ...] = ()
    set_aside: tuple[Path, ...] = ()
    replacement: Path | None = None

    @property
    def archives(self) -> tuple[Path, ...]:
        return tuple(archive.path for archive in self.archive_backups)


def database_exists(path: str | Path, *, history: bool, other: Path) -> bool:
    """Whether a database's main is there, or its place is truly empty.

    The one reading of a missing main. ``DatabaseMissingError`` when files that
    may hold its records lie beside it: a live sidecar, or a main that a
    restore or reset renamed aside. Its facts name one set to copy back unless
    the match is in doubt, and call it restorable once no live sidecar is in a
    backup's way. A folder that is not there holds nothing; one that cannot be
    read raises its ``OSError``. Takes no claim and writes nothing.
    """

    main = Path(path)
    if _entry_exists(main):
        return True
    sidecars = tuple(
        sidecar for suffix in _SIDECARS if _entry_exists(sidecar := _sidecar(main, suffix))
    )
    try:
        files = _list_beside(main, history=history, other=other)
    except (FileNotFoundError, NotADirectoryError):
        return False
    if sidecars or any(not file.name.endswith(_SIDECARS) for file in files.set_aside):
        raise DatabaseMissingError(DatabaseFacts(
            files.role, restorable=not sidecars, path=main, peer_path=other,
            recovery_copies=_recovery_copies(main, files.replacement),
        ), sidecars)
    return False


def _entry_exists(path: Path) -> bool:
    # Unlike ``_exists``, an access error is raised, never read as absence.
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _recovery_copies(main: Path, kept: Path | None) -> tuple[tuple[Path, Path], ...]:
    """Only suggest a whole set that would overwrite no live sidecar."""
    if kept is None:
        return ()
    copies = []
    for suffix in _SIDECARS:
        source, destination = _sidecar(kept, suffix), _sidecar(main, suffix)
        try:
            observed = source.lstat()
        except FileNotFoundError:
            continue
        if not _regular_file(observed) or _exists(destination):
            return ()
        copies.append((source, destination))
    return (*copies, (kept, main))


def _deletion_token(path: Path, role: str, size: int) -> str | None:
    # Windows DirEntry.stat lacks the file index and link count. Never
    # rely on a timestamp, generation or recycled name for identity.
    info = path.lstat()
    if not _regular_file(info) or info.st_nlink != 1 or not info.st_ino or info.st_size != size:
        return None
    identity = (role, str(path), info.st_dev, info.st_ino, size, info.st_mtime_ns, info.st_birthtime_ns)
    return blake2s(ascii(identity).encode(), digest_size=16).hexdigest()


def find_database_leftovers(
    path: str | Path, *, history: bool, claim: DatabaseClaim, other: Path,
    for_deletion: bool = False,
) -> DatabaseLeftovers:
    """List the temporaries and backups beside one database, by name alone.

    ``claim`` must be this database's held claim, shared or exclusive. Every
    writer of such a temporary holds this database's exclusive claim for as
    long as its temporary exists and never reuses a name, and no exclusive
    claim is held beside any other, so each one listed belongs to an operation
    that was interrupted, for good. A shared claim, which refuses no ordinary
    work, is enough (the Data page); ``check`` lists under the exclusive one
    it already holds. Only regular files named in NamiSync's own grammar for
    this database's file name are listed, never a link, a directory or a file
    of the ``other`` database (whose custom name may match). None is opened, so
    a listed backup is not proven usable. A folder that cannot be listed raises
    its ``OSError``: that is not an empty one.
    """

    resolved = validate_database_path(path)
    if not claim.held or claim.path != claim_path(resolved):
        raise ValueError("listing leftovers requires this database's held claim")
    return _list_beside(resolved, history=history, other=other, for_deletion=for_deletion)


def _list_beside(
    resolved: Path, *, history: bool, other: Path, for_deletion: bool = False,
) -> DatabaseLeftovers:
    role = _role(history)
    prefix = os.path.normcase(resolved.name)
    kept = {
        os.path.normcase(f"{validate_database_path(other)}{suffix}")
        for suffix in ("", *_SIDECARS, ".claim")
    }
    temporaries: list[DatabaseTemporary] = []
    backups: list[MigrationBackup] = []
    maintenance: list[MaintenanceBackup] = []
    archives: list[DatabaseArchive] = []
    set_aside: list[Path] = []
    newest = ""
    replacement = None
    missing = not _exists(resolved)
    for entry in sorted(os.scandir(resolved.parent), key=lambda entry: entry.name):
        if os.path.normcase(entry.name[:len(resolved.name)]) != prefix:
            continue
        rest = entry.name[len(resolved.name):]
        temporary = _TEMPORARY.fullmatch(rest)
        migration = _MIGRATION_BACKUP.fullmatch(rest)
        copy = _KEPT_FILE.fullmatch(rest)
        order = _maintenance_order(resolved.name, entry.name)
        found = resolved.parent / entry.name
        if not (temporary or migration or order or copy) or os.path.normcase(found) in kept:
            continue
        try:
            observed = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        if not _regular_file(observed):
            continue
        if copy:
            try:
                at = datetime.strptime(copy[2], _STAMP).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if copy[1] != "archive":
                set_aside.append(found)
            if not copy[3]:
                if copy[1] == "archive":
                    archives.append(DatabaseArchive(found, at, observed.st_size))
                elif missing and copy[2] >= newest:
                    # Compare the fixed-width UTC stamps across both kinds. A
                    # tie or a sidecar naming the peer rules out this stamp.
                    conflict = copy[2] == newest or any(
                        os.path.normcase(f"{found}{suffix}") in kept for suffix in _SIDECARS
                    )
                    newest = copy[2]
                    replacement = None if conflict else found
            continue
        token = None
        if for_deletion and (
            temporary is not None or order is not None and _removable_spelling(resolved.name, entry.name, order[0])
        ):
            try:
                token = _deletion_token(found, role, observed.st_size)
            except OSError:
                pass  # Still list files whose identity could not be read.
        if temporary is not None:
            temporaries.append(DatabaseTemporary(found, temporary.group(1), observed.st_size, token))
            continue
        if order is not None:
            generation, at = order
            maintenance.append(MaintenanceBackup(found, at, observed.st_size, generation, token))
            continue
        try:
            at = datetime.strptime(migration[2], _STAMP).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        backups.append(MigrationBackup(
            found, role, int(migration.group(1)), at, observed.st_size,
        ))
    maintenance.sort(key=lambda item: (item.generation, item.at), reverse=True)
    return DatabaseLeftovers(
        role, tuple(temporaries), tuple(backups), tuple(maintenance), tuple(archives), tuple(set_aside),
        replacement,
    )


def delete_database_file(
    path: Path, token: str, *, history: bool, claim: DatabaseClaim, other: Path,
) -> bool:
    """Remove only the reviewed file if still eligible under the writer claim."""

    _require_claim(path, claim)
    files = find_database_leftovers(path, history=history, claim=claim, other=other, for_deletion=True)
    for item in (*files.maintenance_backups, *files.temporaries):
        if item.deletion is not None and item.deletion == token:
            if _deletion_token(item.path, files.role, item.size) != token:
                return False
            item.path.unlink()
            return True
    return False


# --- creation of a missing database --------------------------------------------


def create_database(
    path: str | Path, *, history: bool, claim: DatabaseClaim, now: datetime,
) -> Path:
    """Create the missing database of one role beside the other, by verified rename.

    ``claim`` must be this database's held exclusive maintenance claim and
    ``now`` read after both claims are held. A ledger gets a new instance id
    and one ``replaced-missing`` lineage row at ``now``, written in its
    creation transaction. The image ``<main>.create-<random>.tmp`` is created
    exclusively, verified, given the WAL header with no sidecars left, flushed
    and renamed into place, never replacing a file. Until that rename the
    database stays missing; a crash's temporary is never reused or removed.
    """

    resolved = _require_claim(path, claim)
    role = _role(history)
    at = encode_utc(now)
    instance_id = None if history else new_instance_id()
    image = resolved.with_name(f"{resolved.name}.create-{secrets.token_hex(8)}.tmp")
    try:
        # Created exclusively: cleanup below removes only what this call made.
        os.close(os.open(image, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except OSError as error:
        raise _not_created(role, resolved, error) from error
    try:
        _write_new_image(image, history=history, instance_id=instance_id, at=at)
        os.rename(image, resolved)
    except (OSError, sqlite3.Error, ValueError) as error:
        raise _not_created(role, resolved, error) from error
    finally:
        _remove_created(image)
    return resolved


def _write_new_image(
    image: Path, *, history: bool, instance_id: str | None, at: str | None,
) -> dict[str, int]:
    connection = sqlite3.connect(sqlite_uri(image) + "?mode=rw", uri=True, isolation_level=None)
    try:
        connection.execute("BEGIN IMMEDIATE")
        try:
            # The shipped statements, as fresh creation and migration build them.
            for statement in _schema_statements(history):
                connection.execute(statement)
            connection.executemany(
                "INSERT INTO schema_metadata(key, value) VALUES (?, ?)",
                _metadata_rows(history, instance_id),
            )
            if not history and at is not None:
                connection.execute(
                    "INSERT INTO ledger_lineage(kind, instance_id, at) "
                    "VALUES ('replaced-missing', NULL, ?)",
                    (at,),
                )
            connection.execute("COMMIT")
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise sqlite3.DatabaseError("new database failed its integrity check")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise sqlite3.DatabaseError("new database failed its foreign key check")
        _validate_reader_contract(connection, history=history)
        if not history and (
            ledger_instance_id(connection) != instance_id
            or connection.execute(
                "SELECT kind, instance_id, at FROM ledger_lineage"
            ).fetchall() != ([] if at is None else [("replaced-missing", None, at)])
        ):
            raise sqlite3.DatabaseError("new ledger lacks its instance or lineage boundary")
        counts = _row_counts(connection, _tables(connection))
        # Published by rename, it must carry the WAL header like every NamiSync
        # main; closing the converting connection removes its -wal and -shm.
        if connection.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
            raise sqlite3.OperationalError("SQLite refused WAL journal mode")
    finally:
        connection.close()
    left = [suffix for suffix in _SIDECARS if _exists(_sidecar(image, suffix))]
    if left:
        raise OSError(f"new database image left {', '.join(left)} beside it")
    with image.open("r+b") as written:
        os.fsync(written.fileno())
    return counts


def _not_created(role: str, path: Path, error: BaseException) -> DatabaseCreationFailed:
    return DatabaseCreationFailed(
        f"NamiSync could not create the missing {role} database {path} "
        f"({type(error).__name__}: {error}), so none was created. Check write access "
        "to that folder and its free space, then try again.",
        path,
    )


# --- restore -----------------------------------------------------------------


def _refused(
    reason: str, message: str, path: Path, facts: DatabaseFacts | None = None,
) -> DatabaseRestoreRefused:
    # The type says nothing changed; callers render that, not the message.
    return DatabaseRestoreRefused(reason, message, path, facts)


def _validate_restore_source(source: Path, *, history: bool) -> _SourceFacts:
    role = _role(history)
    unavailable = (
        f"The backup {source} cannot be read as a standalone {role} backup file"
    )
    try:
        if not stat.S_ISREG(source.stat().st_mode):
            raise _refused("backup-unavailable", f"{unavailable}: it is not a file.", source)
        # A published backup stands alone. A -wal or -journal beside it means
        # it is open or not a backup, and its committed state is not the file.
        for suffix in ("-wal", "-journal"):
            if _exists(_sidecar(source, suffix)):
                raise _refused(
                    "backup-unavailable",
                    f"{unavailable}: {source.name}{suffix} is beside it. Use a backup "
                    "file NamiSync wrote, with nothing open on it.",
                    source,
                )
    except OSError as error:
        raise _refused(
            "backup-unavailable", f"{unavailable} ({type(error).__name__}: {error}).", source,
        ) from error
    try:
        connection = _open_read_only(source, immutable=True)
    except sqlite3.Error as error:
        raise _refused(
            "backup-unavailable", f"{unavailable} ({type(error).__name__}: {error}).", source,
        ) from error
    try:
        fault = _content_fault(connection)
        if fault == "integrity":
            raise _refused(
                "backup-damaged",
                f"The backup {source} failed SQLite's integrity check, so it cannot be "
                "restored. Choose another backup.",
                source,
            )
        try:
            version = classify_database(connection, history=history)
        except DatabaseRoleMismatch as error:
            raise _refused(
                "backup-wrong-role",
                f"The backup {source} is not a {role} backup. Restore it as the "
                f"database of its own role, or choose a {role} backup.",
                source,
            ) from error
        except DatabaseNewerVersion as error:
            raise _refused(
                "backup-newer",
                f"The backup {source} was written by a newer NamiSync, so this version "
                "cannot restore it.",
                source,
            ) from error
        except SchemaResetRequired as error:
            raise _refused(
                "backup-unsupported",
                f"The backup {source} is not a {role} database this NamiSync can "
                "restore.",
                source,
            ) from error
        # A later older version classifies only as a frozen one a step
        # migrates from, so restore updates it in its image; 0.1.0's has no
        # backup cut and is refused.
        released = RELEASED_HISTORY_SCHEMA_VERSION if history else RELEASED_LEDGER_SCHEMA_VERSION
        if version == released:
            raise _refused(
                "backup-older",
                f"The file {source} is a NamiSync 0.1.0 {role} database ({role} "
                f"v{released}). Restore takes only backups of later versions, so it "
                "cannot restore this one. If it is the backup an update kept, it stays "
                "the way back to NamiSync 0.1.0.",
                source,
                DatabaseFacts(role),
            )
        # After classification, so a backup of another role or version is
        # named as that rather than as damaged.
        if fault == "foreign-keys":
            raise _refused(
                "backup-damaged",
                f"The backup {source} has rows that refer to rows that are not there "
                "(foreign key violations), so it cannot be restored. Choose another "
                "backup.",
                source,
            )
        cut_at = None if history else ledger_backup_cut(connection)
        if not history and cut_at is None:
            raise _refused(
                "backup-unstamped",
                f"The ledger file {source} does not record the backup it is, so NamiSync "
                "cannot tell when it was made. Restore a backup NamiSync wrote.",
                source,
            )
        counts = _row_counts(connection, _tables(connection))
        if history:
            return _SourceFacts(version, counts, (), None, None)
        return _SourceFacts(
            version, counts, _lineage(connection), ledger_instance_id(connection),
            decode_utc(cut_at),
        )
    except DatabaseRestoreRefused:
        raise
    except (sqlite3.Error, ValueError) as error:
        if is_damage(error):
            raise _refused(
                "backup-damaged",
                f"The backup {source} is damaged or is not a SQLite database "
                f"({type(error).__name__}: {error}). Choose another backup.",
                source,
            ) from error
        raise _refused(
            "backup-unavailable", f"{unavailable} ({type(error).__name__}: {error}).", source,
        ) from error
    finally:
        connection.close()


def _prepare_image(
    source: Path,
    image: Path,
    *,
    history: bool,
    facts: _SourceFacts,
    instance_id: str | None,
    write_ahead: bool,
) -> None:
    """Copy the backup into the image, update it, give a ledger its new id, verify, flush.

    A backup older than the current schema takes every step to it in the one
    transaction that also assigns the new id; each step checks its own
    post-conditions against the copy it starts from, and nothing of the image
    is committed unless all of them hold.
    """

    reader = _open_read_only(source, immutable=True)
    try:
        copy = sqlite3.connect(sqlite_uri(image) + "?mode=rw", uri=True, isolation_level=None)
        try:
            reader.backup(copy)
            if copy.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                raise sqlite3.OperationalError("restore image kept a write-ahead log")
            # The steps run with foreign keys off; the image's content check
            # proves the result.
            copy.execute("PRAGMA foreign_keys = OFF")
            copy.execute("BEGIN IMMEDIATE")
            try:
                current = HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION
                if facts.version != current:
                    _refusing_checks(
                        run_steps, copy, _role(history), facts.version, current,
                        MigrationContext(),
                    )
                if not history:
                    copy.execute(
                        "UPDATE schema_metadata SET value = ? WHERE key = 'instance_id'",
                        (instance_id,),
                    )
                copy.execute("COMMIT")
            except BaseException:
                if copy.in_transaction:
                    copy.execute("ROLLBACK")
                raise
            _refusing_checks(
                _verify_image, copy, history=history, facts=facts, instance_id=instance_id,
            )
        finally:
            copy.close()
    finally:
        reader.close()
    if write_ahead:
        # Published by rename, it must carry the WAL header like every NamiSync
        # main; closing the converting connection removes its -wal and -shm.
        copy = sqlite3.connect(sqlite_uri(image) + "?mode=rw", uri=True, isolation_level=None)
        try:
            if copy.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
                raise sqlite3.OperationalError("SQLite refused WAL journal mode")
        finally:
            copy.close()
        left = [suffix for suffix in _SIDECARS if _exists(_sidecar(image, suffix))]
        if left:
            raise OSError(f"restore image left {', '.join(left)} beside it")
    with image.open("r+b") as written:
        os.fsync(written.fileno())


class _ImageRefused(Exception):
    """A step's post-condition or the image's own verification failed.

    Deterministic for this backup and this version, unlike a failed write:
    no space or access change makes a retry succeed.
    """


def _refusing_checks(check: Callable[..., None], *arguments, **keywords) -> None:
    """Run ``check``; a failed check (a DatabaseError SQLite itself did not raise) refuses the image."""

    try:
        check(*arguments, **keywords)
    except sqlite3.DatabaseError as error:
        # SQLite's own errors carry their result code; NamiSync's checks raise
        # without one.
        if getattr(error, "sqlite_errorcode", None) is None:
            raise _ImageRefused(str(error)) from error
        raise


def _verify_image(
    copy: sqlite3.Connection, *, history: bool, facts: _SourceFacts, instance_id: str | None,
) -> None:
    fault = _content_fault(copy)
    if fault == "integrity":
        raise sqlite3.DatabaseError("restore image failed its integrity check")
    if fault == "foreign-keys":
        raise sqlite3.DatabaseError("restore image failed its foreign key check")
    # The full current reader contract; a ledger is no longer a backup.
    _validate_reader_contract(copy, history=history)
    # The current contract above pins exactly which tables an upgrade added.
    counts = _row_counts(copy, _tables(copy))
    if counts != _expected_counts(facts.counts, counts):
        raise sqlite3.DatabaseError("restore image row counts differ from the backup")
    if not history and (
        _lineage(copy) != facts.lineage
        or ledger_instance_id(copy) != instance_id
        or copy.execute(
            "SELECT count(*) FROM ledger_lineage WHERE instance_id = ?", (instance_id,),
        ).fetchone()[0]
    ):
        raise sqlite3.DatabaseError("restore image lineage differs from the backup")


def _copy_progress(status: int, remaining: int, total: int) -> None:
    # Called after every step, the final one included; a lock refusal aborts
    # the copy, which rolls the destination's transaction back.
    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        raise _CopyBusy()


def _copy_into_place(image: Path, path: Path) -> None:
    """Overwrite the live database with the image in one destination transaction.

    The SQLite backup API holds the destination's write lock from the first
    step and commits at the end; readers keep their snapshots meanwhile, and
    the destination keeps WAL mode, its file and its pinned handles.
    """

    reader = _open_read_only(image)
    try:
        destination = sqlite3.connect(
            sqlite_uri(path) + "?mode=rw", uri=True, timeout=0, isolation_level=None,
        )
        try:
            reader.backup(destination, pages=_COPY_PAGES, progress=_copy_progress)
        finally:
            destination.close()
    finally:
        reader.close()


def _set_aside(path: Path, replaced: Path, moved: list[tuple[Path, Path]]) -> None:
    """Remove the main first so admission never sees it without its WAL."""

    os.rename(path, replaced)
    moved.append((path, replaced))
    for suffix in _SIDECARS:
        sidecar = _sidecar(path, suffix)
        if _exists(sidecar):
            destination = _sidecar(replaced, suffix)
            os.rename(sidecar, destination)
            moved.append((sidecar, destination))


def _confirm(path: Path, *, history: bool) -> tuple[str | None, dict[str, int]]:
    """Read the published database cold: the contract, a ledger's id, row counts.

    History has no instance id, so its row counts are what tell the restored
    content from the database it replaced.
    """

    def inspect(connection: sqlite3.Connection) -> tuple[str | None, dict[str, int]]:
        _validate_reader_contract(connection, history=history)
        return (
            None if history else ledger_instance_id(connection),
            _row_counts(connection, _tables(connection)),
        )

    return _read_cold(path, inspect)


def _remove_created(image: Path) -> None:
    for leftover in (image, *(_sidecar(image, suffix) for suffix in _SIDECARS)):
        try:
            leftover.unlink(missing_ok=True)
        except OSError:
            pass


def restore_database(
    path: str | Path,
    backup: str | Path,
    *,
    history: bool,
    claim: DatabaseClaim,
    now: datetime,
    held_open: bool = False,
    other: Path,
) -> DatabaseRestore:
    """Replace one database with a verified image of a backup, updated if older.

    ``now`` must be read after both maintenance claims are held. A backup at
    a version after 0.1.0's but older than the current one is validated at its
    own version, then updated in the image (never in its own file), with no
    migration backup. A ledger image gets a new instance id and keeps every
    lineage row of the backup.
    A database that checks ``ok`` is backed up first and overwritten in place;
    any other (failing admission, or with foreign key violations, which no
    backup would restore) is renamed aside with its sidecars, kept, once no
    other handle is open on it; a missing one is simply published.
    ``held_open`` is the caller's word that this process keeps the database
    open: a database that would be renamed aside is then refused as
    ``target-held-open``, since no wait or retry here can close it.
    Refusals change nothing. A failure after the point of no return is
    reported as unconfirmed, never as unchanged.
    """

    resolved = _require_claim(path, claim)
    stamp = _stamp(now)
    source = Path(os.path.abspath(backup))
    facts = _validate_restore_source(source, history=history)

    target = _replacement_target(resolved, history=history, claim=claim, held_open=held_open, other=other)
    kept, kept_as, instance_id, source_moved = _publish_replacement(
        resolved, target, history=history, claim=claim, now=now, other=other,
        source=source, facts=facts, stamp=stamp,
    )
    current = HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION
    return DatabaseRestore(
        target.role, source, kept, kept_as, instance_id, facts.instance_id, facts.cut_at,
        None if facts.version == current else facts.version,
        kept if kept_as == "replaced" and source_moved else None,
    )


def _replacement_target(
    resolved: Path, *, history: bool, claim: DatabaseClaim, held_open: bool = False,
    other: Path, reset: bool = False,
) -> DatabaseCheck:
    role = _role(history)
    target = check_database(resolved, history=history, claim=claim, other=other)
    if target.state is DatabaseCheckState.WRONG_ROLE:
        raise _refused(
            "target-wrong-role",
            f"The {role} database path {resolved} holds a database of another role; "
            "the database paths look swapped.",
            resolved,
            None if reset else DatabaseFacts(role, cause=DatabaseCause.SWAPPED, restoring=True),
        )
    if target.state is DatabaseCheckState.MISSING and target.problems:
        raise _refused(
            "target-inconsistent",
            f"The {role} database {resolved} is missing but its sidecars are present "
            f"({'; '.join(target.problems)}).",
            resolved, target.facts,
        )
    if target.state is DatabaseCheckState.UNAVAILABLE:
        action = "reset" if reset else "restored"
        raise DatabaseRestoreFailed(
            f"The {role} database {resolved} could not be read "
            f"({'; '.join(target.problems)}), so nothing was {action}. Check access to "
            "it, close other NamiSync windows and commands, then try again.",
            resolved, unconfirmed=False,
        )
    if reset:
        if target.state is DatabaseCheckState.MISSING:
            raise _refused(
                "target-missing",
                f"There is no {role} database at {resolved}. Nothing to reset.", resolved,
                target.facts,
            )
        if target.state is DatabaseCheckState.NEWER:
            raise _refused(
                "target-newer", f"Use the newer NamiSync that wrote the {role} database.", resolved,
            )
        if target.state is DatabaseCheckState.OLDER and not target.problems:
            raise _refused(
                f"{role}-older", f"The {role} database reads cleanly. Update it before resetting it.",
                resolved, DatabaseFacts(role),
            )
        require_no_open_handles(resolved)
    elif target.state not in (DatabaseCheckState.MISSING, DatabaseCheckState.OK):
        if held_open:
            raise _refused(
                "target-held-open",
                f"The {role} database {resolved} did not pass its check, so restoring "
                "moves its files aside first, and NamiSync cannot do that while it has "
                "the database open. Close NamiSync, then restore this backup from the "
                "command line.",
                resolved,
            )
        # Renaming needs every other handle closed; refuse before any write.
        require_no_open_handles(resolved)
    return target


def _reset_token(path: Path, role: str, state: DatabaseCheckState) -> str:
    # Readers can change the shared-memory index without changing any data.
    files = tuple(_read_artifact(_sidecar(path, suffix)) for suffix in ("", "-wal", "-journal"))
    return blake2s(ascii((role, str(path), state, files)).encode(), digest_size=16).hexdigest()


def _review_reset(path: Path, *, history: bool, claim: DatabaseClaim, other: Path) -> ResetReview:
    resolved = _require_claim(path, claim)
    target = _replacement_target(resolved, history=history, claim=claim, reset=True, other=other)

    def counts(connection: sqlite3.Connection) -> dict[str, int]:
        if history:
            return {"runs": connection.execute("SELECT count(*) FROM history_runs").fetchone()[0]}
        locations, pairings, rows, baselines = connection.execute(
            "SELECT (SELECT count(*) FROM locations), (SELECT count(*) FROM mappings), "
            "count(*), count(content_algorithm) FROM inventory"
        ).fetchone()
        return {
            "locations": locations, "inventory_rows": rows, "pairings": pairings,
            "baselines": baselines,
        }

    token = _reset_token(resolved, target.role, target.state)
    held = None
    if target.state not in (DatabaseCheckState.DAMAGED, DatabaseCheckState.UNSUPPORTED):
        try:
            held = _read_cold(resolved, counts)
        except sqlite3.Error:
            if target.state is DatabaseCheckState.OK:
                raise
    return ResetReview(target.role, resolved, target.state, target.problems, held, token)


def reset_database(
    path: Path, confirm: Callable[[ResetReview], str | None], *,
    history: bool, claim: DatabaseClaim, now: datetime, other: Path,
) -> DatabaseReset | None:
    """Only publish if the caller confirms this review under the same claim."""

    review = _review_reset(path, history=history, claim=claim, other=other)
    token = confirm(review)
    if token is None:
        return None
    path = review.path
    require_no_open_handles(path)
    if token != review.token or token != _reset_token(path, review.role, review.state):
        raise _refused(
            "changed", "The database no longer matches the reset review. Review it again.", path,
        )
    kept, kept_as, instance_id, _ = _publish_replacement(
        path, review, history=history, claim=claim, now=now, other=other,
        source=None, facts=None, stamp=_stamp(now),
    )
    assert kept is not None and kept_as is not None
    return DatabaseReset(review.role, kept, kept_as, instance_id)


def _publish_replacement(
    resolved: Path, target: DatabaseCheck | ResetReview, *, history: bool,
    claim: DatabaseClaim, now: datetime, other: Path,
    source: Path | None, facts: _SourceFacts | None, stamp: str,
) -> tuple[Path | None, str | None, str | None, bool]:
    """Publish a verified backup image or, for reset, an empty image."""

    role = target.role
    reset = source is None
    in_place = target.state is DatabaseCheckState.OK
    missing = target.state is DatabaseCheckState.MISSING
    backup_kept: Path | None = None
    if in_place:
        read_only = []
        for suffix in ("", *_SIDECARS):
            file = _sidecar(resolved, suffix)
            if suffix and not _exists(file):
                continue
            if file.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY:
                read_only.append(str(file))
        if read_only:
            raise _refused(
                "target-read-only",
                f"Clear the read-only attribute on these {role} database files and try again: "
                f"{', '.join(read_only)}.",
                resolved,
            )
        # No backup, no change. Not followed by rotation, so a restore never
        # removes its own source.
        backup_kept = backup_database(
            resolved, history=history, claim=claim, now=now, other=other, archive=reset,
        )
    kept = backup_kept
    kept_as = ("archive" if reset else "backup") if in_place else None

    instance_id = None if history else new_instance_id()
    source_moved = False
    image = resolved.with_name(f"{resolved.name}.restore-{secrets.token_hex(8)}.tmp")
    try:
        # Created exclusively: cleanup below removes only what this call made.
        os.close(os.open(image, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except OSError as error:
        raise _not_restored(role, resolved, source, backup_kept, error) from error
    try:
        try:
            if source is None:
                expected = _write_new_image(image, history=history, instance_id=instance_id, at=None)
            else:
                assert facts is not None
                _prepare_image(
                    source, image, history=history, facts=facts,
                    instance_id=instance_id, write_ahead=not in_place,
                )
                expected = facts.counts
        except _ImageRefused as error:
            assert source is not None and facts is not None
            raise _not_updated(
                role, resolved, source, facts.version, history, backup_kept, error,
            ) from error
        except (OSError, sqlite3.Error, ValueError) as error:
            raise _not_restored(role, resolved, source, backup_kept, error) from error
        if in_place:
            try:
                _copy_into_place(image, resolved)
            except _CopyBusy as error:
                action = "reset" if reset else "restored"
                raise DatabaseRestoreInUse(
                    f"Database {resolved} is in use by another process, so nothing was "
                    f"{action}. Close other NamiSync windows and commands, then try again.",
                    resolved, kept=backup_kept,
                ) from error
            except Exception as error:
                # Any other failure, the final committed step's included, may
                # follow the commit.
                raise _unconfirmed(role, resolved, source, kept, error) from error
        elif missing:
            try:
                os.rename(image, resolved)
            except OSError as error:
                raise _not_restored(role, resolved, source, None, error) from error
        else:
            prefix = "replaced-reset" if reset else "replaced"
            replaced = resolved.with_name(f"{resolved.name}.{prefix}-{stamp}")
            moved: list[tuple[Path, Path]] = []
            # Again right before the renames: a process that opened the
            # database while the image was prepared would split the set.
            require_no_open_handles(resolved)
            # A backup moved into place and named as its own source: setting
            # the database aside moves the backup's only copy.
            try:
                source_moved = source is not None and os.path.samefile(source, resolved)
            except OSError:
                source_moved = False
            try:
                _set_aside(resolved, replaced, moved)
            except OSError as error:
                # Never put the main back unless every sidecar is back first.
                try:
                    while moved:
                        original, aside = moved[-1]
                        os.rename(aside, original)
                        moved.pop()
                except OSError as rollback:
                    raise _rollback_failed(role, resolved, source, moved, rollback) from rollback
                raise _not_restored(role, resolved, source, None, error) from error
            kept, kept_as = replaced, "replaced"
            # Observed, not predicted: a hard link to the backup keeps it at
            # its own name, so only a source now gone was moved.
            source_moved = source_moved and not os.path.lexists(source)
            try:
                os.rename(image, resolved)
            except OSError as error:
                raise _unconfirmed(role, resolved, source, kept, error) from error
        try:
            confirmed_id, confirmed_counts = _confirm(resolved, history=history)
        except (DatabaseAdmissionError, OSError, sqlite3.Error, ValueError) as error:
            raise _unconfirmed(role, resolved, source, kept, error) from error
        if confirmed_id != instance_id or confirmed_counts != _expected_counts(expected, confirmed_counts):
            raise _unconfirmed(
                role, resolved, source, kept,
                ValueError("the database read back is not empty" if reset else
                           "the database read back is not the restored content"),
            )
    finally:
        _remove_created(image)
    return kept, kept_as, instance_id, source_moved


def _not_updated(
    role: str, path: Path, source: Path, version: int, history: bool,
    backup: Path | None, error: BaseException,
) -> DatabaseRestoreFailed:
    current = HISTORY_SCHEMA_VERSION if history else LEDGER_SCHEMA_VERSION
    what = (
        f"NamiSync could not update the backup {source} from {role} v{version} to "
        "this version's format"
        if version != current
        else f"The restored copy of the backup {source} failed NamiSync's checks"
    )
    return DatabaseRestoreFailed(
        f"{what} ({error}), so nothing was restored and the {role} database {path} "
        "was not changed. This does not depend on space or access, so trying again "
        "gives the same result. Keep the backup file and report this problem; "
        "another backup may restore meanwhile.",
        path, unconfirmed=False, kept=backup,
    )


def _not_restored(
    role: str, path: Path, source: Path | None, backup: Path | None, error: BaseException,
) -> DatabaseRestoreFailed:
    action = (
        f"restore the {role} database {path} from {source}" if source else f"reset the {role} database {path}"
    )
    past = "restored" if source else "reset"
    return DatabaseRestoreFailed(
        f"NamiSync could not {action} "
        f"({type(error).__name__}: {error}), so nothing was {past}. Check write "
        "access to the database folder and its free space, then try again.",
        path, unconfirmed=False, kept=backup,
    )


def _replacement_action(role: str, path: Path, source: Path | None) -> str:
    if source is None:
        return f"Resetting the {role} database {path}"
    return f"Restoring the {role} database {path} from {source}"


def _unconfirmed(
    role: str, path: Path, source: Path | None, kept: Path | None, error: BaseException,
) -> DatabaseRestoreFailed:
    return DatabaseRestoreFailed(
        f"{_replacement_action(role, path, source)} could not be confirmed "
        f"({type(error).__name__}: {error}).",
        path, unconfirmed=True, kept=kept, facts=DatabaseFacts(role),
    )


def _rollback_failed(
    role: str, path: Path, source: Path | None, moved: list[tuple[Path, Path]], error: BaseException,
) -> DatabaseRestoreFailed:
    locations = dict(moved)
    files = [locations[path]]
    for suffix in _SIDECARS:
        sidecar = _sidecar(path, suffix)
        if sidecar in locations or _exists(sidecar):
            files.append(locations.get(sidecar, sidecar))
    return DatabaseRestoreFailed(
        f"{_replacement_action(role, path, source)} stopped partway. NamiSync could not "
        f"put the files back ({type(error).__name__}: {error}). The files are now at "
        f"{', '.join(map(str, files))}.",
        path, unconfirmed=True, kept=locations[path],
        facts=DatabaseFacts(role, cause=DatabaseCause.SET_ASIDE_INCOMPLETE),
    )
