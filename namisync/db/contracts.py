"""No-write probes for published ledger and history role contracts."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
import hashlib
import os
import sqlite3
import stat
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from time import sleep
from typing import Callable, Iterator, TypeVar

from .schema import (
    DatabaseAdmissionError,
    DatabaseFacts,
    DatabaseMigrationRequired,
    DatabaseNewerVersion,
    DatabaseRoleMismatch,
    LedgerIsBackup,
    SchemaResetRequired,
    validate_history_reader_contract,
    validate_ledger_reader_contract,
)
from .connections import (
    DEFAULT_BUSY_TIMEOUT_MS,
    connect_history_reader,
    connect_history_writer,
    connect_ledger_reader,
    connect_ledger_writer,
    is_sqlite_busy,
    sqlite_uri,
    validate_database_path,
)


_ContractValidator = Callable[[sqlite3.Connection], None]
_ArtifactStamp = tuple[int, int, int, int, int]
_CONTENT_SUFFIXES = ("", "-wal")
_ValidationResult = TypeVar("_ValidationResult")
DATABASE_BUSY_DIRECTION = (
    "Database files changed during validation. Wait for other database activity "
    "to settle, then retry."
)
DATABASE_UNAVAILABLE_DIRECTION = (
    "Database files could not be safely read. Check access permissions and the "
    "database files and sidecars; preserve them for inspection before retrying."
)


class DatabaseArtifactsChanged(OSError):
    """Observed artifact drift, rather than a schema or access failure."""


class DatabaseBusyError(DatabaseAdmissionError):
    """Persistent artifact drift or a SQLite lock prevented admission."""

    reason = "database-busy"

    @classmethod
    def locked(cls, path: Path) -> DatabaseBusyError:
        return cls(f"Database {path} is busy. Wait for other work to finish, then retry.")


class DatabaseJournalError(DatabaseAdmissionError):
    """A rollback journal requires inspection before SQLite may open the database."""

    reason = "inconsistent-pair"


class DatabaseDamagedError(DatabaseAdmissionError):
    """Stable SQLite damage requires preservation, not a database-pair reset."""

    reason = "database-damaged"


class DatabaseMissingError(DatabaseAdmissionError):
    """A main is missing, but files that may hold its records lie beside it.

    ``sidecars`` are the live SQLite ones left without it; with none, only
    originals that an interrupted or finished replacement kept lie there.
    """

    reason = "inconsistent-pair"

    def __init__(self, facts: DatabaseFacts, sidecars: tuple[Path, ...]) -> None:
        super().__init__(
            f"The {facts.role} database is missing at {facts.path}, but files beside it "
            "may hold its records.",
            facts=facts,
        )
        self.sidecars = sidecars


def is_damage(error: BaseException) -> bool:
    """Whether an error reading a database says that its contents are damaged.

    The one classifier for admission, maintenance and updates. SQLite's codes
    say so, except for text CPython cannot decode, which carries none: a value
    is an OperationalError, SQLite's own message naming it a UnicodeDecodeError.
    """

    if isinstance(error, UnicodeDecodeError):
        return True
    if isinstance(error, sqlite3.OperationalError) and not hasattr(error, "sqlite_errorcode"):
        return str(error).startswith("Could not decode to UTF-8 column ")
    return (getattr(error, "sqlite_errorcode", 0) & 0xFF) in (
        sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB,
    )


def retry_database_validation(operation: Callable[[], _ValidationResult]) -> _ValidationResult:
    """Retry a complete, effect-free validation; never retry failed cleanup."""

    for attempt in range(3):
        try:
            return operation()
        except DatabaseArtifactsChanged as error:
            if getattr(error, "__notes__", ()):
                raise DatabaseAdmissionError(DATABASE_UNAVAILABLE_DIRECTION) from error
            if attempt == 2:
                raise DatabaseBusyError(DATABASE_BUSY_DIRECTION) from error
            sleep(0.01)
    raise AssertionError("unreachable validation retry")


class DatabaseConnectionOwner:
    """Keep an admitted database open while its live SQLite users come and go."""

    def __init__(self, path: str | Path, *, history: bool) -> None:
        self.path = validate_database_path(path)
        self.history = history
        self._lock = RLock()
        require_database_file_contract(self.path, history=history)
        self._identity = self._main_identity()
        connect = connect_history_reader if history else connect_ledger_reader
        self._connection = connect(self.path)
        self._closed = False
        try:
            self.validate()
        except BaseException:
            self._connection.close()
            raise

    def _main_identity(self) -> tuple[int, int, int]:
        value = self.path.lstat()
        if not stat.S_ISREG(value.st_mode):
            raise DatabaseAdmissionError("owned database main is not a regular file")
        return value.st_dev, value.st_ino, value.st_mode

    def require_role(self, path: str | Path, *, history: bool) -> None:
        if validate_database_path(path) != self.path or history != self.history:
            raise ValueError("database owner does not match the requested path and role")

    def _validate_connection(self, connection: sqlite3.Connection) -> None:
        validator = (
            validate_history_reader_contract if self.history else
            validate_ledger_reader_contract
        )
        connection.execute("BEGIN")
        try:
            validator(connection)
        finally:
            connection.rollback()

    def validate(self) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("database connection owner is closed")
            try:
                require_no_journal(self.path)
                if self._main_identity() != self._identity:
                    raise DatabaseAdmissionError("owned database main was replaced")
                self._validate_connection(self._connection)
                require_no_journal(self.path)
                if self._main_identity() != self._identity:
                    raise DatabaseAdmissionError("owned database main was replaced")
            except (
                SchemaResetRequired, DatabaseMigrationRequired, DatabaseNewerVersion,
                DatabaseRoleMismatch, LedgerIsBackup, DatabaseJournalError,
            ):
                raise
            except (OSError, sqlite3.Error) as error:
                if is_sqlite_busy(error):
                    raise DatabaseBusyError.locked(self.path) from error
                raise DatabaseAdmissionError(DATABASE_UNAVAILABLE_DIRECTION) from error

    def _open(
        self, path: str | Path, *, readonly: bool, busy_timeout_ms: int,
    ) -> sqlite3.Connection:
        self.require_role(path, history=self.history)
        with self._lock:
            self.validate()
            connect = (
                (connect_history_reader if readonly else connect_history_writer)
                if self.history else
                (connect_ledger_reader if readonly else connect_ledger_writer)
            )
            connection = connect(self.path, busy_timeout_ms=busy_timeout_ms)
            try:
                self._validate_connection(connection)
            except BaseException:
                connection.close()
                raise
            return connection

    def open_reader(
        self, path: str | Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    ) -> sqlite3.Connection:
        return self._open(path, readonly=True, busy_timeout_ms=busy_timeout_ms)

    def open_writer(
        self, path: str | Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
    ) -> sqlite3.Connection:
        return self._open(path, readonly=False, busy_timeout_ms=busy_timeout_ms)

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._closed = True


@dataclass(frozen=True, slots=True)
class _ArtifactEvidence:
    stamp: _ArtifactStamp
    digest: bytes


@dataclass(frozen=True, slots=True)
class DatabaseFileEvidence:
    """Ephemeral preflight observations, not a lease over subsequent SQLite use."""

    path: Path
    artifacts: tuple[_ArtifactEvidence | None, ...]
    shm_identity: tuple[int, int] | None

    def unchanged(self) -> bool:
        try:
            self.require_unchanged()
        except (OSError, DatabaseJournalError):
            return False
        return True

    def require_unchanged(self) -> None:
        if _snapshot_artifacts(self.path, expected=self.artifacts) != self:
            raise DatabaseArtifactsChanged("database artifacts changed during validation")


def _entry_stat(path: Path) -> os.stat_result | None:
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def database_artifacts_present(path: Path) -> bool:
    """Distinguish truly fresh paths without treating access errors as absence."""

    return any(
        _entry_stat(Path(f"{path}{suffix}")) is not None
        for suffix in (*_CONTENT_SUFFIXES, "-shm", "-journal")
    )


def require_no_journal(path: Path) -> None:
    journal = Path(f"{path}-journal")
    if _entry_stat(journal) is not None:
        raise DatabaseJournalError(f"A rollback journal is present at {journal}.")


def _shm_identity(path: Path) -> tuple[int, int] | None:
    # SQLite rebuilds this index from WAL. Reading its lock bytes can fail
    # beside a writer even when the committed snapshot is fully readable.
    value = _entry_stat(Path(f"{path}-shm"))
    if value is None:
        return None
    if not stat.S_ISREG(value.st_mode):
        raise OSError("database shared memory is not a regular file")
    return value.st_dev, value.st_ino


def _stamp(value: os.stat_result) -> _ArtifactStamp:
    return (value.st_dev, value.st_ino, value.st_mode, value.st_size, value.st_mtime_ns)


@contextmanager
def _cleanup_on_exit(cleanup: Callable[[], None], failure_note: str) -> Iterator[None]:
    try:
        yield
    except BaseException as error:
        try:
            cleanup()
        except BaseException as cleanup_error:
            if isinstance(error, Exception) and not isinstance(cleanup_error, Exception):
                raise
            error.add_note(failure_note)
        raise
    else:
        cleanup()


def _read_artifact(
    path: Path, destination: Path | None = None, *, expected: _ArtifactEvidence | None = None,
) -> _ArtifactEvidence | None:
    observed = _entry_stat(path)
    if observed is None:
        if expected is not None:
            raise DatabaseArtifactsChanged("database artifact disappeared before reading")
        return None
    if not stat.S_ISREG(observed.st_mode):
        raise OSError("database artifact is not a regular file")
    stamp = _stamp(observed)
    if expected is not None and stamp != expected.stamp:
        raise DatabaseArtifactsChanged("database artifact changed before reading")
    digest = hashlib.sha256()
    try:
        source = path.open("rb", buffering=0)
    except FileNotFoundError as error:
        raise DatabaseArtifactsChanged("database artifact disappeared before opening") from error
    with _cleanup_on_exit(source.close, "database artifact reader close was incomplete"):
        if _stamp(os.fstat(source.fileno())) != stamp:
            raise DatabaseArtifactsChanged("database artifact changed before reading")
        output = None if destination is None else destination.open("xb")
        with (
            nullcontext() if output is None else
            _cleanup_on_exit(output.close, "private database snapshot writer close was incomplete")
        ):
            remaining = observed.st_size
            while remaining:
                chunk = source.read(min(remaining, 1_048_576))
                if not chunk:
                    raise DatabaseArtifactsChanged("database artifact shrank while reading")
                digest.update(chunk)
                if output is not None:
                    output.write(chunk)
                remaining -= len(chunk)
            if source.read(1) or _stamp(os.fstat(source.fileno())) != stamp:
                raise DatabaseArtifactsChanged("database artifact changed while reading")
    current = _entry_stat(path)
    if current is None or _stamp(current) != stamp:
        raise DatabaseArtifactsChanged("database artifact pathname changed while reading")
    return _ArtifactEvidence(stamp, digest.digest())


def _snapshot_artifacts(
    path: Path, *, expected: tuple[_ArtifactEvidence | None, ...] | None = None,
) -> DatabaseFileEvidence:
    require_no_journal(path)
    shm_identity = _shm_identity(path)
    paths = tuple(Path(f"{path}{suffix}") for suffix in _CONTENT_SUFFIXES)
    evidence = tuple(
        None if expected is not None and expected[index] is None else
        _read_artifact(artifact, expected=None if expected is None else expected[index])
        for index, artifact in enumerate(paths)
    )
    if evidence[0] is None:
        raise OSError("database main file is missing")
    for artifact, recorded in zip(paths, evidence):
        current = _entry_stat(artifact)
        if (None if current is None else _stamp(current)) != (
            None if recorded is None else recorded.stamp
        ):
            raise DatabaseArtifactsChanged("database artifact membership changed while reading")
    if _shm_identity(path) != shm_identity:
        raise DatabaseArtifactsChanged("database shared memory changed while reading")
    require_no_journal(path)
    return DatabaseFileEvidence(path, evidence, shm_identity)


def require_database_file_contract(path: str | Path, *, history: bool) -> DatabaseFileEvidence:
    """Refuse unstable or incompatible artifacts before an ordinary SQLite open."""

    return retry_database_validation(lambda: probe_database_file_contract(path, history=history))


def probe_database_file_contract(path: str | Path, *, history: bool) -> DatabaseFileEvidence:
    """One cold attempt, so a pair can own retries including its final checks."""

    validator = validate_history_reader_contract if history else validate_ledger_reader_contract
    try:
        return _validate_file_contract(validate_database_path(path), validator)
    except (DatabaseArtifactsChanged, DatabaseAdmissionError):
        raise
    except (OSError, sqlite3.Error, ValueError) as error:
        if is_damage(error):
            role = "history" if history else "ledger"
            raise DatabaseDamagedError(
                f"The {role} database is corrupt or is not a SQLite database.",
                facts=DatabaseFacts(role),
            ) from error
        raise DatabaseAdmissionError(DATABASE_UNAVAILABLE_DIRECTION) from error


def _validate_file_contract(path: Path, validator: _ContractValidator) -> DatabaseFileEvidence:
    evidence = _snapshot_artifacts(path)
    try:
        _validate_observed_file(path, validator, evidence)
    except (sqlite3.Error, ValueError) as error:
        if getattr(error, "__notes__", ()):
            raise DatabaseAdmissionError(DATABASE_UNAVAILABLE_DIRECTION) from error
        evidence.require_unchanged()
        if is_sqlite_busy(error):
            raise DatabaseBusyError.locked(path) from error
        raise
    evidence.require_unchanged()
    return evidence


def _validate_observed_file(
    path: Path, validator: _ContractValidator, evidence: DatabaseFileEvidence,
) -> None:
    if evidence.artifacts[1] is None and evidence.shm_identity is None:
        require_no_journal(path)
        _validate_connection(path, validator, immutable=True)
    else:
        temporary = TemporaryDirectory(prefix="namisync-db-contract-", dir=path.parent)
        with _cleanup_on_exit(
            temporary.cleanup, f"private database snapshot cleanup was incomplete: {temporary.name}",
        ):
            snapshot = Path(temporary.name) / "database.db"
            # Source SHM is drift evidence only. SQLite builds its own private
            # index from the copied WAL, including when source SHM is absent.
            for suffix, expected in zip(_CONTENT_SUFFIXES, evidence.artifacts):
                if expected is not None and _read_artifact(
                    Path(f"{path}{suffix}"), Path(f"{snapshot}{suffix}"), expected=expected,
                ) != expected:
                    raise DatabaseArtifactsChanged("database snapshot differs from observed evidence")
            require_no_journal(path)
            _validate_connection(snapshot, validator, immutable=False)


def _validate_connection(path: Path, validator: _ContractValidator, *, immutable: bool) -> None:
    uri = sqlite_uri(path) + ("?mode=ro&immutable=1" if immutable else "?mode=ro")
    connection = sqlite3.connect(uri, uri=True, isolation_level=None)
    with _cleanup_on_exit(connection.close, "database validation connection close was incomplete"):
        connection.execute("PRAGMA query_only = ON")
        validator(connection)
