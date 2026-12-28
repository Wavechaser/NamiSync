"""Read-only contract checks and coordinated creation for the database pair."""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
import sqlite3
import stat
from typing import Iterator

from namisync.core.database_work import DatabaseWorkPhase, DatabaseWorkReporter
from namisync.core.place_identity import file_set_member, folder_uses_file, same_place
from namisync.core.session import SessionAdmissionRefused
from namisync.db.claims import (
    DATABASE_FILE_SUFFIXES,
    DatabaseClaim,
    DatabaseClaimRefused,
    MaintenanceClaims,
    acquire_existing_shared_claim,
    hold_maintenance_claims,
)
from namisync.db.connections import SQLITE_SIDECAR_SUFFIXES, is_unc_path, validate_database_path
from namisync.db.contracts import (
    DATABASE_UNAVAILABLE_DIRECTION,
    DatabaseArtifactsChanged,
    DatabaseBusyError,
    DatabaseConnectionOwner,
    DatabaseDamagedError,
    DatabaseFileEvidence,
    DatabaseJournalError,
    DatabaseMissingError,
    probe_database_file_contract,
    require_no_journal,
    retry_database_validation,
)
from namisync.db.maintenance import DatabaseCreationFailed, create_database, database_exists
from namisync.db.presets import PresetStore
from namisync.db.recovery import RECOVERY_NAME
from namisync.db.settings import SemanticSettingsStore
from namisync.db.migration import (
    DatabaseBackupFailed,
    DatabaseMigration,
    DatabaseMigrationFailed,
    migrate_database,
    require_no_open_handles,
)
from namisync.db.schema import (
    RELEASED_LEDGER_SCHEMA_VERSION,
    DatabaseAdmissionError,
    DatabaseFacts,
    DatabaseMigrationRequired,
    DatabaseNewerVersion,
    DatabaseRoleMismatch,
    LedgerIsBackup,
    PeerState,
    SchemaResetRequired,
    _initialize_reserved_history,
    _initialize_reserved_ledger,
)
from namisync.workflows._database_pair_native import (
    ArtifactNative,
    OwnedArtifactLease,
    WindowsArtifactNative,
)


DATABASE_OLDER = (
    "At least one database of this pair was written by an earlier version of "
    "NamiSync, so the pair must be updated before use."
)
_ARTIFACT_NATIVE: ArtifactNative = WindowsArtifactNative()


class DatabasePairState(StrEnum):
    FRESH = "fresh"
    READY = "ready"
    MIGRATION_REQUIRED = "migration-required"
    # One main file present and usable, the other absent with no sidecars:
    # only ``upgrade_database_pair`` creates the missing one.
    INCOMPLETE = "incomplete"
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class DatabasePairContract:
    """The pair's state and, unless it is fresh or ready, why.

    ``guidance`` states the condition. With ``facts`` the next step depends on
    the interface, which words it from them and ``reason``; without, the text
    is complete.
    """

    state: DatabasePairState
    reason: str | None = None
    facts: DatabaseFacts | None = None
    guidance: str | None = None


@dataclass(frozen=True, slots=True)
class MigratedDatabase:
    """One database this call migrated: its role, source version and backup."""

    role: str
    source_version: int
    backup: Path


@dataclass(frozen=True, slots=True)
class CreatedDatabase:
    """One missing database this call created: its role and path."""

    role: str
    path: Path


@dataclass(frozen=True, slots=True)
class DatabasePairUpgrade:
    """An upgrade's resulting contract, the databases it migrated and any it created."""

    contract: DatabasePairContract
    migrated: tuple[MigratedDatabase, ...] = ()
    created: tuple[CreatedDatabase, ...] = ()

    @property
    def backups(self) -> tuple[Path, ...]:
        return tuple(database.backup for database in self.migrated)


class DatabasePairInitializationError(RuntimeError):
    """A fresh pair could not be published and owned artifacts were retracted."""


class DatabasePairRefusedError(RuntimeError):
    """A mutating admission met a refused, not yet migrated or incomplete pair."""

    def __init__(self, contract: DatabasePairContract) -> None:
        if contract.state not in (
            DatabasePairState.REFUSED, DatabasePairState.MIGRATION_REQUIRED,
            DatabasePairState.INCOMPLETE,
        ):
            raise ValueError("database refusal requires a refused pair contract")
        super().__init__(
            f"database pair refused ({contract.reason}). {contract.guidance}"
        )
        self.contract = contract


