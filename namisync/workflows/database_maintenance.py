"""Check, backup and restore of the database pair under both exclusive claims.

The one place the two roles meet for maintenance. Each call holds both
maintenance claims, ledger first, for its whole run, so no NamiSync process
writes either database meanwhile and new work is refused at admission.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import sqlite3
from typing import Callable

from namisync.core.clock import Clock
from namisync.db.claims import (
    DatabaseClaimRefused, MaintenanceClaims, acquire_database_claim, hold_maintenance_claims,
)
from namisync.db.contracts import DATABASE_UNAVAILABLE_DIRECTION
from namisync.db.maintenance import (
    BACKUP_KEEP,
    CurrentDatabaseFiles,
    DatabaseCheck,
    DatabaseCheckState,
    DatabaseArchive,
    DatabaseLeftovers,
    DatabaseReset,
    DatabaseRestore,
    DatabaseRestoreFailed,
    DatabaseRestoreRefused,
    MaintenanceBackup,
    MigrationBackup,
    ResetReview,
    backup_database,
    check_database,
    current_database_files,
    database_is_older,
    delete_database_file,
    find_database_leftovers,
    read_ledger_instance,
    reset_database,
    restore_database,
    rotate_backups,
)
from namisync.db.migration import DatabaseBackupFailed
from namisync.db.recovery import saved_work_blocks
from namisync.db.schema import DatabaseCause, DatabaseFacts, PeerState
from namisync.db.settings import SemanticSettingsStore

from .database_pair import (
    DatabasePairContract,
    DatabasePairState,
    _refused,
    resolve_database_pair,
    validate_database_pair,
)
from .models import ForgetTaskReference, MaintenanceRecord


ROLES = ("ledger", "history")


@dataclass(frozen=True, slots=True)
class DatabasePairCheck:
    """The pair's admission contract, each role's own check and the files beside it.

    ``files`` lists, per role, what interrupted operations left (abandoned:
    listed under both exclusive claims, which every writer of one holds) and
    the backups made beside it; none changes the contract or a check. A role
    whose folder could not be listed has no entry, never an empty one.
    """

    contract: DatabasePairContract
    checks: tuple[DatabaseCheck, ...] = ()
    files: tuple[DatabaseLeftovers, ...] = ()


@dataclass(frozen=True, slots=True)
class DatabaseLeftoverListing:
    """One role's leftovers beside its database, or why they were not listed.

    ``state`` is "listed", "maintenance-active" (another operation holds the
    database exclusively, and may still be writing a temporary) or
    "unavailable" (its claim could not be taken or its folder not listed);
    ``files`` and ``current`` only when listed. ``name`` is the database's own file name.
    """

    role: str
    folder: Path
    state: str
    files: DatabaseLeftovers | None
    name: str
    current: CurrentDatabaseFiles | None


@dataclass(frozen=True, slots=True)
class RestoreReview:
    """A listed backup looked up again before its restore is confirmed.

    ``state`` is the listing's own, or "gone" when it no longer lists the
    backup; ``backup`` only when "listed". ``history_problem`` says why
    History cannot record a restore of the ledger now, or None.
    """

    state: str
    backup: MaintenanceBackup | MigrationBackup | DatabaseArchive | None
    history_problem: str | None


@dataclass(frozen=True, slots=True)
class DatabaseBackup:
    """One published maintenance backup."""

    role: str
    path: Path


@dataclass(frozen=True, slots=True)
class DatabasePairBackup:
    """Backups published, rotated backups removed, and removals that failed.

    ``unlisted`` names each role whose folder could not be looked through for
    older backups, with the folder and the error.
    A refused or failed call changed nothing but the ``backups`` it lists.
    """

    contract: DatabasePairContract
    backups: tuple[DatabaseBackup, ...] = ()
    removed: tuple[Path, ...] = ()
    removal_failures: tuple[tuple[Path, str], ...] = ()
    unlisted: tuple[tuple[str, Path, str], ...] = ()


@dataclass(frozen=True, slots=True)
class DatabasePairReset:
    contract: DatabasePairContract
    reset: DatabaseReset | None = None
    kept: Path | None = None
    ledger_instance_id: str | None = None
    history: MaintenanceRecord | None = None


@dataclass(frozen=True, slots=True)
class DatabasePairRestore:
    """The pair's contract after a restore, and the restore when one completed.

    ``kept`` names a pre-restore backup or replaced set a failed call left;
    the guidance does not repeat it. Whether a failed call changed anything is
    told by the result, not the guidance: with no ``kept`` and any reason but
    ``restore-unconfirmed``, nothing did. ``tasks`` are the calling window's
    own that a ledger restore refused for (``tasks``); the CLI has none.
    ``command`` is the line that runs a restore refused as ``target-held-open``
    once NamiSync is closed. The interface that owns that syntax fills it; no
    workflow does. ``ledger_instance_id`` is, for a completed restore, the
    ledger's as both claims were held: the new one of a restored ledger, or
    that of the ledger beside a restored History (None without a readable one).
    ``history`` is a completed restore's record, which the runtime fills.
    ``auto_prune_disabled`` is true for a switch turned off, false for a
    settings failure and None when no change was needed.
    """

    contract: DatabasePairContract
    restore: DatabaseRestore | None = None
    kept: Path | None = None
    tasks: tuple[ForgetTaskReference, ...] = ()
    command: str | None = None
    ledger_instance_id: str | None = None
    history: MaintenanceRecord | None = None
    auto_prune_disabled: bool | None = None


# History states beside which a ledger is not restored. A restored ledger
# never stamps an older History's runs (only a ledger migrated in the same
# pair upgrade does), so a damaged, unreadable or older History does not
# block it, and either role can be repaired first. A newer History is beyond
# what this version can judge; another role means the paths are wrong.
_LEDGER_RESTORE_HISTORY = {
    DatabaseCheckState.NEWER: (
        "history-newer",
        "The History database beside this ledger was written by a newer NamiSync. "
        "Restore the ledger with that NamiSync version.",
        None,
    ),
    DatabaseCheckState.WRONG_ROLE: (
        "history-wrong-role",
        "The History database path does not hold a History database; the database "
        "paths look swapped.",
        DatabaseFacts("history", cause=DatabaseCause.SWAPPED, restoring=True),
    ),
}
# Advice, not protection: a healthy older ledger needs updating, and replacing
# it while it still reads cleanly is almost certainly a mistake. It applies
# only when the ledger checks older with nothing listed and History checks
# older with nothing listed or ok (a ledger v5 beside a current History); any
# other ledger target, beside a History not refused above, goes on to
# restore's own checks of the target and the backup.
_LEDGER_RESTORE_OLDER_PAIR = (
    "pair-older",
    "The ledger and History databases were written by an earlier NamiSync and "
    "are not updated yet, and the ledger reads cleanly.",
    DatabaseFacts("ledger", peer=PeerState.OLDER, restoring=True),
)
_LEDGER_RESTORE_OLDER_LEDGER = (
    "pair-older",
    "The ledger was written by an earlier NamiSync and is not updated yet, and it "
    "reads cleanly.",
    DatabaseFacts("ledger", restoring=True),
)


def _ledger_restore_refusal(
    ledger: Path, history: Path, claims: MaintenanceClaims,
) -> DatabasePairContract | None:
    beside = check_database(history, history=True, claim=claims.history, other=ledger)
    refusal = _LEDGER_RESTORE_HISTORY.get(beside.state)
    # The ledger's version alone first, so a current ledger, the usual case,
    # gets no integrity pass beyond restore's own check of its target.
    if refusal is None and (
        _healthy_older(beside) or beside.state is DatabaseCheckState.OK
    ) and database_is_older(ledger, history=False, claim=claims.ledger) and _healthy_older(
        check_database(ledger, history=False, claim=claims.ledger, other=history),
    ):
        refusal = (
            _LEDGER_RESTORE_OLDER_PAIR if _healthy_older(beside)
            else _LEDGER_RESTORE_OLDER_LEDGER
        )
    if refusal is None:
        return None
    reason, guidance, facts = refusal
    return _refused(reason, guidance=guidance, facts=facts)


def _healthy_older(check: DatabaseCheck) -> bool:
    return check.state is DatabaseCheckState.OLDER and not check.problems


def _in_use(error: DatabaseClaimRefused) -> DatabasePairContract:
    return _refused("database-in-use", guidance=str(error))


def _tasks_hold_ledger(tasks: tuple[ForgetTaskReference, ...]) -> DatabasePairContract:
    named = sum(1 for task in tasks if task.task_id is not None)
    others = len(tasks) - named
    if not others:
        text = (
            f"{named} open task(s) in this window use the ledger. Close them, then "
            "restore again."
        )
    else:
        tasks_text = f"{named} open task(s) and " if named else ""
        text = (
            f"{tasks_text}{others} other plan(s) or scan(s) in this window use the "
            "ledger. Let them finish, close or discard them, then restore again."
        )
    return _refused("tasks", guidance=text)


def _unavailable(reason: str, error: BaseException) -> DatabasePairContract:
    return _refused(reason, guidance=(
        f"{DATABASE_UNAVAILABLE_DIRECTION} ({type(error).__name__}: {error})"
    ))


def check_database_pair(
    ledger_path: str | Path, history_path: str | Path, *, settings: SemanticSettingsStore | None = None,
) -> DatabasePairCheck:
    """Report the pair's contract and check each role, in any pair state."""

    ledger, history = resolve_database_pair(ledger_path, history_path, settings)
    try:
        with hold_maintenance_claims(ledger, history) as claims:
            checks = (
                check_database(ledger, history=False, claim=claims.ledger, other=history),
                check_database(history, history=True, claim=claims.history, other=ledger),
            )
            contract = validate_database_pair(ledger, history, settings=settings)
            files = []
            for main, is_history, claim, other in (
                (ledger, False, claims.ledger, history), (history, True, claims.history, ledger),
            ):
                try:
                    files.append(find_database_leftovers(
                        main, history=is_history, claim=claim, other=other,
                    ))
                except OSError:
                    pass
    except DatabaseClaimRefused as error:
        return DatabasePairCheck(_in_use(error))
    return DatabasePairCheck(contract, checks, tuple(files))


