"""The command line's owner of typed errors (M2-B17).

One table names every public error class that core, db, workflows, the
dispatcher and the service define, as one of:

- ``Row``: its exit, ``reason``, ``reason_detail``, the lead and guidance the
  command prints, and whether it leaves nothing changed. Every broad CLI
  handler asks the table first, and so does ``main()`` before its
  unexpected-error end, in text mode too.
- ``Site``: rendered by the named command functions themselves, either from
  the payload it carries or with wording only that command can give (which of
  its paths or roots, which phase).
- ``Unreachable``: the CLI cannot receive it, for the reason given.

Keys are qualified class names, not classes: interfaces import neither core
nor db (the import contracts in ``pyproject.toml``), and a name needs no
re-export. ``tests/interfaces/test_cli_error_owner.py`` keeps the keys equal to
the classes the source defines.

``Effect.NOTHING`` says every raiser of the class raises before its own
operation writes anything. Whether a command may say nothing was changed is
also decided by the phase it reached (``cli._typed_end``): the stricter wins.
Past a write or a settled session a row's refusal is not one (exit ``3`` says
nothing was changed), so it ends ``could-not-finish`` with the row's detail.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from namisync.interfaces.database_guidance import SETTINGS_UNAVAILABLE


# COMMANDLINE "Output And Exit Status"; cli.py's EXIT_* names.
_USAGE, _REFUSED, _FAILED = 2, 3, 4


class Effect(Enum):
    NOTHING = "nothing"
    UNDETERMINED = "undetermined"


@dataclass(frozen=True, slots=True)
class Row:
    exit: int
    reason: str
    # A typed code, or how to read one from the error; None gives null.
    detail: str | Callable[[BaseException], str | None] | None
    lead: str
    guidance: str
    effect: Effect


@dataclass(frozen=True, slots=True)
class Site:
    functions: tuple[str, ...]
    why: str


@dataclass(frozen=True, slots=True)
class Unreachable:
    why: str


Entry = Row | Site | Unreachable

_LIMIT = Row(
    _REFUSED, "admission-refused", "population-limit", "Refused",
    "This command would read or hold more than 150,000 rows at once, the most "
    "NamiSync handles in one piece. Narrow it to fewer files, such as a smaller "
    "root or fewer --path values.",
    Effect.NOTHING,
)
_PAIR = Row(
    _REFUSED, "database-pair-refused", None, "Database refused",
    "Run namisync check, with the same database options, to see what each "
    "database needs.",
    Effect.NOTHING,
)
DATABASE_IN_USE = Row(
    _REFUSED, "admission-refused", None, "Refused",
    "Another NamiSync window or command is using the databases. Let it finish, "
    "then run this command again.",
    Effect.NOTHING,
)
_WRITERS = Unreachable(
    "raised by ledger and History writers, which the CLI reaches only inside "
    "sessions, where the dispatcher settles it as recording or audit degradation"
)
_MAINTENANCE = Unreachable(
    "raised only inside the upgrade, backup and restore workflows, which return "
    "it as a refused contract the command renders"
)
_IN_WORKER = Unreachable(
    "raised only inside a session worker; the dispatcher settles it as the "
    "session's result"
)
_COMMAND_INPUT = (
    "_run_sync", "_run_location_workflow", "_run_history", "_run_maintenance",
    "_change_missing_visibility", "_main",
)

TABLE: dict[str, Entry] = {
    # core
    "namisync.core.evidence.HasherContractError": _IN_WORKER,
    "namisync.core.execution.CommitTokenError": Site(
        ("_run_sync",), "the --commit value's codec refusal; the token is never echoed",
    ),
    "namisync.core.integrity.IntegrityCandidateLimitError": _LIMIT,
    "namisync.core.integrity.UnsupportedVerification": _IN_WORKER,
    "namisync.core.pathing.PathValidationError": Site(
        _COMMAND_INPUT,
        "a path text NamiSync refuses: each command's input or configuration "
        "handler names which of its paths",
    ),
    "namisync.core.recovery.RecoveryRefused": Unreachable(
        "only the desktop owner writes or discards saved tasks"
    ),
    "namisync.core.recovery.RecoveryUncertain": Unreachable(
        "only the desktop owner commits saved task changes"
    ),
    "namisync.core.recovery.ResumeBlocked": Unreachable(
        "the dispatcher holds a desktop resume blocked before workflow entry"
    ),
    "namisync.core.root_authority.RootAuthorityError": Site(
        ("_run_sync", "_run_location_workflow"),
        "an unusable root: each command's input handler names its roots",
    ),
    "namisync.core.scalars.ScalarDomainError": Site(
        ("_run_sync", "_run_location_workflow"),
        "a number outside its stored domain: each command's input handler names "
        "what it was given",
    ),
    "namisync.core.session.Canceled": _IN_WORKER,
    "namisync.core.session.IllegalTransition": Unreachable(
        "the dispatcher's state-machine check on transitions it decided under its "
        "own lock; an escape is a dispatcher defect, reported as unexpected"
    ),
    "namisync.core.session.PauseRequested": _IN_WORKER,
    "namisync.core.session.SessionAdmissionRefused": Site(
        ("_run_sync", "_run_location_workflow"),
        "names the phase refused: planning, execution or the location command",
    ),
    # db
    "namisync.db.adoption.LedgerChanged": Unreachable(
        "Only Browse reviews or commits checksum adoption.",
    ),
    "namisync.db.claims.DatabaseClaimRefused": DATABASE_IN_USE,
    "namisync.db.claims.DatabaseInUse": DATABASE_IN_USE,
    "namisync.db.claims.DatabaseMaintenanceActive": DATABASE_IN_USE,
    "namisync.db.connections.DatabaseLocationError": Site(
        ("_run_sync", "_run_location_workflow"),
        "a database inside a root: each command's input handler names its roots",
    ),
    "namisync.db.contracts.DatabaseArtifactsChanged": Row(
        _REFUSED, "admission-refused", None, "Refused",
        "A database changed while NamiSync was reading it. Close other NamiSync "
        "windows and commands, then run this command again.",
        Effect.NOTHING,
    ),
    "namisync.db.contracts.DatabaseBusyError": DATABASE_IN_USE,
    "namisync.db.contracts.DatabaseDamagedError": _PAIR,
    "namisync.db.contracts.DatabaseJournalError": _PAIR,
    "namisync.db.contracts.DatabaseMissingError": _PAIR,
    "namisync.db.history.HistoryIntegrityError": Row(
        _FAILED, "history-unreadable", None, "History could not be read",
        "History's records failed an integrity check. Run namisync check, with "
        "the same database options; with a backup made by namisync backup, "
        "namisync restore history <backup file> replaces it.",
        # Received only from History's readers; its writers run in sessions.
        Effect.NOTHING,
    ),
    "namisync.db.history.HistoryNoteInvalid": Unreachable(
        "raised only by HistoryStore.save_note, which only the runtime's "
        "save_history_note calls; it returns it as a refused view, and no CLI "
        "command saves a note"
    ),
    "namisync.db.maintenance.DatabaseCreationFailed": _MAINTENANCE,
    "namisync.db.maintenance.DatabaseRestoreFailed": _MAINTENANCE,
    "namisync.db.maintenance.DatabaseRestoreInUse": _MAINTENANCE,
    "namisync.db.maintenance.DatabaseRestoreRefused": _MAINTENANCE,
    "namisync.db.migration.DatabaseBackupFailed": _MAINTENANCE,
    "namisync.db.migration.DatabaseMigrationFailed": _MAINTENANCE,
    "namisync.db.presets.PresetsRefused": Unreachable(
        "raised only by the presets store, which only the runtime's presets "
        "methods call; each returns it as a refused view, and no CLI command "
        "reaches presets (M2-B13a)"
    ),
    "namisync.db.recorder.AmbiguousVolumeError": _WRITERS,
    "namisync.db.recorder.MappingRestoreRequired": _WRITERS,
    "namisync.db.recorder.MappingValidationError": _WRITERS,
    "namisync.db.recorder.StaleRecordingError": _WRITERS,
    "namisync.db.recorder.VisibilityWriteFailed": Site(
        ("_change_missing_visibility",), "the writer confirms that no visibility change committed",
    ),
    "namisync.db.recorder.VolumeRebindRequired": _WRITERS,
    "namisync.db.recovery.RecoveryRejected": Unreachable(
        "the CLI only checks saved work for maintenance, which converts rejection to OSError"
    ),
    "namisync.db.repositories.ExecutionEvidenceSubjectLimitError": _LIMIT,
    "namisync.db.repositories.InventoryCursorError": Row(
        _USAGE, "input", "listing-cursor", "Input error",
        "Give the row the last page named after --after, with the same "
        "--location-id, or leave --after out to start from the first row.",
        # Raised only by the ledger's page reader, before it reads a row.
        Effect.NOTHING,
    ),
    "namisync.db.repositories.InventoryPopulationLimitError": _LIMIT,
    "namisync.db.schema.DatabaseAdmissionError": Site(
        (
            "_run_history", "_run_recent", "_run_locations", "_list_rows",
            "_change_missing_visibility", "_run_location_maintenance", "_without_ledger",
        ),
        "History's refusal, followed with exactly the database options given; "
        "the ledger readers' refusal, followed with the pair selected",
    ),
    "namisync.db.schema.DatabaseMigrationRequired": _PAIR,
    "namisync.db.schema.DatabaseNewerVersion": _PAIR,
    "namisync.db.schema.DatabaseRoleMismatch": _PAIR,
    "namisync.db.schema.LedgerIsBackup": _PAIR,
    "namisync.db.schema.SchemaResetRequired": _PAIR,
    "namisync.db.settings.SettingsFormatError": Row(
        _USAGE, "configuration", None, "Configuration error",
        SETTINGS_UNAVAILABLE,
        Effect.NOTHING,
    ),
    "namisync.db.writer.RecordingBusyError": _WRITERS,
    "namisync.db.writer.RecordingError": _WRITERS,
    "namisync.db.writer.TokenConflictError": _WRITERS,
    # dispatcher
    "namisync.dispatcher.contracts.AdmissionClosed": Unreachable(
        "the dispatcher stops admitting only in NamiSyncService.close, which each "
        "command calls last"
    ),
    "namisync.dispatcher.contracts.SessionCleanupPending": Unreachable(
        "raised at admission only after an earlier admission's rollback failed, "
        "and to an observer of a session closing without a result; a command "
        "admits again only after its earlier admission succeeded, and closes a "
        "session only after its result"
    ),
    "namisync.dispatcher.contracts.SessionNotFound": Row(
        _FAILED, "did-not-settle", None, "Session not found",
        "NamiSync no longer holds a session this command started.",
        Effect.UNDETERMINED,
    ),
    "namisync.dispatcher.contracts.SessionNotTerminal": Unreachable(
        "raised by closing a session that has no result; the CLI closes one only "
        "after its result, in a best-effort cleanup handler"
    ),
    "namisync.dispatcher.contracts.UnknownWorkflowKind": Unreachable(
        "the service submits only the kinds its workflow registry registers"
    ),
    # service
    "namisync.interfaces.service.CommandIdConflictError": Unreachable(
        "raised only for a reused command id; the CLI passes none"
    ),
    "namisync.interfaces.service.LocationResolutionError": Site(
        ("_run_location_workflow",), "renders the location resolution it carries",
    ),
    "namisync.interfaces.service.PlanningRefusedError": Unreachable(
        "only desktop task starts and replacements admit a Setup option view"
    ),
    "namisync.interfaces.service.SyncPathInputError": Site(
        ("_run_sync",), "a refused root pair, worded for the sync roots",
    ),
    # workflows
    "namisync.workflows.comparison.ComparisonLocationUnavailable": Unreachable(
        "only Browse on the desktop starts a comparison"
    ),
    "namisync.workflows.database_pair.DatabasePairInitializationError": Row(
        _FAILED, "could-not-start", None, "The databases could not be created",
        "Check that the database folders can be created and written, then run the "
        "command again; namisync check shows what is there now.",
        # Its owned files are retracted, but that cleanup can be incomplete.
        Effect.UNDETERMINED,
    ),
    "namisync.workflows.database_pair.DatabasePairRefusedError": Row(
        _REFUSED, "database-pair-refused", lambda error: error.contract.reason,
        "Refused",
        "Run namisync check, with the same database options, to see what each "
        "database needs.",
        Effect.NOTHING,
    ),
    "namisync.workflows.execution_review.RetainedExecutionReadLimitError": _LIMIT,
    "namisync.workflows.inventory.IntegrityLedgerChanged": _IN_WORKER,
    "namisync.workflows.inventory.LiteralLocationChanged": Unreachable(
        "only the desktop retains a checked literal folder choice between admissions"
    ),
    "namisync.workflows.inventory.RememberedLocationGone": Site(
        ("_run_location_workflow",), "an unknown location, worded as every command's",
    ),
    "namisync.workflows.inventory.RememberedLocationReplaced": Site(
        ("_run_location_workflow", "_change_missing_visibility", "_run_locations"),
        "a ledger replaced between steps: preserve completed scans and refuse missing changes, "
        "retry --run by run or look up location ids afresh",
    ),
    "namisync.workflows.inventory.VolumeResolutionRequired": Unreachable(
        "the service turns it into LocationResolutionError at a location start; "
        "plan admission and placement checks catch it as ValueError"
    ),
    "namisync.workflows.inventory_projection.InventoryProjectionPopulationLimitError": _LIMIT,
    "namisync.workflows.models.CommitTokenMismatch": Site(
        ("_run_sync",), "renders the reviewed and current token fields it carries",
    ),
    "namisync.workflows.models.ForgetRefused": Site(
        ("_run_location_maintenance",),
        "names its refusal: an unknown location, a change since review, the "
        "ledger in use, or the desktop's own tasks",
    ),
    "namisync.workflows.models.HistoryCursorError": Row(
        _USAGE, "input", "history-cursor", "Input error",
        "Copy the cursor the last page printed after --after, with the same "
        "--kind and --since, or leave --after out to start from the newest run.",
        # Raised only by History's run-list reader, before it reads.
        Effect.NOTHING,
    ),
    "namisync.workflows.models.PlanFiltersRefused": Row(
        _USAGE, "input", "merged-filters", "Input error",
        "Together they may hold at most 64 patterns, each up to 1,024 bytes and "
        "16,384 in all, and a pattern already saved counts again when --exclude "
        "gives it. Give fewer --exclude patterns, or change the saved filters with "
        "namisync settings set filters (namisync settings show lists them).",
        # Raised while the plan request is built, before a session is submitted.
        Effect.NOTHING,
    ),
    "namisync.workflows.models.PurgeRefused": Site(
        ("_run_location_maintenance",),
        "names its refusal as forget's does: an unknown location, a change since "
        "review, the ledger in use, or the desktop's own tasks",
    ),
    "namisync.workflows.node_tree.NodeTreePopulationLimitError": _LIMIT,
    "namisync.workflows.runtime.PlanSettingsReadError": Row(
        _FAILED, "could-not-finish", "settings-read", "Settings could not be read",
        "Check that settings.json beside the ledger database can be read, then try again.",
        Effect.NOTHING,
    ),
    "namisync.workflows.runtime.PruneRefused": Site(
        ("_review_prune", "_run_prune"), "uses the History remedy or asks for a fresh review of the same dates",
    ),
    "namisync.workflows.selection.SelectionRequestError": Site(
        ("_run_sync",), "names the unknown and left-out operation ids it carries",
    ),
    "namisync.workflows.storage.StorageLocationUnavailable": Unreachable(
        "only Browse on the desktop starts a Storage scan"
    ),
    "namisync.workflows.sync.LedgerInstanceChanged": _IN_WORKER,
}


def entry_for(error_type: type) -> Entry | None:
    """The nearest entry along ``error_type``'s MRO, or None for a class no layer defines."""

    for cls in error_type.__mro__:
        entry = TABLE.get(f"{cls.__module__}.{cls.__qualname__}")
        if entry is not None:
            return entry
    return None