DATABASE_MEMBERS = ("", *DATABASE_FILE_SUFFIXES)


class DatabasePlacement:
    """Names reserved by a pair. Recheck identity whenever using the names."""

    def __init__(
        self, ledger: Path, history: Path, settings: SemanticSettingsStore | None = None,
    ) -> None:
        # The stores resolve the parent, not a leaf undergoing atomic replacement.
        self.settings = (
            SemanticSettingsStore(ledger.parent / "settings.json") if settings is None else settings
        )
        self.presets = PresetStore(self.settings.path.parent / "presets.json")
        mains = (("ledger", ledger), ("history", history))
        folders = [ledger.parent]
        if not same_place(ledger.parent, history.parent):
            folders.append(history.parent)
        recovery = tuple(folder / RECOVERY_NAME for folder in folders)
        self.databases = (*mains, *(("recovery", path) for path in recovery))

        if same_place(ledger, history):
            raise ValueError("ledger and history databases must use distinct paths")
        for role, main, other_role, other in (
            ("history", history, "ledger", ledger), ("ledger", ledger, "history", history),
        ):
            suffix = file_set_member(main, other, DATABASE_FILE_SUFFIXES)
            if suffix is not None:
                raise ValueError(
                    f"the {role} database path {main} is the {other_role} database's "
                    f"{suffix} file; the ledger and history databases must use distinct "
                    "paths, neither one the other's path with .claim, -wal, -shm or "
                    "-journal added"
                )
            for store in recovery:
                if (file_set_member(main, store, DATABASE_MEMBERS) is not None
                        or file_set_member(store, main, DATABASE_FILE_SUFFIXES) is not None):
                    raise ValueError("ledger and history must be distinct from the recovery database")
        if self.database_file(self.settings.path) is not None:
            raise ValueError("semantic settings must use a path distinct from both databases")

        # Exact Presets conflicts are local to Presets. Creating a directory
        # at that name, however, would obstruct the store on first use.
        companions = (self.settings.path, self.presets.path)
        for path in companions:
            if not any(same_place(path.parent, folder) for folder in folders):
                folders.append(path.parent)
        if len(folders) > 1:
            for folder in folders:
                for role, main in self.databases:
                    if folder_uses_file(folder, main, DATABASE_MEMBERS):
                        raise ValueError(f"{folder} uses a file of the {role} database as a folder")
                for path in companions:
                    if folder_uses_file(folder, path, ("",)):
                        raise ValueError(f"{folder} uses {path} as a folder")
        # Even a loopback share can fail WAL initialization after reservation.
        if is_unc_path(ledger) or is_unc_path(history):
            raise ValueError("Use local drive paths for both databases instead of UNC shares.")

    def database_file(self, path: Path) -> tuple[str, str] | None:
        for role, main in self.databases:
            suffix = file_set_member(path, main, DATABASE_MEMBERS)
            if suffix is not None:
                return role, suffix
        return None


def resolve_database_pair(
    ledger_path: str | Path, history_path: str | Path, settings: SemanticSettingsStore | None,
) -> tuple[Path, Path]:
    ledger = validate_database_path(ledger_path)
    history = validate_database_path(history_path)
    DatabasePlacement(ledger, history, settings)
    return ledger, history