def list_pair_leftovers(
    ledger_path: str | Path, history_path: str | Path,
    *, settings: SemanticSettingsStore | None = None,
) -> tuple[DatabaseLeftoverListing, ...]:
    """Current files, abandoned temporaries and backups for each database, ledger first.

    Each role is listed under its own shared claim, held only while its folder
    is read. Every writer of a temporary holds that database's exclusive claim
    while the temporary exists, so a listed one is abandoned for good, and no
    task is refused meanwhile: tasks take the same shared claims. Only another
    exclusive operation (``check``, a forget) is refused in that moment.
    """

    ledger, history = resolve_database_pair(ledger_path, history_path, settings)
    listings = []
    for role, main, other in (("ledger", ledger, history), ("history", history, ledger)):
        state, files, current = "unavailable", None, None
        try:
            with acquire_database_claim(main, exclusive=False) as claim:
                found = find_database_leftovers(
                    main, history=role == "history", claim=claim, other=other, for_deletion=True,
                )
                observed = current_database_files(main)
            state, files, current = "listed", found, observed
        except DatabaseClaimRefused:
            state = "maintenance-active"
        except OSError:
            pass
        listings.append(DatabaseLeftoverListing(role, main.parent, state, files, main.name, current))
    return tuple(listings)


def delete_listed_file(
    ledger_path: Path, history_path: Path, role: str, token: str, *,
    settings: SemanticSettingsStore | None = None,
) -> str:
    """Only the owning database's writers can publish or rotate this file."""

    if role not in ROLES:
        raise ValueError("unknown database role")
    ledger_path, history_path = resolve_database_pair(ledger_path, history_path, settings)
    main, other = (ledger_path, history_path) if role == "ledger" else (history_path, ledger_path)
    removed = False
    try:
        with acquire_database_claim(main, exclusive=True) as claim:
            removed = delete_database_file(main, token, history=role == "history", claim=claim, other=other)
    except DatabaseClaimRefused:
        return "database-in-use"
    except OSError:
        if removed:
            raise  # Releasing the claim failed after unlink. Never report refusal.
        return "unavailable"
    return "done" if removed else "gone"