def validate_database_pair(
    ledger_path: str | Path,
    history_path: str | Path,
    *,
    ledger_database: DatabaseConnectionOwner | None = None,
    history_database: DatabaseConnectionOwner | None = None,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairContract:
    """Classify cold files without writes, or validate supplied live owners."""

    ledger, history = resolve_database_pair(ledger_path, history_path, settings)

    try:
        return retry_database_validation(lambda: _validate_database_pair_once(
            ledger, history, ledger_database=ledger_database, history_database=history_database,
        ))
    except (DatabaseBusyError, DatabaseDamagedError, DatabaseJournalError) as error:
        return _refused(error.reason, guidance=str(error), facts=error.facts)
    except (DatabaseAdmissionError, OSError):
        return _refused("database-unavailable")


def _validate_database_pair_once(
    ledger: Path, history: Path, *,
    ledger_database: DatabaseConnectionOwner | None,
    history_database: DatabaseConnectionOwner | None,
) -> DatabasePairContract:

    mains = []
    try:
        for main, other, is_history in ((ledger, history, False), (history, ledger, True)):
            try:
                mains.append(database_exists(main, history=is_history, other=other))
            except DatabaseMissingError as error:
                # Whether a missing database may be created beside what is there
                # is decided here alone. A kept original does not prevent it.
                if error.sidecars:
                    return _refused(error.reason, guidance=str(error))
                mains.append(False)
        ledger_main, history_main = mains
        # Check both before either role can open SQLite, including an empty,
        # directory, or dangling-link journal entry.
        for path in (ledger, history):
            require_no_journal(path)
    except OSError:
        return _refused("database-unavailable")

    if not ledger_main and not history_main:
        return DatabasePairContract(DatabasePairState.FRESH)
    if ledger_main != history_main:
        if not (ledger if ledger_main else history).is_file():
            return _refused("inconsistent-pair")
        if ledger_main:
            return _validate_lone_role(ledger, history, history=False, database=ledger_database)
        return _validate_lone_role(history, ledger, history=True, database=history_database)
    if not ledger.is_file() or not history.is_file():
        return _refused("inconsistent-pair")

    evidence: list[DatabaseFileEvidence] = []
    older: list[str] = []
    reset: list[tuple[str, Path, bool, DatabaseConnectionOwner | None, DatabaseFacts]] = []
    for role, path, is_history, database in (
        ("ledger", ledger, False, ledger_database),
        ("history", history, True, history_database),
    ):
        try:
            role_evidence = _validate_role(path, history=is_history, database=database)
        except SchemaResetRequired as error:
            # The other role is classified first: a newer or misplaced one is
            # reported instead, and one that validates decides that only this
            # database is discarded.
            reset.append((role, path, is_history, database, error.facts))
            continue
        except (DatabaseNewerVersion, DatabaseRoleMismatch, LedgerIsBackup) as error:
            return _role_refusal(role, error)
        except DatabaseMigrationRequired:
            older.append(role)
            continue
        if role_evidence is not None:
            evidence.append(role_evidence)
    for role_evidence in evidence:
        role_evidence.require_unchanged()
    for role, path, is_history, database, _ in reset:
        # A verdict reached before the other role was read advises discarding
        # this database, so it must still hold now.
        try:
            _validate_role(path, history=is_history, database=database)
        except SchemaResetRequired:
            continue
        except (
            DatabaseMigrationRequired, DatabaseNewerVersion, DatabaseRoleMismatch,
            LedgerIsBackup,
        ):
            pass
        raise DatabaseArtifactsChanged(f"{role} database changed during validation")
    if len(reset) == 2:
        return _refused(
            "ledger-contract",
            guidance=(
                f"This NamiSync cannot use the ledger database {ledger} or the history "
                f"database {history}."
            ),
            facts=DatabaseFacts(
                "ledger", restorable=any(facts.restorable for *_, facts in reset),
                peer=PeerState.UNUSABLE, path=ledger, peer_path=history,
            ),
        )
    if reset:
        # The other database was validated as current or supported older.
        role, path, is_history, _, facts = reset[0]
        return _refused(
            f"{role}-contract",
            guidance=f"This NamiSync cannot use the {role} database {path}.",
            facts=replace(
                facts, peer=PeerState.OLDER if older else None, path=path,
                peer_path=ledger if is_history else history,
            ),
        )
    if older:
        return DatabasePairContract(
            DatabasePairState.MIGRATION_REQUIRED,
            f"{'pair' if len(older) == 2 else older[0]}-older",
            DatabaseFacts(older[0]),
            DATABASE_OLDER,
        )
    return DatabasePairContract(DatabasePairState.READY)


def _role_refusal(
    role: str, error: DatabaseNewerVersion | DatabaseRoleMismatch | LedgerIsBackup,
) -> DatabasePairContract:
    if isinstance(error, DatabaseNewerVersion):
        return _refused(f"{role}-newer", guidance=str(error))
    if isinstance(error, DatabaseRoleMismatch):
        return _refused(f"{role}-wrong-role", guidance=str(error), facts=error.facts)
    return _refused(error.reason, guidance=str(error), facts=error.facts)


def _validate_lone_role(
    present: Path, missing: Path, *, history: bool,
    database: DatabaseConnectionOwner | None,
) -> DatabasePairContract:
    """Classify the one present database; a usable one makes the pair incomplete."""

    role, other = ("history", "ledger") if history else ("ledger", "history")
    older = False
    evidence = None
    try:
        evidence = _validate_role(present, history=history, database=database)
    except SchemaResetRequired as error:
        # Where the other was looked for too, so a mistyped path is noticed
        # before anything is discarded.
        return _refused(
            f"{role}-contract",
            guidance=(
                f"This NamiSync cannot use the {role} database {present}, and the "
                f"{other} database is missing at {missing}."
            ),
            facts=replace(
                error.facts, peer=PeerState.MISSING, path=present, peer_path=missing,
            ),
        )
    except (DatabaseNewerVersion, DatabaseRoleMismatch, LedgerIsBackup) as error:
        return _role_refusal(role, error)
    except DatabaseMigrationRequired:
        older = True
    if evidence is not None:
        evidence.require_unchanged()
    if any(_entry_exists(path) for path in (missing, *_sidecars(missing))):
        raise DatabaseArtifactsChanged(f"{other} database appeared during validation")
    return DatabasePairContract(
        DatabasePairState.INCOMPLETE, f"{other}-missing",
        DatabaseFacts(other, peer=PeerState.OLDER if older else None),
        f"The {'ledger' if history else 'History'} database is missing.",
    )


def _validate_role(
    path: Path, *, history: bool, database: DatabaseConnectionOwner | None,
) -> DatabaseFileEvidence | None:
    if database is None:
        return probe_database_file_contract(path, history=history)
    database.require_role(path, history=history)
    database.validate()
    return None


def initialize_database_pair(
    ledger_path: str | Path,
    history_path: str | Path,
    *,
    ledger_database: DatabaseConnectionOwner | None = None,
    history_database: DatabaseConnectionOwner | None = None,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairContract:
    """Publish a fresh ledger then history, retracting only owned files on error.

    Both exclusive maintenance claims are held from before the first file is
    reserved until the pair is published, so another process sees the pair in
    use and never its half-made files. A claim another process holds refuses
    with ``DatabaseClaimRefused`` before anything is reserved. A pair that is
    not fresh, before the claims or under them, is returned as classified:
    another process may be creating it (``database-in-use``) or have created
    it meanwhile. A failure while creating is a
    ``DatabasePairInitializationError``.
    """

    ledger = validate_database_path(ledger_path)
    history = validate_database_path(history_path)
    state = classify_database_pair(
        ledger, history, ledger_database=ledger_database, history_database=history_database, settings=settings,
    )
    if state.state is not DatabasePairState.FRESH:
        return state
    with _creation_claims(ledger, history) as claims:
        state = validate_database_pair(
            ledger, history,
            ledger_database=ledger_database, history_database=history_database, settings=settings,
        )
        if state.state is not DatabasePairState.FRESH:
            return state
        return _publish_fresh_pair(ledger, history, claims, settings)


@contextmanager
def _creation_claims(ledger: Path, history: Path) -> Iterator[MaintenanceClaims]:
    """Hold both claims for creation; a folder or claim file that cannot be made fails it."""

    claims = ExitStack()
    try:
        for path in (ledger, history):
            # A claim file is created beside its database, whose folder may not exist yet.
            path.parent.mkdir(parents=True, exist_ok=True)
        held = claims.enter_context(hold_maintenance_claims(ledger, history))
    except OSError as error:
        raise DatabasePairInitializationError(
            "coordinated database initialization failed"
        ) from error
    with claims:
        yield held


def _publish_fresh_pair(
    ledger: Path, history: Path, claims: MaintenanceClaims,
    settings: SemanticSettingsStore | None,
) -> DatabasePairContract:
    owned: dict[Path, OwnedArtifactLease] = {}
    try:
        _reserve_database(ledger, owned)
        _require_empty_reservations(ledger, owned)
        _initialize_reserved_ledger(ledger, claim=claims.ledger)
        _require_owned(owned[ledger])
        _discard_reserved_sidecars(ledger, owned)

        _reserve_database(history, owned)
        _require_empty_reservations(history, owned)
        _initialize_reserved_history(history, claim=claims.history)
        _require_owned(owned[history])
        _discard_reserved_sidecars(history, owned)

        ready = validate_database_pair(ledger, history, settings=settings)
        if ready.state is not DatabasePairState.READY:
            raise RuntimeError("published database pair failed its contract check")
    except BaseException as error:
        try:
            cleanup_errors = _retract_owned(owned)
        except BaseException as cleanup_error:
            cleanup_errors = (cleanup_error,)
        cleanup_interrupt = next(
            (
                cleanup_error
                for cleanup_error in cleanup_errors
                if not isinstance(cleanup_error, Exception)
            ),
            None,
        )
        incomplete = (
            "NamiSync database initialization cleanup was incomplete. "
            f"Files it made for {ledger} and {history} may remain."
        )
        if cleanup_interrupt is not None and isinstance(error, Exception):
            cleanup_interrupt.add_note(incomplete)
            raise cleanup_interrupt
        if not isinstance(error, Exception):
            if cleanup_errors:
                error.add_note(incomplete)
            raise
        suffix = "" if not cleanup_errors else "; cleanup was incomplete"
        raise DatabasePairInitializationError(
            f"coordinated database initialization failed{suffix}"
        ) from error
    release_errors = _release_owned(owned)
    release_interrupt = next(
        (
            release_error
            for release_error in release_errors
            if not isinstance(release_error, Exception)
        ),
        None,
    )
    if release_interrupt is not None:
        release_interrupt.add_note(
            "NamiSync database initialization succeeded, but ownership-handle "
            "release was incomplete."
        )
        raise release_interrupt
    if release_errors:
        raise DatabasePairInitializationError(
            "coordinated database initialization succeeded, but ownership-handle "
            "release was incomplete"
        )
    return ready


def classify_database_pair(
    ledger_path: str | Path,
    history_path: str | Path,
    *,
    ledger_database: DatabaseConnectionOwner | None = None,
    history_database: DatabaseConnectionOwner | None = None,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairContract:
    """Classify the pair for admission, telling a pair in use from an unusable one.

    A pair that does not classify as fresh or ready is classified again while
    its shared claims are held. If another process holds one exclusively
    (creating, migrating, restoring), the pair is refused as
    ``database-in-use`` with the claim's own wait-and-retry message, whatever
    its files look like meanwhile. Nothing is written: only a claim file
    that already exists is opened, and every holder creates its own before it
    touches a database. Not for a caller that holds a maintenance claim itself.
    """

    contract = validate_database_pair(
        ledger_path, history_path,
        ledger_database=ledger_database, history_database=history_database, settings=settings,
    )
    if contract.state in (DatabasePairState.FRESH, DatabasePairState.READY):
        return contract
    held: list[DatabaseClaim] = []
    try:
        for path in (ledger_path, history_path):
            claim = acquire_existing_shared_claim(path)
            if claim is not None:
                held.append(claim)
        if not held:
            return contract
        return validate_database_pair(
            ledger_path, history_path,
            ledger_database=ledger_database, history_database=history_database, settings=settings,
        )
    except DatabaseClaimRefused as error:
        return _refused("database-in-use", guidance=str(error))
    except (OSError, ValueError):
        return contract
    finally:
        for claim in reversed(held):
            claim.release()


def classify_ledger(
    ledger_path: str | Path, *, database: DatabaseConnectionOwner | None = None,
) -> DatabasePairState:
    """Whether the ledger alone can be used, whatever its History is.

    For work that only advises History (forget and purge), asked once the
    pair did not classify as ready. ``READY``; ``MIGRATION_REQUIRED`` for a
    ledger an earlier version wrote, which is updated only with its pair; or
    ``REFUSED`` for every other ledger, one another process holds
    exclusively included. Writes nothing and creates nothing.
    """

    ledger = validate_database_path(ledger_path)
    claim = None
    try:
        try:
            claim = acquire_existing_shared_claim(ledger)
        except OSError:
            # As ``classify_database_pair``: an unopenable claim is met, and
            # reported, by the work that has to take it.
            pass
        retry_database_validation(
            lambda: _validate_role(ledger, history=False, database=database)
        )
    except DatabaseMigrationRequired:
        return DatabasePairState.MIGRATION_REQUIRED
    except (DatabaseAdmissionError, OSError, ValueError):
        return DatabasePairState.REFUSED
    finally:
        if claim is not None:
            claim.release()
    return DatabasePairState.READY


def ensure_database_pair(
    ledger_path: str | Path,
    history_path: str | Path,
    *,
    ledger_database: DatabaseConnectionOwner | None = None,
    history_database: DatabaseConnectionOwner | None = None,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairContract:
    """Require a ready pair before admitting work that can mutate both stores.

    A fresh pair is created. A claim another process holds exclusively,
    whether met while creating or beside a pair that does not classify as
    ready, refuses admission with ``SessionAdmissionRefused``. An older pair
    is refused with the migration direction, and an incomplete one with the
    direction to create its missing database: only ``upgrade_database_pair``
    migrates or completes, so each reaches a caller that reports it.
    """

    contract = classify_database_pair(
        ledger_path, history_path,
        ledger_database=ledger_database, history_database=history_database, settings=settings,
    )
    message = None
    if contract.state is DatabasePairState.FRESH:
        try:
            contract = initialize_database_pair(ledger_path, history_path, settings=settings)
        except DatabaseClaimRefused as error:
            # As the runtime refuses a ready pair's writer under maintenance.
            message = str(error)
    if message is None and contract.reason == "database-in-use":
        message = contract.guidance
    if message is not None:
        # Raised outside the handler, so no refused-claim frames ride along.
        raise SessionAdmissionRefused(message)
    if contract.state in (
        DatabasePairState.REFUSED, DatabasePairState.MIGRATION_REQUIRED,
        DatabasePairState.INCOMPLETE,
    ):
        raise DatabasePairRefusedError(contract)
    return contract


def upgrade_database_pair(
    ledger_path: str | Path, history_path: str | Path, *, create: bool,
    report: DatabaseWorkReporter | None = None,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairUpgrade:
    """Migrate an older pair, or create the missing database of an incomplete one.

    ``create`` is the caller's permission to create a missing database.
    Without it, an ``incomplete`` pair, whether seen cold or under the claims,
    is returned as found: nothing is migrated, created or made for it.

    The cold classification decides whether there is anything to do; any
    state but ``migration-required`` or ``incomplete`` is returned unchanged
    with no claim taken. Otherwise both exclusive maintenance claims are held
    throughout and the pair is classified again under them. Each database
    migrates in its own transaction, ledger first, so a pair an interruption
    left half done finishes here. A NamiSync 0.1.0 History's runs are stamped
    only with a ledger this same call migrated from 0.1.0; beside any other
    ledger, or none, they stay unstamped and belong to an earlier ledger. A
    missing database is created after the present one is migrated, by
    verified rename, so an interruption leaves a lone current database or a
    complete pair. A refusal leaves the contents of both databases as they
    were, apart from a database that had already migrated; the claims may
    leave empty claim files, and the exclusive open an empty ``-wal``. A
    database found damaged under the claims (SQLite reports it corrupt, or
    the page-for-page copy made before updating it fails verification) is
    refused as ``database-damaged``.

    ``report`` is told each phase as it starts: ``CHECKING`` before every
    classification, ``CREATING`` before a missing database is created, and
    each migrating database's own phases. It only observes: whatever it
    raises is dropped here, so it never changes an outcome or a file.
    """

    observe = _observer(report)
    ledger = validate_database_path(ledger_path)
    history = validate_database_path(history_path)
    observe(DatabaseWorkPhase.CHECKING, None)
    contract = validate_database_pair(ledger, history, settings=settings)
    if not (
        contract.state is DatabasePairState.MIGRATION_REQUIRED
        or (contract.state is DatabasePairState.INCOMPLETE and create)
    ):
        return DatabasePairUpgrade(contract)
    unavailable = (
        "completion-unavailable" if contract.state is DatabasePairState.INCOMPLETE
        else "migration-unavailable"
    )
    migrated: list[MigratedDatabase] = []
    created: list[CreatedDatabase] = []
    folders: list[Path] = []
    try:
        if contract.state is DatabasePairState.INCOMPLETE:
            # The missing database's claim file is created when the claims are
            # taken, so its folder must exist first; folders made here are
            # removed again, if still empty, when nothing is created.
            _make_folders(
                (history if contract.reason == "history-missing" else ledger).parent, folders,
            )
        with hold_maintenance_claims(ledger, history) as claims:
            observe(DatabaseWorkPhase.CHECKING, None)
            contract = validate_database_pair(ledger, history, settings=settings)
            if contract.state is DatabasePairState.MIGRATION_REQUIRED:
                unavailable = "migration-unavailable"
                # Both files first, so a process holding only History cannot
                # let the ledger migrate and leave the pair half done.
                require_no_open_handles(ledger)
                require_no_open_handles(history)
                ledger_result = migrate_database(
                    ledger, history=False, claim=claims.ledger, report=observe,
                )
                _record_migrated(migrated, "ledger", ledger_result)
                # The stamp decision, one fact of this call: a 0.1.0 History
                # joins a ledger only when this call migrated that ledger from
                # 0.1.0 under the same claims, never from a later version.
                stamp = (
                    ledger_result.ledger_instance_id
                    if ledger_result.source_version == RELEASED_LEDGER_SCHEMA_VERSION
                    else None
                )
                _record_migrated(migrated, "history", migrate_database(
                    history, history=True, claim=claims.history, ledger_instance_id=stamp,
                    report=observe,
                ))
            elif contract.state is DatabasePairState.INCOMPLETE and create:
                unavailable = "completion-unavailable"
                create_history = contract.reason == "history-missing"
                present, present_claim = (
                    (ledger, claims.ledger) if create_history else (history, claims.history)
                )
                missing, missing_claim = (
                    (history, claims.history) if create_history else (ledger, claims.ledger)
                )
                try:
                    retry_database_validation(lambda: probe_database_file_contract(
                        present, history=not create_history,
                    ))
                except DatabaseMigrationRequired:
                    # Before the new database exists, so an interruption
                    # leaves a lone current database for the next call. A lone
                    # History gets no instance id: no ledger migrated with it.
                    _record_migrated(
                        migrated, "ledger" if create_history else "history",
                        migrate_database(
                            present, history=not create_history, claim=present_claim,
                            report=observe,
                        ),
                    )
                observe(
                    DatabaseWorkPhase.CREATING, "history" if create_history else "ledger",
                )
                created.append(CreatedDatabase(
                    "history" if create_history else "ledger",
                    create_database(
                        missing, history=create_history, claim=missing_claim,
                        now=datetime.now(timezone.utc),
                    ),
                ))
            else:
                # Including an incomplete pair without permission to create:
                # the surviving database is left as found, not migrated.
                return DatabasePairUpgrade(contract)
            observe(DatabaseWorkPhase.CHECKING, None)
            contract = validate_database_pair(ledger, history, settings=settings)
    except DatabaseClaimRefused as error:
        contract = _refused("database-in-use", guidance=str(error))
    except (DatabaseDamagedError, DatabaseBackupFailed, DatabaseMigrationFailed) as error:
        # A database to be updated that is itself damaged gets the damaged
        # reason (keep, check, restore): no retry helps it.
        contract = _refused(error.reason, guidance=str(error), facts=error.facts)
    except DatabaseCreationFailed as error:
        contract = _refused("creation-failed", guidance=str(error))
    except (sqlite3.Error, OSError) as error:
        # Admission or access errors met under the claims; nothing was
        # changed by the call that raised.
        contract = _refused(unavailable, guidance=(
            f"{DATABASE_UNAVAILABLE_DIRECTION} ({type(error).__name__}: {error})"
        ))
    finally:
        if not created:
            _remove_empty_folders(folders)
    return DatabasePairUpgrade(contract, tuple(migrated), tuple(created))


def _observer(report: DatabaseWorkReporter | None) -> DatabaseWorkReporter:
    """The one wrapper through which a reporter is called: it cannot raise."""

    def observe(phase: DatabaseWorkPhase, role: str | None) -> None:
        if report is None:
            return
        try:
            report(phase, role)
        except Exception:
            # A reporter observes; its failure is never the operation's.
            pass

    return observe


def _make_folders(folder: Path, made: list[Path]) -> None:
    """Create ``folder`` and missing ancestors, recording each one this call made."""

    absent: list[Path] = []
    while not folder.exists() and folder.parent != folder:
        absent.append(folder)
        folder = folder.parent
    for path in reversed(absent):
        try:
            path.mkdir()
        except FileExistsError:
            continue  # Made by someone else meanwhile: not ours to remove.
        made.append(path)


def _remove_empty_folders(made: list[Path]) -> None:
    # Deepest first; a folder that is no longer empty, such as one holding the
    # claim file a refused attempt created, stays.
    for path in reversed(made):
        try:
            path.rmdir()
        except OSError:
            return


def _record_migrated(
    migrated: list[MigratedDatabase], role: str, result: DatabaseMigration,
) -> None:
    if result.backup is not None and result.source_version is not None:
        migrated.append(MigratedDatabase(role, result.source_version, result.backup))


def _reserve(path: Path, owned: dict[Path, OwnedArtifactLease]) -> None:
    owned[path] = OwnedArtifactLease.reserve(path, _ARTIFACT_NATIVE)


def _reserve_database(
    main: Path,
    owned: dict[Path, OwnedArtifactLease],
) -> None:
    # Every path that cleanup may remove is exclusively reserved and identified
    # before SQLite runs. Absence-before/presence-after alone cannot establish
    # ownership when another process can race initialization.
    for artifact in (main, *_sidecars(main)):
        _reserve(artifact, owned)


def _require_empty_reservations(main: Path, owned: dict[Path, OwnedArtifactLease]) -> None:
    for artifact in (main, *_sidecars(main)):
        _require_owned(owned[artifact])
        entry = artifact.lstat()
        if not stat.S_ISREG(entry.st_mode) or entry.st_size != 0:
            raise OSError("database reservation is no longer an empty regular file")


def _require_owned(lease: OwnedArtifactLease) -> None:
    if not lease.matches_path():
        raise OSError("database publication replaced its reserved file")


def _discard_reserved_sidecars(
    main: Path,
    owned: dict[Path, OwnedArtifactLease],
) -> None:
    for artifact in _sidecars(main):
        lease = owned[artifact]
        if not _entry_exists(artifact):
            failures = lease.release()
            if failures:
                raise failures[0]
            del owned[artifact]
            continue
        _, failures = lease.retract()
        if failures:
            raise failures[0]
        if _entry_exists(artifact):
            raise OSError("database publication replaced a reserved sidecar")
        del owned[artifact]


def _retract_owned(
    owned: dict[Path, OwnedArtifactLease],
) -> tuple[BaseException, ...]:
    failures: list[BaseException] = []
    # Deletion authority is the lease's newly bound handle.  A pathname
    # identity precheck here would merely recreate the check/use race.
    for lease in reversed(tuple(owned.values())):
        try:
            deleted, lease_failures = lease.retract()
            failures.extend(lease_failures)
            if not deleted and not lease_failures:
                failures.append(
                    OSError(
                        "owned database artifact was displaced before cleanup"
                    )
                )
        except BaseException as error:
            failures.append(error)
    return tuple(failures)


def _release_owned(
    owned: dict[Path, OwnedArtifactLease],
) -> tuple[BaseException, ...]:
    failures: list[BaseException] = []
    for lease in reversed(tuple(owned.values())):
        try:
            failures.extend(lease.release())
        except BaseException as error:
            failures.append(error)
    return tuple(failures)


def _sidecars(path: Path) -> tuple[Path, ...]:
    return tuple(Path(f"{path}{suffix}") for suffix in SQLITE_SIDECAR_SUFFIXES)


def _entry_exists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _refused(
    reason: str, *, guidance: str = DATABASE_UNAVAILABLE_DIRECTION,
    facts: DatabaseFacts | None = None,
) -> DatabasePairContract:
    return DatabasePairContract(DatabasePairState.REFUSED, reason, facts, guidance)