def listed_backup(
    files: DatabaseLeftovers, name: str,
) -> MaintenanceBackup | MigrationBackup | DatabaseArchive | None:
    """The listed backup of exactly this file name, or None."""

    return next((
        backup for backup in (*files.maintenance_backups, *files.migration_backups, *files.archive_backups)
        if backup.path.name == name
    ), None)


def backup_database_pair(
    ledger_path: str | Path, history_path: str | Path, *, clock: Clock,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairBackup:
    """Back up a ready pair, ledger then History, then rotate each role's backups.

    Both backups take one cut time read once both claims are held. A refused
    pair or a failed backup rotates nothing; a ledger backup published before
    History's failed is kept and reported.
    """

    ledger, history = resolve_database_pair(ledger_path, history_path, settings)
    backups: list[DatabaseBackup] = []
    claims = None
    try:
        with hold_maintenance_claims(ledger, history) as claims:
            now = clock.now()
            contract = validate_database_pair(ledger, history, settings=settings)
            if contract.state is not DatabasePairState.READY:
                return DatabasePairBackup(contract)
            for role, path, claim in (
                ("ledger", ledger, claims.ledger), ("history", history, claims.history),
            ):
                backups.append(DatabaseBackup(role, backup_database(
                    path, history=role == "history", claim=claim, now=now,
                    other=history if role == "ledger" else ledger,
                )))
            removed: list[Path] = []
            failures: list[tuple[Path, str]] = []
            unlisted: list[tuple[str, Path, str]] = []
            for role, path, claim in (
                ("ledger", ledger, claims.ledger), ("history", history, claims.history),
            ):
                # A custom main may be named like the other role's backups.
                rotation = rotate_backups(
                    path, claim=claim, keep=BACKUP_KEEP, protect=(ledger, history),
                )
                removed.extend(rotation.removed)
                failures.extend(rotation.failures)
                if rotation.unlisted is not None:
                    unlisted.append((role, *rotation.unlisted))
    except DatabaseClaimRefused as error:
        return DatabasePairBackup(_in_use(error), tuple(backups))
    except DatabaseBackupFailed as error:
        return DatabasePairBackup(
            _refused(error.reason, guidance=str(error), facts=error.facts), tuple(backups),
        )
    except (sqlite3.Error, OSError) as error:
        if claims is None and isinstance(error, OSError):
            return DatabasePairBackup(_refused(
                "backup-failed", guidance=f"Could not acquire the database claims: {error}",
                facts=DatabaseFacts("pair", cause=DatabaseCause.CLAIM_ACCESS),
            ))
        return DatabasePairBackup(_unavailable("backup-failed", error), tuple(backups))
    return DatabasePairBackup(
        contract, tuple(backups), tuple(removed), tuple(failures), tuple(unlisted),
    )


def _saved_tasks() -> DatabasePairContract:
    return _refused("tasks", guidance=(
        "Saved work uses this database. Finish or close that task in the desktop app first."
    ))


def reset_one_database(
    ledger_path: Path, history_path: Path, role: str,
    confirm: Callable[[ResetReview], str | None], *, clock: Clock,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairReset | None:
    """Hold both claims through review, confirmation and publication.

    None means the caller stopped at review. As for restore, replacing the
    ledger refuses a newer or misplaced History. History can stand alone.
    """

    if role not in ROLES:
        raise ValueError("reset replaces the ledger or History")
    ledger, history = resolve_database_pair(ledger_path, history_path, settings)
    reset = None
    try:
        with hold_maintenance_claims(ledger, history) as claims:
            if role == "ledger":
                beside = check_database(history, history=True, claim=claims.history, other=ledger)
                if beside.state is DatabaseCheckState.NEWER:
                    return DatabasePairReset(_refused(
                        "history-newer", guidance="Use the newer NamiSync that wrote History.",
                    ))
                if beside.state is DatabaseCheckState.WRONG_ROLE:
                    return DatabasePairReset(_refused(
                        "history-wrong-role", guidance=_LEDGER_RESTORE_HISTORY[beside.state][1],
                    ))
            main, other, claim = (
                (ledger, history, claims.ledger) if role == "ledger"
                else (history, ledger, claims.history)
            )
            if saved_work_blocks(main, claim):
                return DatabasePairReset(_saved_tasks())
            reset = reset_database(
                main, confirm, history=role == "history", claim=claim, now=clock.now(), other=other,
            )
            if reset is None:
                return None
            contract = validate_database_pair(ledger, history, settings=settings)
            instance_id = (
                reset.instance_id if role == "ledger"
                else read_ledger_instance(ledger, claim=claims.ledger)
            )
    except DatabaseClaimRefused as error:
        return DatabasePairReset(_in_use(error), kept=getattr(error, "kept", None))
    except (DatabaseRestoreRefused, DatabaseBackupFailed) as error:
        return DatabasePairReset(_refused(error.reason, guidance=str(error), facts=error.facts))
    except DatabaseRestoreFailed as error:
        reason = "reset-unconfirmed" if error.unconfirmed else "reset-failed"
        return DatabasePairReset(_refused(reason, guidance=str(error), facts=error.facts), kept=error.kept)
    except (sqlite3.Error, OSError) as error:
        if reset is not None:
            return DatabasePairReset(_unavailable("reset-unconfirmed", error), kept=reset.kept)
        return DatabasePairReset(_unavailable("reset-failed", error))
    return DatabasePairReset(contract, reset, ledger_instance_id=instance_id)


def restore_database_from_backup(
    ledger_path: str | Path,
    history_path: str | Path,
    role: str,
    backup: str | Path,
    *,
    clock: Clock,
    held_open: bool = False,
    task_references: Callable[[], tuple[ForgetTaskReference, ...]] | None = None,
    listed: bool = False,
    settings: SemanticSettingsStore | None = None,
) -> DatabasePairRestore:
    """Restore the ledger or History from a backup, updated in its image if older.

    With ``listed``, ``backup`` is a file name the backup listing gave: it is
    looked up in that listing again under both claims, and no other file is
    ever opened for it (``backup-gone``).

    The pair need not be ready: restore also replaces a database that fails
    admission. A ledger is not restored beside a History of another role or
    a newer one, nor over a readable older ledger that needs updating
    (``_ledger_restore_refusal``); History is restored beside a
    ledger in any state, since a restored History is already stamped and no
    later step stamps it again. The returned contract is the pair's after the
    call.

    For a process that keeps the databases open: ``held_open`` says so of
    ``role``'s (``restore_database``), and ``task_references`` names its
    tasks holding anything read from the ledger. A ledger restore asks it
    under both claims, before anything is read or written, and refuses while
    it names any; it also asks when the claims are refused, since those tasks
    may be what holds them.
    """

    def disable_pruning() -> bool | None:
        if role != "history" or settings is None:
            return None
        try:
            return True if settings.disable_after_restore() else None
        except Exception:
            return False

    if role not in ROLES:
        raise ValueError("restore replaces the ledger or History")
    ledger, history = resolve_database_pair(ledger_path, history_path, settings)
    try:
        with hold_maintenance_claims(ledger, history) as claims:
            now = clock.now()
            if role == "ledger":
                if task_references is not None and (tasks := task_references()):
                    return DatabasePairRestore(_tasks_hold_ledger(tasks), tasks=tasks)
                refusal = _ledger_restore_refusal(ledger, history, claims)
                if refusal is not None:
                    return DatabasePairRestore(refusal)
            main, other, claim = (
                (ledger, history, claims.ledger) if role == "ledger"
                else (history, ledger, claims.history)
            )
            if saved_work_blocks(main, claim):
                return DatabasePairRestore(_saved_tasks())
            if listed:
                found = listed_backup(find_database_leftovers(
                    main, history=role == "history", claim=claim, other=other,
                ), str(backup))
                if found is None:
                    return DatabasePairRestore(_refused("backup-gone", guidance=(
                        f"The backup {backup} is no longer beside the {role} database."
                    )))
                backup = found.path
            try:
                restored = restore_database(
                    main, backup,
                    history=role == "history",
                    claim=claim,
                    now=now,
                    held_open=held_open, other=other,
                )
            except DatabaseRestoreFailed as error:
                reason = "restore-unconfirmed" if error.unconfirmed else "restore-failed"
                return DatabasePairRestore(
                    _refused(reason, guidance=str(error), facts=error.facts), kept=error.kept,
                    auto_prune_disabled=disable_pruning() if error.unconfirmed else None,
                )
            disabled = disable_pruning()
            contract = validate_database_pair(ledger, history, settings=settings)
            instance_id = (
                restored.instance_id if role == "ledger"
                else read_ledger_instance(ledger, claim=claims.ledger)
            )
    except DatabaseClaimRefused as error:
        # DatabaseRestoreInUse carries the pre-restore backup it left.
        kept = getattr(error, "kept", None)
        if kept is None and role == "ledger" and task_references is not None and (
            tasks := task_references()
        ):
            return DatabasePairRestore(_tasks_hold_ledger(tasks), tasks=tasks)
        return DatabasePairRestore(_in_use(error), kept=kept)
    except DatabaseRestoreRefused as error:
        return DatabasePairRestore(
            _refused(error.reason, guidance=str(error), facts=error.facts)
        )
    except DatabaseBackupFailed as error:
        return DatabasePairRestore(_refused(
            error.reason, guidance=str(error), facts=replace(error.facts, restoring=True),
        ))
    except (sqlite3.Error, OSError) as error:
        # Met before the point of no return: restore_database reports any
        # later failure as unconfirmed.
        return DatabasePairRestore(_unavailable("restore-failed", error))
    return DatabasePairRestore(contract, restored, ledger_instance_id=instance_id, auto_prune_disabled=disabled)
