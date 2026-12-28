"""Local composition root for workflows, persistence, and audit."""

from __future__ import annotations

import json
import os
import platform
import sqlite3
import stat
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import AbstractContextManager, closing, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, fields, replace
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from threading import Lock
from uuid import uuid4

from namisync.core.execution import (
    Commitment,
    CommitToken,
    ExecutionSet,
    RecordingSpec,
    TaskRecordingIssue,
)
from namisync.core.database_work import DatabaseWorkReporter
from namisync.core.recovery import RecoveryExecution, RecoveryQueue, RecoveryRefused, RecoveryStore, RecoveryTask, ResumeBlocked
from namisync.core.evidence import ContentEvidence, RecordingStatus
from namisync.core.exception_graph import retire_exception_graph
from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, StateChanged
from namisync.core.integrity import (
    INTEGRITY_CANDIDATE_ROW_LIMIT,
    IntegrityCandidateLimitError,
    IntegrityOutcome,
    IntegrityMode,
    IntegritySelection,
    RecordDisposition,
    VerifierContext,
)
from namisync.core.models import ScanResult, VolumeEvidence, VolumeId
from .shell_paths import ShellPath
from namisync.core.review import MAX_PLAN_REVIEW_ROWS
from namisync.core.pathing import (
    PathValidationError,
    fold_validated_path,
    from_extended_length_path,
    lexical_absolute_path,
    logical_error_text,
    normalize_relative_path,
    to_extended_length_path,
    validate_relative_path,
)
from namisync.core.place_identity import file_set_member, is_at_or_under, same_place
from namisync.core.planning import (
    DeletionPolicy,
    FilterSet,
    IdentityDestinationPolicy,
    MappingSnapshot,
    OperationKind,
    Plan,
    PlanOperation,
    PreservationPolicy,
    SyncOptions,
    calculate_required_bytes,
)
from namisync.core.recording import (
    FinishRunCommand,
    HostCommand,
    InventoryVisibilityAction,
    LocationCommand,
    MappingCommand,
    SyncRunCommand,
    VolumeCommand,
)
from namisync.core.session import (
    Disposition,
    FailureDetail,
    OperationResult,
    PauseRequested,
    PhaseResult,
    PhaseStatus,
    SessionAdmissionRefused,
    ResourceId,
    SessionId,
    SessionRecord,
    SessionState,
    is_terminal,
)
from namisync.core.scalars import (
    MAX_REQUEST_ID_UTF8_BYTES,
    MAX_SIGNED_64,
    require_safe_int,
    require_utf16_path,
    require_utf8_text,
    scalar_64_to_text,
)
from namisync.db.claims import (
    DATABASE_FILE_SUFFIXES, DatabaseClaim, DatabaseInUse, DatabaseMaintenanceActive,
    acquire_database_claim, acquire_existing_shared_claim, claim_path,
    require_database_writable,
)
from namisync.db.connections import is_sqlite_busy, validate_database_path
from namisync.db.contracts import (
    DATABASE_UNAVAILABLE_DIRECTION, DatabaseBusyError, DatabaseConnectionOwner,
    DatabaseDamagedError, DatabaseJournalError, DatabaseMissingError,
)
from namisync.db.adoption import LedgerChanged, commit_adoption
from namisync.db.forget import ForgetCheck, commit_location_forget, is_forget_token
from namisync.db.maintenance import database_exists
from namisync.db.prune import (
    PRUNE_TOKEN_LENGTH, HistoryPruneResult, HistoryPruneReview, PruneCheck,
    auto_prune_batch, commit_history_prune, is_prune_token, last_pruned, review_history_prune,
)
from namisync.db.purge import PurgeCheck, commit_location_purge
from namisync.db.history import (
    DEFAULT_HISTORY_WINDOW_POLICY,
    MAX_HISTORY_PAGE_SIZE,
    HistoryAttempt,
    HistoryClassificationQuery,
    HistoryContext,
    HistoryEventPage,
    HistoryForgetRun,
    HistoryIntegrityError,
    HistoryItemPage,
    HistoryNoteInvalid,
    HistoryObserver,
    HistoryRepository,
    HistoryRunSummary,
    HistoryStore,
    HistorySummaryCursor,
)
from namisync.db.recorder import LedgerRecorder, SyncRunRecorder
from namisync.db.recovery import (
    DesktopRecovery, RECOVERY_NAME, RecoveryRejected, recovery_path, saved_work_blocks,
)
from namisync.db.repositories import (
    InventoryCursorError,
    InventorySnapshot,
    LedgerLineage,
    MAX_LINEAGE_LOCATIONS,
    LedgerRepository,
    LocationSnapshot,
)
from namisync.db.presets import (
    InventoryPreset,
    PresetLocation,
    PresetStore,
    PresetsRefused,
    PresetsState,
    SyncPreset,
    preset_name_key,
    require_preset_name,
)
from namisync.db.settings import (
    MAX_KEEP_DAYS as MAX_KEEP_DAYS,
    SemanticSettings,
    SemanticSettingsPatch,
    SemanticSettingsStore,
)
from namisync.db.schema import (
    DatabaseAdmissionError, DatabaseMigrationRequired, DatabaseNewerVersion, DatabaseRoleMismatch,
    SchemaResetRequired,
)
from namisync.db.writer import DEFAULT_RETRY_TIMEOUT_SECONDS, RecordingBusyError, RecordingError
from namisync.modules.executor import (
    ExecutorPolicies,
    NativeCopyBackend,
    NativeFileSystem,
    SystemClock,
    execute,
)
from namisync.modules.planner import plan, snapshot_plan_options
from namisync.modules.preflight import LocalObservationFileSystem, observe, preflight
from namisync.modules.scanner import NativeScannerBackend, WalkingScanner, storage_root
from namisync.modules.verifier import baseline, rebaseline, verify, verify_post_copy

from .storage import STORAGE_KIND, StorageCheckpoint, StorageInvocation, StorageLocationUnavailable, StorageRequest, StorageSnapshot
from .comparison import (
    COMPARISON_KIND, AdoptionRefusal, AdoptionResult, AdoptionReview, AdoptionSelection, ComparisonCheckpoint,
    ComparisonInvocation, ComparisonLocationUnavailable, ComparisonRequest, ComparisonSnapshot, review_adoption,
)
from .inventory import (
    IntegrityDependencies,
    IntegrityRequest,
    IntegrityRunner,
    IntegrityWorkflowRequest,
    InventoryDependencies,
    InventoryDetails,
    InventoryRequest,
    InventoryWorkflowRequest,
    LocationCandidate,
    LocationCandidateResult,
    LocationCandidateState,
    LocationBinding,
    MountedVolumeResolver,
    NativeMountedVolumeResolver,
    VolumeResolutionState,
    Scanner,
    RememberedLocationReplaced,
    RememberedLocations,
    PresetLocationAdmission,
    admit_location_candidate as admit_candidate,
    admit_preset_location,
    bind_integrity_request,
    bind_inventory_request,
    change_inventory_visibility,
    run_integrity,
    run_inventory,
    remembered_locations as project_remembered_locations,
    resolve_binding,
    resolve_reviewed_binding,
    settle_canceled_integrity,
    settle_failed_integrity,
    validate_location_candidate_pair,
    _join_volume_root,
)
from .execution_review import (
    RETAINED_EXECUTION_READ_LIMIT,
    RetainedExecutionReview,
    admit_execution_evidence_subjects,
    admit_execution_ids,
    build_retained_execution_review,
    copied_path_scope,
    is_successful_copy,
    live_copy_operations,
    read_execution_evidence as classify_execution_evidence,
    read_live_copy_evidence,
    read_retained_integrity_items,
    read_retained_operation_items,
    retained_evidence_subjects,
    successful_copied_paths,
)
from .database_maintenance import (
    DatabaseLeftoverListing,
    RestoreReview,
    DatabasePairBackup,
    DatabasePairCheck,
    DatabasePairReset,
    DatabasePairRestore,
    DatabaseRestore,
    ResetReview,
    backup_database_pair,
    check_database_pair,
    delete_listed_file,
    list_pair_leftovers,
    listed_backup,
    reset_one_database,
    restore_database_from_backup,
)
from .database_pair import (
    DatabasePairContract,
    DatabasePairRefusedError,
    DatabasePairState,
    DatabasePairUpgrade,
    classify_database_pair,
    classify_ledger,
    ensure_database_pair,
    initialize_database_pair,
    require_database_paths,
    upgrade_database_pair,
)
from .models import (
    InventoryPublication,
    ExecuteContinuation,
    ExecutionCheckpoint,
    ExecutionDetails,
    ExecutionEvidenceSubject,
    ExecutionEvidenceWindow,
    ExecutionRequest,
    RetainedExecutionBinding,
    RetainedExecutionItemWindow,
    RetainedExecutionSummary,
    RetainedIntegrityItemWindow,
    RetainedInventoryIntegrity,
    HistoryEventView,
    HistoryEventPageView,
    HistoryItemPageView,
    HistoryItemView,
    HistoryCursorError,
    HistoryLocationView,
    HistoryNoteSaveView,
    HistoryRunPageView,
    HistoryRunSummaryView,
    CommitMismatch,
    CommitTokenMismatch,
    ForgetRefusal,
    ForgetRefused,
    ForgetResultView,
    ForgetReviewView,
    ForgetTaskReference,
    HistoryRemedy,
    HistoryRemedyKind,
    MaintenanceRecord,
    LedgerLocationPageView,
    LedgerLocationView,
    LedgerReferences,
    LocationCountsView,
    MissingRowScope,
    MissingVisibilityCounts,
    PlanArtifact,
    PlanFiltersRefused,
    PlanOperationView,
    PlanOptionOverrides,
    PlanRequest,
    PlanReview,
    PurgeRefused,
    PurgeResultView,
    PurgeReviewView,
    RunScope,
    RunScopeRefusal,
    UnfinishedRunView,
    WorkflowPreparation,
    unmounted_location_text,
)
from .sync import (
    SyncDependencies,
    _execute_continuation_phase,
    _verify_phase,
    refusal_views,
    require_planned_ledger,
    run_execution,
    run_plan,
    settle_canceled_execution as settle_canceled_sync_execution,
    settle_failed_execution as settle_failed_sync_execution,
)
from .node_tree import NodeTree, NodeTreeKind, NodeTreeMember, build_node_tree
from .queued import CommittedPlan, PackedPlans, PlanPrefix, decode_input, encode_input
from .selection import (
    SELECTION_EXCLUSION_REASONS,
    ExecutionSelection,
    SelectionRequest,
    SelectionRequestError,
    derive_execution_selection,
    require_derived_execution_selection,
    resolve_selection_request,
)
from .views import (
    InventoryRowPageView,
    PreservationSettingsView,
    RecordingIssueView,
    ReviewFactLimitView,
    ResultClassificationFacts,
    SemanticSettingsPatchView,
    SemanticSettingsView,
    SavedSettingsView,
    SettingsSaveView,
    SetupOptionsView,
    classify_result_facts,
    inventory_row_view,
    phase_result_view,
    result_item_view,
    operation_result_view,
    session_event_view,
    setup_defaults_view,
    setup_options_view,
)
from .presets import (
    PresetApplicationView,
    PresetAvailabilityView,
    PresetChangeView,
    PresetProbeView,
    PresetsView,
    preset_folders_key,
    preset_view,
)


# History finalization is an independently degradable axis, so it retries for
# less than the ledger's generic bound: exhausting it costs one audit row and
# an honest ``audit=degraded``, never filesystem or integrity truth. Every
# derived audit and shutdown bound scales from this value, so keeping it well
# under the generic default is what keeps window close responsive. It limits how
# long the database gives History no turn, not the wait behind other commits.
HISTORY_WRITER_RETRY_TIMEOUT_SECONDS = 5.0
if HISTORY_WRITER_RETRY_TIMEOUT_SECONDS > DEFAULT_RETRY_TIMEOUT_SECONDS:
    raise AssertionError(
        "history retry must not exceed the generic serialized-writer bound"
    )


_HISTORY_CLASSIFICATION_QUERY = HistoryClassificationQuery(
    excluded_operation_reasons=tuple(sorted(SELECTION_EXCLUSION_REASONS)),
    noop_operation_kind=OperationKind.NOOP.value,
)


PLAN_KIND = "sync-plan"
EXECUTION_KIND = "sync-execution"
INVENTORY_KIND = "inventory"
BASELINE_KIND = "baseline"
VERIFY_KIND = "verify"
REBASELINE_KIND = "rebaseline"
FORGET_KIND = "forget"
PURGE_KIND = "purge"
ADOPTION_KIND = "adoption"
RESTORE_KIND = "restore"
RESET_KIND = "reset"
PRUNE_KIND = "prune"

_INTEGRITY_KINDS = {
    BASELINE_KIND: IntegrityMode.BASELINE,
    VERIFY_KIND: IntegrityMode.VERIFY,
    REBASELINE_KIND: IntegrityMode.REBASELINE,
}
# The activity kinds History records a run as, in the order a filter offers them.
HISTORY_ACTIVITY_KINDS = (
    "sync", COMPARISON_KIND, ADOPTION_KIND, INVENTORY_KIND, BASELINE_KIND, VERIFY_KIND, REBASELINE_KIND, "purge", "forget",
    RESTORE_KIND,
    RESET_KIND,
    PRUNE_KIND,
)
# The most missing rows one page of a visibility change reads before changing them.
_MISSING_VISIBILITY_PAGE_ROWS = 1_000


def is_history_activity_filter(value: object) -> bool:
    """No restriction, one known activity, or a tuple of distinct activities."""
    if value is None or type(value) is str:
        return value is None or value in HISTORY_ACTIVITY_KINDS
    return (
        type(value) is tuple
        and 2 <= len(value) <= len(HISTORY_ACTIVITY_KINDS)
        and all(type(kind) is str and kind in HISTORY_ACTIVITY_KINDS for kind in value)
        and len(set(value)) == len(value)
    )


def _visibility_counts(counts: Counter[str]) -> MissingVisibilityCounts:
    return MissingVisibilityCounts(
        rows=sum(counts.values()),
        applied=counts["applied"],
        noop=counts["noop"],
        stale=counts["stale"],
        conflict=counts["conflict"],
    )


def _missing_scope_keys(
    paths: tuple[str, ...], whole_location: bool,
) -> tuple[str | None, ...]:
    """The path keys a visibility change ranges over, or ``(None,)`` for the location.

    A key at or under another given key is left out, so no row is in two
    ranges; ``PathValidationError`` for a path that is not a safe relative path.
    """

    if type(paths) is not tuple or type(whole_location) is not bool:
        raise TypeError("visibility scope must be a path tuple and a bool")
    if (whole_location and paths) or not (whole_location or paths):
        raise ValueError("name either paths or the whole location")
    if whole_location:
        return (None,)
    keys = sorted({normalize_relative_path(path) for path in paths})
    kept: list[str] = []
    for key in keys:
        # Sorted, so an ancestor key comes before the keys under it.
        if not any(key.startswith(outer + "\\") for outer in kept):
            kept.append(key)
    return tuple(kept)


def _visibility_row_command_id(command_id: str, row_id: str) -> str:
    """One row's command id within a visibility change, as the service derives it."""

    digest = sha256()
    digest.update(command_id.encode("utf-8"))
    digest.update(b"\0")
    digest.update(row_id.encode("utf-8"))
    return digest.hexdigest()


def execution_selection_digest_hex(decision: ExecutionSelection) -> str:
    """Return the canonical commitment digest for one effective selection."""

    return decision.selection_digest.hex()


def _commit_token(artifact: PlanArtifact, decision: ExecutionSelection) -> CommitToken:
    return CommitToken(
        artifact.plan.fingerprint,
        decision.selection_digest,
        artifact.request.ledger_instance_id,
        len(decision.selection),
    )


def _override_plan_options(
    options: SyncOptions, overrides: PlanOptionOverrides,
) -> SyncOptions:
    """The saved options with one plan's overrides; nothing else changes."""

    def pick(value: bool | None, saved: bool) -> bool:
        return saved if value is None else value

    preservation = options.preservation
    try:
        filters = FilterSet(options.filters.patterns + overrides.exclude)
    except ValueError as error:
        raise PlanFiltersRefused(
            f"the saved filters hold {len(options.filters.patterns):,} pattern(s), and "
            f"with this plan's exclude patterns they exceed the filter limits: {error}"
        ) from error
    return replace(
        options,
        filters=filters,
        trash_on_update=pick(overrides.trash_on_update, options.trash_on_update),
        preservation=replace(
            preservation,
            preserve_created=pick(
                overrides.preserve_created, preservation.preserve_created
            ),
            preserve_acl=pick(overrides.preserve_acl, preservation.preserve_acl),
        ),
        propagate_source_casing=pick(
            overrides.propagate_source_casing, options.propagate_source_casing
        ),
    )


def require_commit_token_match(reviewed: CommitToken, current: CommitToken) -> None:
    """Refuse a reviewed token that names another ledger, plan or selection.

    The ledger is compared first, since a replaced ledger changes what any
    plan means; then the plan; then the selection, which a later command's
    selection flags must reproduce. The reviewed count is never compared.
    """

    if type(reviewed) is not CommitToken or type(current) is not CommitToken:
        raise TypeError("commit token comparison requires two commit tokens")
    if reviewed.ledger_instance_id != current.ledger_instance_id:
        difference = CommitMismatch.LEDGER_INSTANCE
    elif reviewed.plan_fingerprint != current.plan_fingerprint:
        difference = CommitMismatch.PLAN_FINGERPRINT
    elif reviewed.selection_digest != current.selection_digest:
        difference = CommitMismatch.SELECTION_DIGEST
    else:
        return
    raise CommitTokenMismatch(difference, reviewed, current)


def build_plan_node_tree(request_id: str, plan_value: Plan) -> NodeTree:
    """Build the workflow-owned hierarchy for one immutable plan artifact."""

    return build_node_tree(
        tree_kind=NodeTreeKind.PLAN,
        scope_identity=request_id,
        members=(
            NodeTreeMember(
                str(operation.op_id),
                operation.target_rel_path,
                normalize_relative_path(operation.target_rel_path),
                operation.kind.value == "mkdir"
                or operation.reason.value == "directory_cleanup",
            )
            for operation in plan_value.operations
        ),
    )


def validate_database_spelling(path: str) -> Path:
    """Check an app path before resolution and return its logical spelling."""

    if any(ord(char) < 32 for char in path):
        raise PathValidationError("path contains a control character")
    # Check native prefixes first. Preserve ordinary relative navigation.
    logical = from_extended_length_path(path)
    return validate_database_path(os.path.normpath(Path(logical).absolute()))


def default_database_paths() -> tuple[Path, Path]:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / "AppData" / "Local"
    # Only the PyInstaller release owns the live root (M2-A1).
    app = root / ("NamiSync" if getattr(sys, "frozen", False) else "NamiSync-Development")
    return app / "ledger.db", app / "history.db"


class PlanSettingsReadError(OSError):
    """Planning could not read the saved defaults before submission."""


class PruneRefused(Exception):
    def __init__(self, reason: str, message: str, remedy: HistoryRemedy | None = None):
        super().__init__(message)
        self.reason = reason
        self.remedy = remedy


@dataclass(frozen=True, slots=True)
class PruneReview(HistoryPruneReview):
    all_details_before: datetime
    changes_before: datetime


@dataclass(frozen=True, slots=True)
class PruneResult(HistoryPruneResult):
    history: MaintenanceRecord | None = None
    enabled: bool = False
    settings_failed: bool = False


def prune_removals(result: HistoryPruneResult) -> str:
    parts = []
    for stage, remaining in ((result.stage_one, False), (result.stage_two, True)):
        if not stage.runs:
            continue
        details = "detail" if stage.items == 1 else "details"
        runs = "run" if stage.runs == 1 else "runs"
        what = (f"all {stage.items:,} remaining {details}" if remaining
                else f"{stage.items:,} {details} without a change")
        parts.append(f"{what} from {stage.runs:,} {runs}")
    return "Removed " + " and ".join(parts) + "." if parts else "No details were removed."


InventoryChecksums = dict[tuple[str, str], ContentEvidence | None]


@dataclass(slots=True)
class _LiveExecution:
    started_at: datetime
    # Bound by the first recorder or restored with a pause. A reviewed
    # ledger stays on the commitment.
    ledger_instance_id: str | None = None
    copy_operations: dict[str, PlanOperation] | None = None


class LocalWorkflowRuntime:
    """Own injected local collaborators and workflow-owned result artifacts."""

    _recovery: DesktopRecovery | None = None

    def __init__(
        self,
        ledger_path: str | Path,
        history_path: str | Path,
        *,
        settings_path: str | Path | None = None,
        clock=None,
        host_key: str | None = None,
        host_name: str | None = None,
        resource_resolver: Callable[[str], VolumeId] | None = None,
        mounted_volume_resolver: MountedVolumeResolver | None = None,
        inventory_scanner: Scanner | None = None,
        integrity_runners: Mapping[IntegrityMode, IntegrityRunner] | None = None,
    ) -> None:
        self.ledger_path = validate_database_path(ledger_path)
        self.history_path = validate_database_path(history_path)
        self._recovery_paths = tuple(dict.fromkeys(
            main.parent / RECOVERY_NAME for main in (self.ledger_path, self.history_path)
        ))
        # The store owns the settings path's spelling: resolving the file
        # itself can race a save (M2-B18).
        self._settings_store = SemanticSettingsStore(
            self.ledger_path.parent / "settings.json"
            if settings_path is None
            else settings_path
        )
        self.settings_path = self._settings_store.path
        # By identity, so an admin-share or ``\\?\`` spelling of a database
        # main, its claim or a SQLite sidecar is refused too.
        if any(
            file_set_member(self.settings_path, main, ("", *DATABASE_FILE_SUFFIXES))
            is not None
            for main in (self.ledger_path, self.history_path, *self._recovery_paths)
        ):
            raise ValueError(
                "semantic settings must use a path distinct from both databases"
            )
        require_database_paths(self.ledger_path, self.history_path)
        # Beside settings.json; its placement is checked at each use, so a
        # misplaced presets file refuses presets only.
        self._preset_store = PresetStore(self.settings_path.parent / "presets.json")
        self.presets_path = self._preset_store.path
        self.clock = clock or SystemClock()
        self._desktop_family = ContextVar[str | None]("desktop_family", default=None)
        self.history_window_policy = DEFAULT_HISTORY_WINDOW_POLICY
        detected_host = platform.node().strip() or "unknown-host"
        self.host_key = host_key or detected_host
        self.host_name = host_name or detected_host
        self._scanner_backend = NativeScannerBackend()
        self._scanner = WalkingScanner(self._scanner_backend)
        self._mounted_volume_resolver = (
            mounted_volume_resolver
            or NativeMountedVolumeResolver(self._scanner_backend)
        )
        self._resource_resolver = resource_resolver or self._resolve_volume
        self._observation_fs = LocalObservationFileSystem()
        self._executor_fs = NativeFileSystem()
        # Path admission and startup logging also run in a wheel installed with --no-deps.
        from xxhash import xxh3_128

        self._hasher_factory = xxh3_128
        self._executor_policies = ExecutorPolicies(
            copy_backend=NativeCopyBackend(
                hasher_factory=self._hasher_factory
            ),
            clock=self.clock,
        )
        self._lock = Lock()
        self._close_lock = Lock()
        # The two owners below: their one adoption per role, every
        # classification against them, a pair's creation or update before
        # they exist, and their close. Never held across a maintenance run.
        self._database_pair_lock = Lock()
        # Held across each maintenance run and a restore's History record, so
        # ``close`` waits for both before it ends anything. Taken before every
        # other lock here but ``_close_lock``; nothing else waits for it.
        self._maintenance_lock = Lock()
        self._ledger_database: DatabaseConnectionOwner | None = None
        self._history_database: DatabaseConnectionOwner | None = None
        self._ledger_reader_lock = Lock()
        self._history_reader_lock = Lock()
        self._ledger_reader: LedgerRepository | None = None
        self._history_reader: HistoryRepository | None = None
        self._plans: dict[str, PlanArtifact | CommittedPlan] = {}
        self._packed_plans = PackedPlans()
        self._execution_details: dict[str, ExecutionDetails] = {}
        self._retained_execution_reviews: dict[str, RetainedExecutionReview] = {}
        self._retained_inventory_integrity: dict[str, RetainedInventoryIntegrity] = {}
        self._comparisons: dict[str, ComparisonSnapshot] = {}
        self._storage: dict[str, StorageSnapshot] = {}
        self._adoptions: dict[str, tuple[str, AdoptionSelection]] = {}
        self._inventory_details: dict[str, InventoryDetails] = {}
        self._live_executions: dict[str, _LiveExecution] = {}
        self._history_store: HistoryStore | None = None
        self._closing = False
        self._closed = False

        self._deps = SyncDependencies(
            scanner=self._scanner.scan,
            planner=plan,
            correspondence=self._correspondence,
            observation_fs=self._observation_fs,
            observer=observe,
            preflight=preflight,
            executor=execute,
            executor_policies=self._executor_policies,
            executor_fs=self._executor_fs,
            verifier=verify_post_copy,
            verifier_context=lambda context: VerifierContext(
                run=context,
                clock=self.clock,
                hasher_factory=self._hasher_factory,
            ),
            open_recording=self._open_recording,
            save_plan=self.save_plan,
            save_execution_details=self._save_execution_details,
            finish_existing_recording=self._finish_existing_recording,
            ledger_instance=self._ledger_instance_id,
            ledger_binding=self._execution_binding,
        )
        inventory_scan = inventory_scanner or self._scanner.scan
        self._inventory_deps = InventoryDependencies(
            ledger_path=self.ledger_path,
            scanner=inventory_scan,
            resolver=self._mounted_volume_resolver,
            clock=self.clock,
            host_key=self.host_key,
            host_name=self.host_name,
            save_details=self._save_inventory_details,
            database=self._database,
        )
        self._integrity_deps = IntegrityDependencies(
            ledger_path=self.ledger_path,
            scanner=inventory_scan,
            resolver=self._mounted_volume_resolver,
            clock=self.clock,
            host_key=self.host_key,
            host_name=self.host_name,
            save_details=self._save_inventory_details,
            database=self._database,
            verifier_context=lambda context: VerifierContext(
                run=context,
                clock=self.clock,
                hasher_factory=self._hasher_factory,
            ),
            runners=(
                {
                    IntegrityMode.BASELINE: baseline,
                    IntegrityMode.VERIFY: verify,
                    IntegrityMode.REBASELINE: rebaseline,
                }
                if integrity_runners is None
                else dict(integrity_runners)
            ),
        )

    def validate_database_contracts(self) -> DatabasePairContract:
        """Return the pair classification; a pair another process holds is ``database-in-use``."""

        self._require_open()
        with self._database_pair_lock:
            return classify_database_pair(
                self.ledger_path, self.history_path,
                ledger_database=self._ledger_database,
                history_database=self._history_database,
            )

    def classify_ledger_contract(self) -> DatabasePairState:
        """Whether the ledger alone can be used, whatever its History is (``classify_ledger``)."""

        self._require_open()
        with self._database_pair_lock:
            return classify_ledger(self.ledger_path, database=self._ledger_database)

    def adopt_database_contracts(self) -> DatabasePairContract:
        """Adopt both database owners now and validate the pair live through them.

        For a caller that has pinned a pair it classified ready (the desktop,
        after binding its files), so later work neither classifies the pair
        cold again nor adopts on first need. Each adoption is the owner's own
        cold file check and main-file identity, so a file replaced or edited
        since the caller's classification is checked afresh. If an owner
        cannot be adopted or the live check is not ready, the owners adopted
        here are closed and the pair is classified as
        ``validate_database_contracts`` does, cold for an owner not held
        before. A cold ready result cannot clear a busy refusal during
        adoption: a lock can permit a snapshot but block a live reader.
        """

        with self._database_pair_lock:
            self._require_open()
            adopted: list[str] = []
            contract: DatabasePairContract | None = None
            try:
                if self._ledger_database is None:
                    self._ledger_database = DatabaseConnectionOwner(self.ledger_path, history=False)
                    adopted.append("ledger")
                if self._history_database is None:
                    self._history_database = DatabaseConnectionOwner(self.history_path, history=True)
                    adopted.append("history")
                contract = classify_database_pair(
                    self.ledger_path, self.history_path,
                    ledger_database=self._ledger_database,
                    history_database=self._history_database,
                )
            except DatabaseBusyError as error:
                contract = DatabasePairContract(
                    DatabasePairState.REFUSED, error.reason, guidance=str(error),
                )
            except (sqlite3.Error, OSError):
                pass
            if contract is not None and contract.state is DatabasePairState.READY:
                return contract
            for role in reversed(adopted):
                if role == "history":
                    self._history_database.close()
                    self._history_database = None
                else:
                    self._ledger_database.close()
                    self._ledger_database = None
            fallback = classify_database_pair(
                self.ledger_path, self.history_path,
                ledger_database=self._ledger_database,
                history_database=self._history_database,
            )
            if (
                fallback.state is DatabasePairState.READY and contract is not None
                and contract.reason == DatabaseBusyError.reason
            ):
                return contract
            return fallback

    def initialize_database_contracts(self) -> DatabasePairContract:
        """Coordinately initialize a fresh pair without resetting existing data."""

        self._require_open()
        with self._database_pair_lock:
            return initialize_database_pair(
                self.ledger_path, self.history_path,
                ledger_database=self._ledger_database,
                history_database=self._history_database,
            )

    def upgrade_database_contracts(
        self, *, create: bool, report: DatabaseWorkReporter | None = None,
    ) -> DatabasePairUpgrade:
        """Migrate an older pair or complete an incomplete one; a no-op otherwise.

        ``create`` is the caller's permission to create a missing database.
        ``report`` observes each phase as ``upgrade_database_pair`` documents.
        Call it before this runtime opens either database: migration refuses
        while any connection, this process's included, has one open.
        """

        self._require_open()
        with self._database_pair_lock:
            return upgrade_database_pair(
                self.ledger_path, self.history_path, create=create, report=report,
            )

    def validate_database_paths(self) -> None:
        """Refuse a database path that cannot name a local file, with ``ValueError``.

        Opens no database and creates no file: the spelling check the claim
        and every database open apply first, asked before a maintenance call.
        """

        self._require_open()
        validate_database_path(self.ledger_path)
        validate_database_path(self.history_path)

    def check_databases(self) -> DatabasePairCheck:
        """Check each database under both exclusive claims, in any pair state.

        It may run while this runtime has both databases open.
        """

        with self._maintenance_lock:
            self._require_open()
            return check_database_pair(self.ledger_path, self.history_path)

    def list_database_leftovers(self) -> tuple[DatabaseLeftoverListing, ...]:
        """What interrupted operations and updates left beside each database, ledger first.

        Unlike ``check_databases`` it refuses no task: each role is listed
        under its own shared claim, held only for the listing.
        """

        self._require_open()
        return list_pair_leftovers(self.ledger_path, self.history_path)

    def delete_database_file(self, role: str, token: str) -> str:
        with self._maintenance_lock:
            self._require_open()
            return delete_listed_file(self.ledger_path, self.history_path, role, token)

    def review_restore(self, role: str, backup: str) -> RestoreReview:
        """What restoring a listed backup would use, and whether History can record it.

        Looks the backup's file name up in a new listing; opens no backup and
        writes nothing. What is wrong with a History about to be replaced says
        nothing of the one that will record its restore.
        """

        listing = next(
            listing for listing in self.list_database_leftovers() if listing.role == role
        )
        state, found = listing.state, None
        if listing.files is not None:
            found = listed_backup(listing.files, backup)
            if found is None:
                state = "gone"
        return RestoreReview(
            state, found, self._history_problem_note() if role == "ledger" else None,
        )

    def backup_databases(self) -> DatabasePairBackup:
        """Back up a ready pair under both exclusive claims, then rotate backups.

        It may run while this runtime has both databases open.
        """

        with self._maintenance_lock:
            self._require_open()
            return backup_database_pair(
                self.ledger_path, self.history_path, clock=self.clock,
            )

    def reset_database(
        self, role: str, confirm: Callable[[ResetReview], str | None],
    ) -> DatabasePairReset | None:
        with self._maintenance_lock:
            self._require_open()
            result = reset_one_database(
                self.ledger_path, self.history_path, role, confirm, clock=self.clock,
            )
            if result is None or result.reset is None:
                return result
            recording = _MaintenanceRecording(
                self, RESET_KIND, "database", role, str(result.reset.kept),
                ledger_instance=lambda: result.ledger_instance_id,
            )
            return replace(result, history=self._finish_recording(recording))

    def restore_database(
        self,
        role: str,
        backup: str | Path,
        *,
        task_references: Callable[[], tuple[ForgetTaskReference, ...]] | None = None,
        listed: bool = False,
    ) -> DatabasePairRestore:
        """Restore ``role`` (ledger or history) from a backup, updated in its image if older.

        It may run while this runtime has both databases open: an in-place
        restore keeps the file, its owner and its readers, which read the
        restored content next. A database that would be renamed aside is
        refused while this runtime holds it. ``task_references`` (the
        desktop's in-process check) names what refuses a ledger restore.
        ``listed`` says ``backup`` is a name the backup listing gave.
        A completed restore, and no other, is then recorded in History, with
        the claims released; the result's ``history`` says how that went.
        """

        with self._maintenance_lock:
            self._require_open()
            with self._database_pair_lock:
                owner = self._ledger_database if role == "ledger" else self._history_database
            result = restore_database_from_backup(
                self.ledger_path, self.history_path, role, backup, clock=self.clock,
                held_open=owner is not None, task_references=task_references, listed=listed,
                settings=self._settings_store,
            )
            if result.restore is None:
                return result
            return replace(result, history=self._record_restore(
                result.restore, result.ledger_instance_id,
            ))

    def _record_restore(
        self, restored: DatabaseRestore, ledger_instance_id: str | None,
    ) -> MaintenanceRecord:
        """Record a completed restore as one run whose own fields say what it was.

        Its subject is the database, with the cut a ledger backup records
        (``ledger@<UTC time>``); its source is the backup file, where it is
        now; its target is the kept file of the database replaced, if any.
        """

        moved = restored.source_moved_to
        recording = _MaintenanceRecording(
            self, RESTORE_KIND, "database",
            restored.role if restored.cut_at is None
            else f"{restored.role}@{restored.cut_at.isoformat()}",
            str(restored.source if moved is None else moved),
            # A backup moved from the database's place replaced no other file.
            None if restored.kept is None or moved is not None else str(restored.kept),
            ledger_instance=lambda: ledger_instance_id,
        )
        return self._finish_recording(recording)

    @staticmethod
    def _finish_recording(
        recording: _MaintenanceRecording, result: OperationResult | None = None,
    ) -> MaintenanceRecord:
        try:
            recording.end(result or OperationResult(SessionState.COMPLETED))
        finally:
            recording.close()
        return recording.result()

    def _ensure_database_contracts(self) -> DatabasePairContract:
        with self._database_pair_lock:
            return ensure_database_pair(
                self.ledger_path, self.history_path,
                ledger_database=self._ledger_database,
                history_database=self._history_database,
            )

    def _database(self, *, history: bool = False) -> DatabaseConnectionOwner:
        with self._database_pair_lock:
            self._require_open()
            if history:
                if self._history_database is None:
                    self._history_database = DatabaseConnectionOwner(self.history_path, history=True)
                return self._history_database
            if self._ledger_database is None:
                self._ledger_database = DatabaseConnectionOwner(self.ledger_path, history=False)
            return self._ledger_database

    def admit_location_candidate(
        self,
        candidate: LocationCandidate,
    ) -> LocationCandidateResult:
        self._require_open()
        return admit_candidate(
            candidate,
            ledger_path=self.ledger_path,
            backend=self._scanner_backend,
            resolver=self._mounted_volume_resolver,
            database=self._database,
        )

    def admit_plan_locations(
        self,
        source_path: str,
        target_path: str,
    ) -> tuple[LocationCandidateResult, LocationCandidateResult]:
        source_candidate = LocationCandidate.literal(source_path)
        target_candidate = LocationCandidate.literal(target_path)
        source = self.admit_location_candidate(source_candidate)
        target = self.admit_location_candidate(target_candidate)
        if (
            source.state is LocationCandidateState.RESOLVED
            and target.state is LocationCandidateState.RESOLVED
        ):
            validate_location_candidate_pair(source, target)
        return source, target

    def database_placement_admitted(
        self,
        roots: tuple[str, ...],
        *,
        selected_mount: str | None = None,
        selected_paths: tuple[str, ...] = (),
        paired: bool = False,
    ) -> bool:
        """Whether literal roots and selected paths admit, databases outside.

        Opens no database, so a caller can ask before migrating an older pair.
        ``paired`` also requires the two roots to form a plan's pair.
        """

        self._require_open()
        try:
            for selected in selected_paths:
                normalize_relative_path(selected)
            if paired:
                source, target = roots
                results = self.admit_plan_locations(source, target)
            else:
                results = tuple(
                    self.admit_location_candidate(
                        LocationCandidate.literal(root, selected_mount=selected_mount)
                    )
                    for root in roots
                )
            if any(
                result.state is not LocationCandidateState.RESOLVED
                or result.root_path is None
                for result in results
            ):
                return False
            self._validate_database_roots(
                tuple(result.root_path for result in results)
            )
        except (OSError, ValueError):
            return False
        return True

    def validate_plan_output_path(
        self, path: str | Path, source: str, target: str,
    ) -> Path:
        """Refuse, with ``ValueError``, a file written beside a plan where it must not be.

        The placement rule the databases follow, applied to a file an
        interface writes for a plan, and decided only by ``place_identity``,
        so every spelling of one place (``\\\\?\\``, an admin share, 8.3,
        case, a junction or hard link) gets one answer: not a database main
        or any file of its set (claim and SQLite sidecars), not the settings
        file (written through a random, exclusively created temporary, so it
        has no fixed-name set), and not at or under either root as given.
        A path NamiSync would not open (a device name, a stream, an
        ambiguous component) is refused first, then a folder or a missing
        parent folder. Opens no database and creates nothing; returns the
        path's logical absolute spelling.
        """

        self._require_open()
        try:
            logical = Path(lexical_absolute_path(path))
        except (PathValidationError, TypeError) as error:
            raise ValueError(
                f"{path} is not a path to an ordinary file: {error}"
            ) from None
        for role, main in (
            ("ledger", self.ledger_path), ("history", self.history_path),
            *(("recovery", path) for path in self._recovery_paths),
        ):
            suffix = file_set_member(logical, main, ("", *DATABASE_FILE_SUFFIXES))
            if suffix is not None:
                which = "database" if not suffix else f"database's {suffix} file"
                raise ValueError(f"{logical} is the {role} {which}")
        if same_place(logical, self.settings_path):
            raise ValueError(f"{logical} is the settings file")
        for role, root in (("source", source), ("target", target)):
            if is_at_or_under(logical, root):
                raise ValueError(f"{logical} is inside the {role} root {root}")
        if not logical.parent.is_dir():
            raise ValueError(f"the folder {logical.parent} does not exist")
        if logical.is_dir():
            raise ValueError(f"{logical} is a folder")
        return logical

    def remembered_locations(self) -> RememberedLocations:
        with self._ledger_read() as repository:
            return project_remembered_locations(
                repository.get_recent_sync_activity()
            )

    def ledger_exists(self) -> bool:
        """Whether there is a ledger to read; writes and opens nothing.

        False only for a truly empty place. A missing ledger beside files that
        may hold its records, or one whose folder cannot be read, is refused.
        """

        self._require_open()
        return self._database_exists(history=False)

    def _database_exists(self, *, history: bool) -> bool:
        main, other = self.ledger_path, self.history_path
        if history:
            main, other = other, main
        try:
            try:
                return database_exists(main, history=history, other=other)
            except DatabaseMissingError:
                # A restore renames the files in turn: while one runs, its claim
                # refuses here as in use; once none does, the place holds still.
                claim = acquire_existing_shared_claim(main)
                try:
                    return database_exists(main, history=history, other=other)
                finally:
                    if claim is not None:
                        claim.release()
        except OSError as error:
            raise DatabaseAdmissionError(DATABASE_UNAVAILABLE_DIRECTION) from error

    def list_locations(self, *, after: int | None = None, query: str = "") -> LedgerLocationPageView:
        """One page of the ledger's locations by id, after location ``after``; writes nothing.

        Search only the recorded path and volume identity, never live roots or inventory.
        """

        with self._ledger_read() as repository:
            page = repository.list_locations(after_location_id=after, matches=_location_filter(query))
        locations = tuple(
            LedgerLocationView(
                record.location.location_id,
                record.location.volume_id,
                record.volume_label,
                record.location.volume_relative_path,
                record.location.mount_hint,
                None if record.location.mount_hint is None else _join_volume_root(
                    record.location.mount_hint, record.location.volume_relative_path,
                ),
                record.created_at,
                record.last_seen_at,
            )
            for record in page.locations
        )
        return LedgerLocationPageView(
            locations, locations[-1].location_id if page.has_more else None,
        )

    def read_location_counts(self, location_id: int) -> LocationCountsView | None:
        """One location's rows by Inventory's states and its pairings, in one snapshot.

        Writes nothing and reads only that location's inventory rows, however
        many, plus the mappings table. None for a location the ledger does
        not hold, such as one forgotten since a listing named it.
        """

        with self._ledger_read() as repository:
            counts = repository.read_location_counts(location_id)
        if counts is None:
            return None
        return LocationCountsView(
            counts.location_id, counts.total, counts.verified, counts.unverified,
            counts.modified, counts.mismatched, counts.missing, counts.acknowledged,
            counts.mappings, counts.removed_mappings,
        )

    def review_forget(self, location_id: int) -> ForgetReviewView | None:
        """What forgetting a location removes, with its token; None if the ledger lacks it.

        Reads the ledger in one snapshot and writes nothing: the token digests
        every row it would delete or clear (``db.forget``). Also says whether
        History can record a forget now, as far as can be told without
        writing to it or creating a file.
        """

        with self._ledger_read() as repository:
            review = repository.review_location_forget(location_id)
        if review is None:
            return None
        location = review.location
        return ForgetReviewView(
            location.location_id,
            location.volume_id,
            location.volume_relative_path,
            location.mount_hint,
            _forget_location_text(location),
            review.inventory_rows,
            review.mappings,
            review.removed_mappings,
            review.correspondence_pairs,
            review.run_rows,
            review.token,
            self._history_problem_note(),
        )

    def _prune_cutoffs(
        self, all_details_days: int | None, changes_days: int | None,
        *, confirmed: tuple[int, int] | None = None,
    ) -> tuple[datetime, datetime]:
        self._require_open()
        settings = self._settings_store.read()
        if confirmed is not None and confirmed != (settings.all_details_days, settings.changes_days):
            raise PruneRefused("changed", "Settings changed.")
        days = replace(
            settings,
            all_details_days=settings.all_details_days if all_details_days is None else all_details_days,
            changes_days=settings.changes_days if changes_days is None else changes_days,
        )
        return self._cutoffs_for(days, self.clock.now().astimezone().date())

    @staticmethod
    def _cutoffs_for(days: SemanticSettings, day: date) -> tuple[datetime, datetime]:
        # Resolve each local midnight separately, with the offset on that date.
        today = datetime.combine(day, datetime.min.time())
        return (
            (today - timedelta(days=days.all_details_days)).astimezone(timezone.utc),
            (today - timedelta(days=days.changes_days)).astimezone(timezone.utc),
        )

    def disable_auto_prune(self) -> SavedSettingsView:
        self._require_open()
        return _saved_settings(self._settings_store.set_auto_prune(None))

    def last_pruned(self) -> tuple[date, int] | None:
        with closing(self._database(history=True).open_reader(self.history_path)) as connection:
            return last_pruned(connection)

    def prune_when_idle(self, day: date, after: int) -> int | None:
        """One automatic batch. A busy database or disabled setting ends this attempt."""

        if not self._maintenance_lock.acquire(blocking=False):
            raise PruneRefused("history-in-use", "Other maintenance is running.")
        try:
            self._require_open()
            self._automatic_settings()
            self._require_prunable_history()
            with acquire_database_claim(self.history_path, exclusive=True) as claim:
                # A restore may have turned pruning off before we got the claim.
                a, b = self._cutoffs_for(self._automatic_settings(), day)
                return auto_prune_batch(
                    self.history_path, database=self._database(history=True), claim=claim,
                    cutoff_a=a, cutoff_b=b, after=after,
                )
        except PruneRefused:
            raise
        except HistoryIntegrityError as error:
            raise PruneRefused("damaged-run", str(error)) from error
        except Exception as error:
            if isinstance(error, (DatabaseInUse, DatabaseBusyError)) or _holds_sqlite_lock(error):
                raise PruneRefused("history-in-use", "History is in use.") from error
            reason = "write-failed" if isinstance(error, (sqlite3.Error, OSError)) else "preparation"
            raise PruneRefused(reason, str(error)) from error
        finally:
            self._maintenance_lock.release()

    def _automatic_settings(self) -> SemanticSettings:
        try:
            settings = self._settings_store.read()
        except (ValueError, OSError, RecursionError) as error:
            raise PruneRefused("disabled", "Settings are unavailable.") from error
        if not settings.auto_prune:
            raise PruneRefused("disabled", "Automatic pruning is off.")
        return settings

    def _prune_review(self, a: datetime, b: datetime) -> tuple[PruneReview, str]:
        with closing(self._database(history=True).open_reader(self.history_path)) as connection:
            review = review_history_prune(connection, a, b)
        # The database digest binds the receipts. Also bind the two reviewed
        # dates, even on a day when no run crosses either boundary.
        material = f"prune-history:{a.isoformat()}:{b.isoformat()}:{review.token}"
        token = sha256(material.encode("ascii")).hexdigest()[:PRUNE_TOKEN_LENGTH]
        return PruneReview(
            review.stage_one, review.stage_two, token, review.reclaimable_bytes, a, b,
        ), review.token

    def _require_prunable_history(self) -> None:
        problem = self._history_recording_problem()
        if problem is not None:
            raise PruneRefused("history-unavailable", problem.text, problem.remedy)

    def review_prune(
        self, *, all_details_days: int | None = None, changes_days: int | None = None,
    ) -> PruneReview:
        cutoffs = self._prune_cutoffs(all_details_days, changes_days)
        self._require_prunable_history()
        review, _ = self._prune_review(*cutoffs)
        return review

    def commit_prune(
        self, token: str, *, all_details_days: int | None = None, changes_days: int | None = None,
        enable: tuple[int, int] | None = None,
    ) -> PruneResult:
        if enable is not None and (all_details_days is not None or changes_days is not None):
            raise ValueError("automatic pruning requires the saved periods")
        if not is_prune_token(token):
            raise ValueError("a prune token is 32 lowercase hex digits")
        if not self._maintenance_lock.acquire(blocking=False):
            raise PruneRefused("history-in-use", "Other maintenance is running. Try again later.")
        commit_began = False

        def committing() -> None:
            nonlocal commit_began
            commit_began = True

        try:
            a, b = self._prune_cutoffs(all_details_days, changes_days, confirmed=enable)
            self._require_prunable_history()
            try:
                claim = acquire_database_claim(self.history_path, exclusive=True)
            except DatabaseInUse:
                raise PruneRefused(
                    "history-in-use", "Other NamiSync work is using History. Let it finish first."
                ) from None
            with claim:
                review, digest = self._prune_review(a, b)
                if review.token != token:
                    raise PruneRefused("changed", "The dates or file details differ from this review.")
                if enable is not None and not (review.stage_one.runs or review.stage_two.runs):
                    # No removals to confirm. Free pages alone do not authorize compaction.
                    result = HistoryPruneResult(PruneCheck.PRUNED)
                else:
                    result = commit_history_prune(
                        self.history_path, database=self._database(history=True), claim=claim,
                        cutoff_a=a, cutoff_b=b, token=digest, committing=committing,
                    )
                if result.check is PruneCheck.CHANGED:
                    raise PruneRefused("changed", "History changed during the review.")
                enabled = settings_failed = False
                if enable is not None and result.check is PruneCheck.PRUNED:
                    try:
                        saved = self._settings_store.set_auto_prune(enable)
                    except Exception:
                        settings_failed = True
                    else:
                        enabled = saved.auto_prune and enable == (saved.all_details_days, saved.changes_days)
            one, two = result.stage_one, result.stage_two
            record = None
            if one.runs or two.runs:
                try:
                    record = self._record_prune(review, result)
                except KeyboardInterrupt:
                    message = "History recording was interrupted. The prune run could not be confirmed."
                    if result.error:
                        message = f"{result.error} {message}"
                    return PruneResult(PruneCheck.INTERRUPTED, one, two, result.compacted, message)
            return PruneResult(result.check, one, two, result.compacted, result.error, record, enabled, settings_failed)
        except (Exception, KeyboardInterrupt) as error:
            if commit_began or isinstance(error, PruneRefused):
                raise
            raise PruneRefused("preparation", str(error)) from error
        finally:
            self._maintenance_lock.release()

    def _record_prune(self, review: PruneReview, result: HistoryPruneResult) -> MaintenanceRecord:
        one, two = result.stage_one, result.stage_two
        failed = result.check in (PruneCheck.FAILED, PruneCheck.INTERRUPTED)
        counts = prune_removals(result)
        if result.check is PruneCheck.INTERRUPTED:
            counts += f" {result.error}"
        elif failed:
            counts += " Pruning stopped before it finished."
        elif not result.compacted:
            counts += " Compaction failed."
        recording = _MaintenanceRecording(
            self, PRUNE_KIND, "database", "history", counts, ledger_instance=lambda: None,
        )
        return self._finish_recording(recording, OperationResult(
            SessionState.FAILED if failed else SessionState.COMPLETED,
            phases=tuple(
                PhaseResult(
                    name, PhaseStatus.COMPLETED if done == planned else PhaseStatus.INCOMPLETE,
                    done.items, planned.items, 0, 0,
                )
                for name, done, planned in (
                    ("stage-one", one, review.stage_one), ("stage-two", two, review.stage_two),
                )
            ),
        ))

    def review_purge(self, location_id: int) -> PurgeReviewView | None:
        """What purging a location's acknowledged-missing rows removes, with its token.

        None if the ledger lacks the location. Reads the ledger in one
        snapshot and writes nothing: the token digests every row it would
        delete (``db.purge``). Says, as forget's review does, whether History
        can record a purge now, and when some of the rows are still a pair's
        source side, what losing those pairs may do to a later sync.
        """

        with self._ledger_read() as repository:
            review = repository.review_location_purge(location_id)
        if review is None:
            return None
        location = review.location
        return PurgeReviewView(
            location.location_id,
            location.volume_id,
            location.volume_relative_path,
            location.mount_hint,
            _forget_location_text(location),
            review.rows,
            review.correspondence_pairs,
            review.source_paired_rows,
            _purge_paired_warning(review.source_paired_rows),
            review.token,
            self._history_problem_note(),
        )

    def ledger_references(
        self,
        location: tuple[int, VolumeId, str] | None,
        sessions: Iterable[SessionRecord] = (),
    ) -> LedgerReferences:
        """What this runtime retains or is planning bound to a location, or to any.

        ``location`` is the id, volume and path key a forget or purge names;
        None is the whole ledger, which a restore replaces: then every plan,
        every other session not yet terminal, and every view or result naming
        a location counts.

        ``sessions`` are the caller's dispatcher records, listed before this
        call: a plan session not yet terminal counts when its request's
        reviewed binding names the location's id or volume and path key, or
        when it has no binding (its roots are not resolved until it runs, so
        it may be this location). A retained plan, read afterwards under the
        runtime lock, counts when its source or target resolves to the
        location's volume and path key (the location its execution would
        record), or its request names the location; so a plan that saves
        between the two reads is still seen. A retained Inventory view or
        integrity result counts when it names the id.
        """

        in_flight = []
        others = []
        for record in sessions:
            request = record.checkpoint
            if is_terminal(record.state):
                continue
            if record.kind != PLAN_KIND:
                if location is None:
                    others.append((str(record.session_id), record.kind))
                continue
            if type(request) is PlanRequest and (
                location is None or _request_binds_location(request, *location) is not False
            ):
                in_flight.append(request.request_id)

        def names(location_id: int | None) -> bool:
            return location_id is not None if location is None else location_id == location[0]

        with self._lock:
            plans = tuple(in_flight) + tuple(
                request_id for request_id, artifact in self._plans.items()
                if request_id not in in_flight
                and (location is None or _plan_uses_location(artifact, *location))
            )
            inventories = tuple(
                request_id for request_id, details in self._inventory_details.items()
                if names(details.location_id)
            )
            integrity = tuple(
                (task_id, retained.mode)
                for task_id, retained in self._retained_inventory_integrity.items()
                if names(retained.location_id)
            )
        return LedgerReferences(plans, inventories, integrity, tuple(others))

    def commit_forget(
        self,
        location_id: int,
        token: str,
        *,
        task_references: Callable[
            [int, VolumeId, str], tuple[ForgetTaskReference, ...]
        ] | None = None,
    ) -> ForgetResultView:
        """Forget one location if its population still matches ``token``, recording it in History.

        Holds the ledger's claim exclusively without waiting, so it refuses
        while any session or recorder in any process holds the ledger
        (``LEDGER_IN_USE``). Under it, ``task_references`` (the desktop's
        in-process check) may name tasks bound to the location, which
        refuses (``TASKS``). History is advisory: a ``forget`` run is opened
        under History's own shared claim and its start made durable before
        the ledger transaction; if History cannot record, the forget still
        proceeds, and a History failure after the delete never undoes it.
        The one ledger transaction recomputes the digest and refuses a
        mismatch (``CHANGED``) or a missing location (``UNKNOWN_LOCATION``)
        with nothing deleted.
        """

        def commit(claim: DatabaseClaim, committing: Callable[[], None]):
            result = commit_location_forget(
                self.ledger_path,
                database=self._database(),
                claim=claim,
                location_id=location_id,
                token=token,
                committing=committing,
            )
            if result.check is ForgetCheck.FORGOTTEN:
                return None, result.review, result.review.inventory_rows
            if result.check is ForgetCheck.UNKNOWN_LOCATION:
                return ForgetRefusal.UNKNOWN_LOCATION, None, 0
            return ForgetRefusal.CHANGED, None, 0

        forgotten, text, recording = self._commit_location_maintenance(
            FORGET_KIND, ForgetRefused, location_id, token, task_references, commit,
            changed=f"Location {location_id} is not as this token's review found "
            "it: its rows, sync pairings or runs changed since, the ledger was "
            "restored or replaced, or the token is from another location's review "
            "or a purge review.",
        )
        return ForgetResultView(
            location_id,
            text,
            forgotten.inventory_rows,
            forgotten.mappings,
            forgotten.removed_mappings,
            forgotten.correspondence_pairs,
            forgotten.run_rows,
            recording.result(),
        )

    def commit_purge(
        self,
        location_id: int,
        token: str,
        *,
        task_references: Callable[
            [int, VolumeId, str], tuple[ForgetTaskReference, ...]
        ] | None = None,
    ) -> PurgeResultView:
        """Purge a location's acknowledged-missing rows if they still match ``token``.

        Forget's path exactly (``commit_forget``): the ledger's claim held
        exclusively without waiting (``LEDGER_IN_USE``), the desktop's
        ``task_references`` (``TASKS``), an advisory History run of kind
        ``purge``, and one ledger transaction that recomputes the digest and
        refuses a mismatch (``CHANGED``) or a missing location
        (``UNKNOWN_LOCATION``) with nothing deleted. Raises ``PurgeRefused``.
        """

        def commit(claim: DatabaseClaim, committing: Callable[[], None]):
            result = commit_location_purge(
                self.ledger_path,
                database=self._database(),
                claim=claim,
                location_id=location_id,
                token=token,
                committing=committing,
            )
            if result.check is PurgeCheck.PURGED:
                return None, result.review, result.review.rows
            if result.check is PurgeCheck.UNKNOWN_LOCATION:
                return ForgetRefusal.UNKNOWN_LOCATION, None, 0
            return ForgetRefusal.CHANGED, None, 0

        purged, text, recording = self._commit_location_maintenance(
            PURGE_KIND, PurgeRefused, location_id, token, task_references, commit,
            changed=f"Location {location_id}'s acknowledged-missing rows are not as "
            "this token's review found them: a row was acknowledged, shown again or "
            "found again, or its missing time or correspondence changed since, the "
            "ledger was restored or replaced, or the token is from another "
            "location's review or a forget review.",
        )
        return PurgeResultView(
            location_id,
            text,
            purged.rows,
            purged.correspondence_pairs,
            recording.result(),
        )

    def _commit_location_maintenance(
        self,
        kind: str,
        refused: type[ForgetRefused] | type[PurgeRefused],
        location_id: int,
        token: str,
        task_references: Callable[
            [int, VolumeId, str], tuple[ForgetTaskReference, ...]
        ] | None,
        commit: Callable[
            [DatabaseClaim, Callable[[], None]], tuple[ForgetRefusal | None, object, int]
        ],
        *,
        changed: str,
    ) -> tuple[object, str, _MaintenanceRecording]:
        """Forget's and purge's shared path around their one ledger transaction.

        Takes the ledger's claim exclusively without waiting, reads the
        location's identity, asks ``task_references``, opens the advisory
        History run of ``kind``, then runs ``commit`` (the transaction, which
        returns a refusal or the deleted population and its row count) and
        ends the run. Raises ``refused`` with ``changed`` for a digest
        mismatch. Returns the population, the location's text and the record.

        An error before the ledger's commit began ends the run as failed,
        which says nothing was deleted. One after it may follow a delete that
        committed, so it leaves the run without an end.
        """

        require_safe_int(location_id, "location id")
        if not is_forget_token(token):
            raise ValueError(f"a {kind} token is 32 lowercase hex digits")
        try:
            claim = acquire_database_claim(self.ledger_path, exclusive=True)
        except DatabaseInUse:
            raise refused(
                ForgetRefusal.LEDGER_IN_USE,
                location_id,
                "Other NamiSync work is using the ledger, in this or another window "
                "or command: a sync, inventory or integrity check that is queued, "
                "running or paused, or a purge, forget, check, backup or restore. "
                f"Let it finish, or cancel it, then {kind} again.",
            ) from None
        try:
            with self._ledger_read() as repository:
                subject = repository.read_forget_subject(location_id)
            if subject is None:
                raise refused(
                    ForgetRefusal.UNKNOWN_LOCATION, location_id,
                    f"The ledger holds no location {location_id}.",
                )
            location = subject.location
            if task_references is not None:
                tasks = task_references(
                    location_id, location.volume_id, subject.volume_relative_path_key,
                )
                if tasks:
                    raise refused(
                        ForgetRefusal.TASKS, location_id,
                        _forget_tasks_text(tasks, location_id, kind), tasks,
                    )
            try:
                blocked = saved_work_blocks(
                    self.ledger_path, claim,
                    location=(location.volume_id, subject.volume_relative_path_key),
                )
            except OSError as error:
                raise refused(ForgetRefusal.LEDGER_IN_USE, location_id, str(error)) from error
            if blocked:
                raise refused(
                    ForgetRefusal.LEDGER_IN_USE, location_id,
                    f"Saved work uses location {location_id}. Close that task in the desktop app first.",
                )
            text = _forget_location_text(location)
            recording = _MaintenanceRecording(
                self, kind, "location", str(location_id), text,
                ledger_instance=self._ledger_instance_id,
            )
            commit_began = False

            def committing() -> None:
                nonlocal commit_began
                commit_began = True

            try:
                try:
                    refusal, population, rows = commit(claim, committing)
                except BaseException as error:
                    if not commit_began:
                        recording.end(OperationResult(
                            SessionState.FAILED,
                            disposition=Disposition.UNRUN,
                            phases=(PhaseResult(kind, PhaseStatus.FAILED, 0, None, 0, None),),
                            # Re-raised below, so its graph is left to the caller's handler.
                            error=FailureDetail(type(error).__name__, logical_error_text(error)),
                        ))
                    raise
                if refusal is not None:
                    message = (
                        f"The ledger holds no location {location_id}."
                        if refusal is ForgetRefusal.UNKNOWN_LOCATION
                        else changed
                    )
                    recording.end(OperationResult(
                        SessionState.REFUSED,
                        disposition=Disposition.UNRUN,
                        phases=(PhaseResult(kind, PhaseStatus.FAILED, 0, None, 0, None),),
                        error=FailureDetail(refused.__name__, message),
                    ))
                    raise refused(refusal, location_id, message)
                recording.end(OperationResult(
                    SessionState.COMPLETED,
                    phases=(PhaseResult(kind, PhaseStatus.COMPLETED, rows, rows, 0, 0),),
                ))
                return population, text, recording
            finally:
                # Whatever ended it, History's claim goes; nothing to do after ``end``.
                recording.close()
        finally:
            claim.release()

    def _history_problem_note(self) -> str | None:
        problem = self._history_recording_problem()
        return None if problem is None else problem.text

    def _history_recording_problem(self) -> _HistoryProblem | None:
        """Why History cannot record maintenance now, or None; writes and creates nothing.

        Sees a missing, unusable, held or unwritable History (its claim, files
        and folder), and a SQLite lock of another program that keeps it from
        being read. A disk with no room, and a write lock that leaves History
        readable, are found only by recording.
        """

        history = self.history_path
        try:
            claim = acquire_existing_shared_claim(history)
        except DatabaseMaintenanceActive:
            return _HISTORY_MAINTAINED
        except OSError as error:
            return _history_file_problem(error, claim_path(history))
        try:
            try:
                mode = os.lstat(to_extended_length_path(str(history))).st_mode
            except FileNotFoundError:
                try:
                    database_exists(history, history=True, other=self.ledger_path)
                except DatabaseMissingError:
                    return _HistoryProblem(
                        "History is missing, but files beside it may hold its records",
                        _HISTORY_CHECK,
                    )
                return _HistoryProblem(
                    "History does not exist", HistoryRemedy(HistoryRemedyKind.CREATE),
                )
            if not stat.S_ISREG(mode):
                return _HistoryProblem("what is at History's path is not a file", _HISTORY_CHECK)
            require_database_writable(history)
            self._database(history=True).validate()
        except DatabaseMigrationRequired:
            return _HistoryProblem(
                "History was written by an earlier version of NamiSync",
                HistoryRemedy(HistoryRemedyKind.UPDATE),
            )
        except DatabaseNewerVersion:
            return _HistoryProblem(
                "History was written by a newer version of NamiSync", _HISTORY_CHECK,
            )
        except DatabaseRoleMismatch:
            return _HistoryProblem("History's path holds a ledger database", _HISTORY_CHECK)
        except DatabaseDamagedError:
            return _HistoryProblem(
                "History is damaged or is not a database", _HISTORY_CHECK,
            )
        except SchemaResetRequired:
            return _HistoryProblem(
                "History's file is not a History database this NamiSync can use",
                _HISTORY_CHECK,
            )
        except DatabaseBusyError:
            return _HISTORY_BUSY
        except DatabaseJournalError:
            return _HistoryProblem("History has a rollback journal beside it", _HISTORY_CHECK)
        except OSError as error:
            return _history_access_problem(error, history)
        except Exception as error:
            if _holds_sqlite_lock(error):
                return _HISTORY_BUSY
            return _HistoryProblem(
                f"History cannot be opened ({type(error).__name__})", _HISTORY_CHECK,
            )
        finally:
            if claim is not None:
                claim.release()
        return None

    def resolve_reviewed_location(
        self,
        binding: LocationBinding,
        *,
        selected_mount: str | None = None,
    ):
        self._require_open()
        return resolve_reviewed_binding(
            binding,
            self._mounted_volume_resolver,
            selected_mount=selected_mount,
        )

    def create_plan_request(
        self,
        request_id: str,
        source_path: str,
        target_path: str,
        *,
        deletion_policy: str | None = None,
        options: SyncOptions | None = None,
        source_binding: LocationBinding | None = None,
        target_binding: LocationBinding | None = None,
        verify_after_execute: bool = False,
        overrides: PlanOptionOverrides | None = None,
    ) -> PlanRequest:
        """Capture one immutable semantic-settings snapshot for planning.

        Without complete ``options``, the saved settings are read and
        ``deletion_policy`` and ``overrides`` replace them for this plan
        only; nothing is saved.
        """

        self._require_open()
        if type(verify_after_execute) is not bool:
            raise TypeError("verify_after_execute must be a bool")
        if overrides is not None and type(overrides) is not PlanOptionOverrides:
            raise TypeError("plan option overrides must be exact PlanOptionOverrides")
        if options is None:
            try:
                settings = self._settings_store.read()
            except OSError as error:
                raise PlanSettingsReadError(str(error)) from error
            if deletion_policy is not None:
                settings = replace(
                    settings,
                    deletion_policy=DeletionPolicy(deletion_policy),
                )
            options = settings.to_sync_options()
            if overrides is not None:
                options = _override_plan_options(options, overrides)
        elif deletion_policy is not None:
            raise ValueError("complete options cannot override deletion policy")
        elif overrides is not None:
            raise ValueError("complete options cannot take plan option overrides")
        if type(options) is not SyncOptions:
            raise TypeError("plan options must be exact SyncOptions")
        return PlanRequest(
            request_id=request_id,
            source_path=source_path,
            target_path=target_path,
            options=options,
            source_binding=source_binding,
            target_binding=target_binding,
            verify_after_execute=verify_after_execute,
        )

    def read_semantic_settings(self) -> SemanticSettingsView:
        self._require_open()
        return _semantic_settings_view(self._settings_store.read())

    def read_setup_options(self) -> SetupOptionsView:
        """Project task-local desktop defaults without mutating settings."""

        self._require_open()
        settings = self._settings_store.read()
        return setup_defaults_view(settings)

    def commit_setup_defaults(
        self, patch: SemanticSettingsPatchView,
    ) -> SetupOptionsView:
        """Commit dirty desktop defaults while preserving unavailable ADS state."""
        self._require_open()
        if type(patch) is not SemanticSettingsPatchView:
            raise TypeError("Setup defaults require exact SemanticSettingsPatchView")
        patch.__post_init__()
        if patch.preservation is not None:
            raise ValueError("Setup defaults require individual preservation switches")
        return setup_defaults_view(
            self._settings_store.commit(_semantic_settings_patch(patch))
        )

    def read_settings(self) -> SavedSettingsView:
        self._require_open()
        return _saved_settings(self._settings_store.read())

    def save_changed_settings(
        self, patch: SemanticSettingsPatchView, *,
        all_details_days: int | None = None, changes_days: int | None = None,
    ) -> SettingsSaveView:
        """Save settings only when they differ from the effective ones.

        ``commit_setup_defaults``, which desktop Setup uses, writes
        settings.json when it does not exist yet even if nothing differs.
        Here values equal to the ones read leave settings.json as it is,
        absent or byte-identical; the owner's commit decides again under its
        lock when they differ.
        """

        self._require_open()
        if type(patch) is not SemanticSettingsPatchView:
            raise TypeError("Setup defaults require exact SemanticSettingsPatchView")
        patch.__post_init__()
        if patch.preservation is not None:
            raise ValueError("Setup defaults require individual preservation switches")
        semantic = replace(
            _semantic_settings_patch(patch), all_details_days=all_details_days, changes_days=changes_days,
        )
        current = self._settings_store.read()
        before = _saved_settings(current)
        if _settings_patch_keeps(current, semantic):
            return SettingsSaveView(before, before, False)
        after = _saved_settings(self._settings_store.commit(semantic))
        return SettingsSaveView(before, after, True)

    def prepare_recovery(
        self, path: Path, confirm: Callable[[], bool],
    ) -> RecoveryStore:
        self._require_open()
        if self._recovery is not None or any(
            candidate is None or not same_place(path, candidate)
            for candidate in (recovery_path(self.ledger_path), recovery_path(self.history_path))
        ):
            raise ValueError("Recovery requires the desktop database pair.")
        self._recovery = DesktopRecovery(path)
        self._recovery.prepare(self.recovered_options, confirm)
        return self._recovery

    def publish_recovery(self) -> None:
        assert self._recovery is not None
        self._recovery.publish()

    def discard_repair_blockers(self, confirm: Callable[[], bool]) -> None:
        assert self._recovery is not None
        self._recovery.discard_blockers(confirm)

    def recovered_options(self, task: RecoveryTask) -> SetupOptionsView | None:
        try:
            if task.browse is not None:
                if not all(Path(path).is_absolute() for path in task.browse.paths):
                    raise ValueError("relative Browse path")
                count = len(task.browse.paths)
                if task.kind == STORAGE_KIND and count == 1 and not task.browse.record:
                    return None
                if task.kind == COMPARISON_KIND and count == 2:
                    return None
                raise ValueError("invalid Browse Setup")
            if task.kind not in (PLAN_KIND, EXECUTION_KIND, INVENTORY_KIND, *_INTEGRITY_KINDS):
                raise ValueError("unknown workflow")
            if task.queue is not None and (
                task.kind not in (EXECUTION_KIND, *_INTEGRITY_KINDS)
                or (task.kind == EXECUTION_KIND) != (task.execution is not None)
            ):
                raise ValueError("invalid queued workflow")
            if task.options is None:
                if task.kind in (PLAN_KIND, EXECUTION_KIND) or task.execution is not None:
                    raise ValueError("Sync requires Setup options")
                return None
            data = json.loads(task.options)
            data["filters"] = tuple(data["filters"])
            data["preservation"] = PreservationSettingsView(**data["preservation"])
            value = self.prepare_setup_options(SetupOptionsView(**data))
            if self.recovery_options(value) != task.options:
                raise ValueError("Setup changed")
            if task.execution is not None and (
                task.kind != EXECUTION_KIND or task.execution.verify_after_execute != value.verify_after_execute
            ):
                raise ValueError("execution does not match Setup")
            return value
        except (ValueError, KeyError, TypeError, RecursionError) as error:
            raise RecoveryRejected("Invalid saved task Setup.") from error

    @staticmethod
    def recovery_options(options: SetupOptionsView | None) -> str | None:
        return None if options is None else json.dumps(asdict(options), separators=(",", ":"))

    @staticmethod
    def recovery_execution(
        request: ExecutionRequest, plan_request_id: str, revision: int, options: SetupOptionsView,
    ) -> RecoveryExecution:
        continuation = request.continuation
        commitment = request.execution_set.commitment
        if (not isinstance(continuation, ExecuteContinuation) or commitment is None
                or continuation.verify_after_execute != options.verify_after_execute):
            raise ValueError("expected a reviewed execution")
        return RecoveryExecution(plan_request_id, revision, commitment, continuation.verify_after_execute)

    @contextmanager
    def desktop_submission(self, family_id: str) -> Iterator[None]:
        """The dispatcher calls the audit factory synchronously during submission."""
        token = self._desktop_family.set(family_id)
        try:
            yield
        finally:
            self._desktop_family.reset(token)

    @contextmanager
    def recovery_admission(self, kind: str, request: object) -> Iterator[str | None]:
        """Also covers plans, which have no audit observer."""
        try:
            with (
                acquire_database_claim(self.ledger_path, exclusive=False),
                acquire_database_claim(self.history_path, exclusive=False),
            ):
                subject = request.ledger_instance if isinstance(request, (InventoryRequest, IntegrityRequest)) else None
                yield None if kind == PLAN_KIND else self._audit_stamp(subject)
                return
        except DatabaseMaintenanceActive as error:
            message = str(error)
        raise SessionAdmissionRefused(message)

    def reconcile_attempts(
        self, tasks: tuple[RecoveryTask, ...],
    ) -> dict[str, tuple[HistoryAttempt | None, str | None]]:
        """Absence is a checked missing run. Omit identities we cannot establish."""
        pending = [task for task in tasks if task.unresolved and not task.close_only]
        if not pending:
            return {}
        identities = tuple((task.request_id, task.session_id) for task in pending)
        # Older Sync records kept the link without saying whether it was
        # an execution (which takes precedence over later checks) or a scan.
        legacy = {task.task_id: task.last_run for task in pending if task.options is not None
                  and task.ledger_instance_id is None and task.last_run is not None}
        try:
            with acquire_database_claim(self.history_path, exclusive=False), self._history_read() as history:
                if history is None:
                    return {}
                attempts = history.read_attempts(identities, tuple(legacy.values()))
        except (HistoryIntegrityError, OSError, sqlite3.Error, ValueError):
            return {}
        matched = {}
        activities = {run.run_token: run.activity_kind for run in attempts}
        for task in pending:
            if task.kind == PLAN_KIND or any(
                saved is not task and (saved.request_id == task.request_id or saved.session_id == task.session_id)
                for saved in tasks
            ):
                continue
            candidates = [
                run for run in attempts
                if run.run_token == task.request_id or run.session_id == task.session_id
            ]
            if not candidates:
                matched[task.task_id] = None, None
                continue
            run = candidates[0]
            if (len(candidates) == 1 and run.run_token == task.request_id
                    and run.session_id == task.session_id
                    and run.activity_kind == ("sync" if task.kind == EXECUTION_KIND else task.kind)
                    and run.ledger_instance_id is not None
                    and task.ledger_instance_id in (None, run.ledger_instance_id)):
                keep_prior = task.execution_ran or (
                    task.task_id in legacy and activities.get(task.last_run, "sync") == "sync"
                )
                matched[task.task_id] = run, task.last_run if keep_prior else None
        return matched

    def pause_input(self, record, task, items):
        if task.execution is None:
            if record.checkpoint.ledger_instance_id != task.ledger_instance_id:
                raise RecoveryRefused("The check has no matching ledger.")
            queue, body = self.queue_input(record, None, items)
            paused = replace(task, queue=queue)
            attempt = self.reconcile_attempts((paused,)).get(task.task_id)
            if attempt is None or self.held_record(paused, attempt[0]) is None:
                raise RecoveryRefused("No matching unfinished check was recorded.")
            return queue, body
        bound = self._execution_binding(task.request_id) or task.execution.commitment.ledger_instance_id
        if bound != task.ledger_instance_id:
            raise RecoveryRefused("The run has no matching ledger.")
        with self._ledger_read() as ledger:
            run = ledger.read_run_record(task.request_id)
            stamp = ledger.ledger_instance_id()
            if stamp != bound or run is None or run.finished:
                raise RecoveryRefused("No unfinished run was recorded.")
        return self.queue_input(record, task.execution, items)

    def queue_input(self, record: SessionRecord, execution: RecoveryExecution | None, items=()):
        if record.kind not in (EXECUTION_KIND, *_INTEGRITY_KINDS):
            return None, None
        checkpoint = record.checkpoint
        if execution is None:
            if not isinstance(checkpoint, IntegrityWorkflowRequest) or not checkpoint.binding.location_id:
                raise ValueError("missing bound integrity scope")
            request = source = target = None
            location = checkpoint.binding.location_id
        else:
            request = self.get_plan(execution.plan_request_id).request
            source, target = checkpoint.plan.source_root.path, checkpoint.plan.target_root.path
            location = None
        queue = RecoveryQueue(record.admission_order, record.created_at, self.host_key,
                              source, target, location, started_at=record.started_at)
        return queue, encode_input(checkpoint, request, items, plans=self._packed_plans)

    @staticmethod
    def _held_context(task: RecoveryTask) -> HistoryContext:
        queue = task.queue
        return HistoryContext(
            run_token=task.request_id, host_key=queue.host_key,
            activity_kind="sync" if task.execution else task.kind,
            source_context=queue.source, target_context=queue.target,
            subject_kind=None if task.execution else "location",
            subject_id=None if task.execution else str(queue.location_id),
            ledger_instance_id=task.ledger_instance_id,
            family_id=task.history_family,
        )

    def held_record(self, task: RecoveryTask, run: HistoryAttempt | None) -> SessionRecord | None:
        """Reconcile an unused admission or an explicitly saved, unfinished run."""
        queue = task.queue
        if queue.resuming:
            return None
        started = queue.started_at is not None
        if started and task.execution is None and (run is None or run.started_at is None):
            return None
        folders = task.folders if task.execution else task.folders[-1:]
        resources = {ResourceId("volume", _volume_resource_key(folder.volume_id)) for folder in folders}
        record = SessionRecord(SessionId(task.session_id), task.kind, SessionState.PAUSED,
                               tuple(sorted(resources)), task, True, queue.order, queue.created_at, queue.started_at)
        if run is not None and (
            run.terminal is not None or run.current_state is SessionState.CANCELING
            or not started and (run.started_at is not None or run.current_state not in (
                SessionState.PENDING, SessionState.PAUSED))
            or not run.matches(record, self._held_context(task))
        ):
            return None
        try:
            with self._ledger_read() as ledger:
                stamp = ledger.ledger_instance_id()
                if task.ledger_instance_id != stamp:
                    return None
                if task.execution:
                    recorded = ledger.read_run_record(task.request_id)
                    if (task.execution.commitment.ledger_instance_id not in (None, stamp)
                            or started != (recorded is not None) or recorded is not None and recorded.finished):
                        return None
        except (OSError, sqlite3.Error, ValueError) as error:
            raise RecoveryRefused("Could not check saved work.") from error
        return record

    def load_input(self, task: RecoveryTask, check):
        prefix = PlanPrefix()
        frames = self._recovery.load(task)
        try:
            decoded, artifact, items = decode_input(
                frames, task, self.recovered_options(task), prefix=prefix, checkpoint=check,
            )
        finally:
            frames.close()
        check()
        progress = None
        if artifact is not None:
            checkpoint = ExecutionCheckpoint(decoded)
            try:
                self._validate_database_locations(artifact.plan)
            except (ValueError, OSError) as error:
                raise RecoveryRefused("Check access to both folders and the databases, then try again.") from error
            if task.queue.started_at is not None:
                started_at = decoded.started_at
                continuation = decoded.continuation
                progress = phase_result_view(
                    _execute_continuation_phase(decoded.execution_set, PhaseStatus.INCOMPLETE, None)
                    if isinstance(continuation, ExecuteContinuation)
                    else _verify_phase(continuation, incomplete=True)
                )
        else:
            checkpoint = decoded
            try:
                self._validate_prepared_location(checkpoint.binding)
            except (ValueError, OSError) as error:
                raise RecoveryRefused("Check access to the folder and the databases, then try again.") from error
            if checkpoint.selection_paths is not None:
                progress = phase_result_view(PhaseResult(
                    checkpoint.mode.value, PhaseStatus.INCOMPLETE,
                    len(checkpoint.completed_bytes), len(checkpoint.selection_item_ids),
                    checkpoint.processed_bytes, checkpoint.bytes_total_high_water,
                ))

        def publish():
            if artifact is None:
                return
            with self._lock:
                self._plans[artifact.request.request_id] = artifact
                if task.queue.started_at is not None:
                    self._live_executions[task.request_id] = _LiveExecution(
                        started_at, task.ledger_instance_id,
                    )
            if prefix.blocks:
                self._packed_plans.remember(
                    task.request_id, artifact.request, artifact.plan, artifact.user_deselected, prefix,
                )

        return checkpoint, artifact, items, progress, publish

    def prepare_setup_options(self, value: SetupOptionsView) -> SetupOptionsView:
        """Canonicalize a complete task-local Setup snapshot."""

        self._require_open()
        if type(value) is not SetupOptionsView:
            raise TypeError("Setup options must be exact SetupOptionsView")
        value.__post_init__()
        options = SyncOptions(
            deletion_policy=DeletionPolicy(value.deletion_policy),
            preservation=PreservationPolicy(
                preserve_ads=False,
                preserve_created=value.preservation.preserve_created,
                preserve_acl=value.preservation.preserve_acl,
            ),
            filters=FilterSet(value.filters),
            trash_on_update=value.trash_on_update,
            propagate_source_casing=value.propagate_source_casing,
        )
        return setup_options_view(
            options,
            verify_after_execute=value.verify_after_execute,
        )

    def commit_semantic_settings(
        self,
        patch: SemanticSettingsPatchView,
    ) -> SemanticSettingsView:
        self._require_open()
        if not isinstance(patch, SemanticSettingsPatchView):
            raise TypeError(
                "semantic settings commit requires SemanticSettingsPatchView"
            )
        updated = self._settings_store.commit(_semantic_settings_patch(patch))
        return _semantic_settings_view(updated)

    # Presets (M2-B13a) confer no admission authority: a save admits the
    # chosen locations afresh and keeps only each one's volume identity and
    # relative path, and applying a preset finds and admits them afresh again.
    # presets.json beside settings.json must be neither settings nor a file of
    # either database, decided by place identity at each use; presets alone
    # are refused when it is.

    def read_presets(self) -> PresetsView:
        """Read the presets file; a damaged or newer one lists no presets."""

        self._require_open()
        self._require_presets_placement()
        snapshot = self._preset_store.read()
        return PresetsView(
            snapshot.state.value,
            tuple(preset_view(preset) for preset in snapshot.presets),
        )

    def probe_presets(self) -> PresetProbeView:
        """Each preset location's state now, by volume identity; nothing is admitted."""

        self._require_open()
        self._require_presets_placement()
        snapshot = self._preset_store.read()
        states: dict[PresetLocation, tuple[str, str | None]] = {}

        def probe(location: PresetLocation) -> tuple[str, str | None]:
            if location not in states:
                result = self._admit_preset_location(location, admit=False)
                states[location] = result.state.value, result.volume_label
            return states[location]

        rows = []
        for preset in snapshot.presets:
            key = preset_folders_key(preset)
            if type(preset) is InventoryPreset:
                root, label = probe(preset.root)
                rows.append(PresetAvailabilityView(
                    preset.name, key, root=root, root_label=label,
                ))
            else:
                source, source_label = probe(preset.source)
                target, target_label = probe(preset.target)
                rows.append(PresetAvailabilityView(
                    preset.name, key, source=source, target=target,
                    source_label=source_label, target_label=target_label,
                ))
        return PresetProbeView(snapshot.state.value, tuple(rows))

    def save_sync_preset(
        self,
        name: str,
        source: LocationCandidate,
        target: LocationCandidate,
        options: SetupOptionsView,
    ) -> PresetChangeView:
        """Admit both folders afresh and save them with complete Setup options."""

        self._require_open()
        if self._presets_misplaced():
            return PresetChangeView("refused", "placement")
        try:
            require_preset_name(name)
            try:
                settings = self._preset_options(options)
            except (TypeError, ValueError):
                return PresetChangeView("refused", "options-invalid")
            admitted = (
                self.admit_location_candidate(source),
                self.admit_location_candidate(target),
            )
            if any(
                result.state is not LocationCandidateState.RESOLVED
                for result in admitted
            ):
                return PresetChangeView("refused", "location-unavailable")
            try:
                validate_location_candidate_pair(*admitted)
            except ValueError:
                return PresetChangeView("refused", "locations-overlap")
            preset = self._preset_store.add(
                SyncPreset(
                    name,
                    _preset_location(admitted[0]),
                    _preset_location(admitted[1]),
                    settings,
                )
            )
        except PresetsRefused as error:
            return PresetChangeView("refused", error.reason)
        return PresetChangeView("saved", preset=preset_view(preset))

    def save_inventory_preset(
        self, name: str, root: LocationCandidate,
    ) -> PresetChangeView:
        """Admit the root afresh and save it as an inventory preset."""

        self._require_open()
        if self._presets_misplaced():
            return PresetChangeView("refused", "placement")
        try:
            require_preset_name(name)
            admitted = self.admit_location_candidate(root)
            if admitted.state is not LocationCandidateState.RESOLVED:
                return PresetChangeView("refused", "location-unavailable")
            preset = self._preset_store.add(
                InventoryPreset(name, _preset_location(admitted))
            )
        except PresetsRefused as error:
            return PresetChangeView("refused", error.reason)
        return PresetChangeView("saved", preset=preset_view(preset))

    def rename_preset(self, name: str, new_name: str) -> PresetChangeView:
        self._require_open()
        if self._presets_misplaced():
            return PresetChangeView("refused", "placement")
        try:
            preset = self._preset_store.rename(name, new_name)
        except PresetsRefused as error:
            return PresetChangeView("refused", error.reason)
        return PresetChangeView("renamed", preset=preset_view(preset))

    def delete_preset(self, name: str) -> PresetChangeView:
        self._require_open()
        if self._presets_misplaced():
            return PresetChangeView("refused", "placement")
        try:
            self._preset_store.delete(name)
        except PresetsRefused as error:
            return PresetChangeView("refused", error.reason)
        return PresetChangeView("deleted")

    def reorder_presets(
        self, kind: str, names: tuple[str, ...], from_index: int, to_index: int,
    ) -> PresetChangeView:
        self._require_open()
        if self._presets_misplaced():
            return PresetChangeView("refused", "placement")
        try:
            self._preset_store.reorder(kind, names, from_index, to_index)
        except PresetsRefused as error:
            return PresetChangeView("refused", error.reason)
        return PresetChangeView("reordered")

    def recover_presets(self) -> PresetChangeView:
        """Set a damaged presets file aside, the one explicit recovery."""

        self._require_open()
        if self._presets_misplaced():
            return PresetChangeView("refused", "placement")
        try:
            aside = self._preset_store.set_aside()
        except PresetsRefused as error:
            return PresetChangeView("refused", error.reason)
        return PresetChangeView("set-aside", set_aside=aside.name)

    def apply_preset(self, name: str) -> PresetApplicationView:
        """Find and admit a preset's locations afresh; its options as saved."""

        self._require_open()
        if self._presets_misplaced():
            return PresetApplicationView("refused", "placement")
        snapshot = self._preset_store.read()
        if snapshot.state is not PresetsState.READY:
            return PresetApplicationView("refused", snapshot.state.value)
        key = preset_name_key(name) if type(name) is str else None
        preset = next(
            (item for item in snapshot.presets if preset_name_key(item.name) == key),
            None,
        )
        if preset is None:
            return PresetApplicationView("refused", "not-found")
        if type(preset) is InventoryPreset:
            return PresetApplicationView(
                "applied",
                preset=preset_view(preset),
                root=self._admit_preset_location(preset.root),
            )
        return PresetApplicationView(
            "applied",
            preset=preset_view(preset),
            source=self._admit_preset_location(preset.source),
            target=self._admit_preset_location(preset.target),
            options=setup_defaults_view(preset.options),
        )

    def _admit_preset_location(
        self, location: PresetLocation, *, admit: bool = True,
    ) -> PresetLocationAdmission:
        return self.admit_saved_location(
            location.volume_id, location.relative_path, admit=admit,
        )

    def admit_saved_location(
        self, volume_id: VolumeId, relative_path: str, *, admit: bool = True,
    ) -> PresetLocationAdmission:
        """Find and admit afresh a folder kept only as its volume and path:
        a preset's, or a started task's."""

        self._require_open()
        return admit_preset_location(
            volume_id,
            relative_path,
            ledger_path=self.ledger_path,
            backend=self._scanner_backend,
            resolver=self._mounted_volume_resolver,
            database=self._database,
            admit=admit,
        )

    def _preset_options(self, value: SetupOptionsView) -> SemanticSettings:
        canonical = self.prepare_setup_options(value)
        return SemanticSettings(
            filters=FilterSet(canonical.filters),
            deletion_policy=DeletionPolicy(canonical.deletion_policy),
            trash_on_update=canonical.trash_on_update,
            preservation=PreservationPolicy(
                preserve_ads=False,
                preserve_created=canonical.preservation.preserve_created,
                preserve_acl=canonical.preservation.preserve_acl,
            ),
            propagate_source_casing=canonical.propagate_source_casing,
            verify_after_execute=canonical.verify_after_execute,
        )

    def _presets_misplaced(self) -> bool:
        """Whether presets.json is settings.json or any file of either database."""

        return same_place(self.presets_path, self.settings_path) or any(
            file_set_member(self.presets_path, main, ("", *DATABASE_FILE_SUFFIXES))
            is not None
            for main in (self.ledger_path, self.history_path, *self._recovery_paths)
        )

    def _require_presets_placement(self) -> None:
        if self._presets_misplaced():
            raise ValueError(
                "presets.json must be distinct from settings.json and both databases"
            )

    def prepare_plan(self, request: object) -> WorkflowPreparation:
        self._require_open()
        if type(request) is not PlanRequest:
            raise TypeError("sync planning requires PlanRequest")
        options = request.options
        if type(options) is not SyncOptions:
            raise TypeError("sync planning requires exact SyncOptions")
        policy = options.destination_policy
        if type(policy) is not IdentityDestinationPolicy:
            raise ValueError("sync planning supports only the identity policy")
        if policy.name != "identity" or policy.version != "1":
            raise ValueError("identity destination policy fields changed")
        require_utf8_text(
            request.request_id,
            "plan request id",
            minimum_bytes=1,
            maximum_bytes=MAX_REQUEST_ID_UTF8_BYTES,
        )
        require_utf16_path(request.source_path, "plan source path")
        require_utf16_path(request.target_path, "plan target path")
        if type(request.verify_after_execute) is not bool:
            raise TypeError("verify_after_execute must be a bool")
        if (request.source_binding is None) != (request.target_binding is None):
            raise ValueError("plan location bindings must be paired")
        for path, binding in (
            (request.source_path, request.source_binding),
            (request.target_path, request.target_binding),
        ):
            if binding is None:
                continue
            if type(binding) is not LocationBinding:
                raise TypeError("plan location binding must be exact")
            if os.path.normcase(_binding_root(binding)) != os.path.normcase(path):
                raise ValueError("plan location binding changed its root")
        _, retained_options = snapshot_plan_options(options)
        checkpoint = PlanRequest(
            request.request_id,
            request.source_path,
            request.target_path,
            retained_options,
            request.source_binding,
            request.target_binding,
            request.verify_after_execute,
        )
        self._validate_database_roots(
            (checkpoint.source_path, checkpoint.target_path)
        )
        contract = self.validate_database_contracts()
        if contract.reason == "database-in-use":
            # Another process holds the pair: contention to retry, as at execution.
            raise SessionAdmissionRefused(contract.guidance)
        if contract.state in (
            DatabasePairState.REFUSED, DatabasePairState.MIGRATION_REQUIRED,
            DatabasePairState.INCOMPLETE,
        ):
            # Planning reads the ledger; an older or incomplete pair is
            # migrated or completed before it.
            raise DatabasePairRefusedError(contract)
        # Captured before the plan reads the ledger, so a replacement while it
        # plans also refuses its execution. A fresh pair has nothing to read.
        checkpoint = replace(
            checkpoint,
            ledger_instance_id=(
                None if contract.state is DatabasePairState.FRESH
                else self._ledger_instance_id()
            ),
        )
        resources = self._resources_for_paths(
            checkpoint.source_path, checkpoint.target_path
        )
        return WorkflowPreparation(checkpoint, resources)

    def open_plan(self, checkpoint: object) -> _PlanInvocation:
        self._require_open()
        if type(checkpoint) is not PlanRequest:
            raise TypeError("sync planning requires a PlanRequest checkpoint")
        return _PlanInvocation(checkpoint, self._deps)

    def prepare_execution(self, request: object) -> WorkflowPreparation:
        self._require_open()
        if not isinstance(request, ExecutionRequest):
            raise TypeError("sync execution requires ExecutionRequest")
        plan_value = request.execution_set.plan
        self._validate_database_locations(plan_value)
        resources = tuple(
            sorted(
                ("volume", _volume_resource_key(volume))
                for volume in plan_value.required_volumes
            )
        )
        self._ensure_database_contracts()
        return WorkflowPreparation(ExecutionCheckpoint(request), resources)

    def open_execution(self, checkpoint: object) -> _ExecutionInvocation:
        self._require_open()
        if type(checkpoint) is not ExecutionCheckpoint:
            raise TypeError("sync execution requires an ExecutionCheckpoint")
        request = checkpoint.materialize()
        resumed = request.started_at is not None
        started_at = request.started_at or self.clock.now()
        _require_utc(started_at, "execution start")
        request = ExecutionRequest(request.continuation, started_at)
        if resumed:
            self._validate_execution_start(request)
            if self._recovery is not None:
                plan = request.execution_set.plan
                for role, root, expected in (("source", plan.source_root, plan.source_volume_id),
                                             ("target", plan.target_root, plan.target_volume_id)):
                    guidance = (
                        f"Restore access to the {role} folder at its original path. "
                        "Reconnect the original drive if needed or restore its drive letter, then select Resume."
                    )
                    try:
                        mounted_volume = self._resource_resolver(root.path)
                        if mounted_volume != expected:
                            raise ResumeBlocked(guidance)
                        self._mounted_volume_resolver.probe_root(root.path)
                    except OSError as error:
                        raise ResumeBlocked(guidance) from error
        return _ExecutionInvocation(
            request,
            self._deps,
            resumed=resumed,
            claim_start=self._claim_execution_start,
            release_start=self._release_execution_start,
        )

    def settle_canceled_execution(
        self,
        checkpoint: object,
        disposition: Disposition,
    ) -> OperationResult:
        """Settle a started execution cancellation from its exact continuation."""

        self._require_open()
        if type(checkpoint) is not ExecutionCheckpoint:
            raise TypeError("sync execution requires an ExecutionCheckpoint")
        request = checkpoint.materialize()
        if request.started_at is None:
            raise ValueError(
                "started execution cancellation lacks its original start time"
            )
        _require_utc(request.started_at, "execution start")
        self._validate_execution_start(
            request, mismatch="canceled execution does not match runtime custody",
        )
        try:
            return settle_canceled_sync_execution(
                request.continuation,
                disposition,
                self._deps,
            )
        finally:
            self._release_execution_start(request)

    def settle_failed_execution(
        self,
        checkpoint: object,
        disposition: Disposition,
        failure: FailureDetail | None,
    ) -> OperationResult:
        """Settle a started execution that failed before running again."""

        self._require_open()
        if type(checkpoint) is not ExecutionCheckpoint:
            raise TypeError("sync execution requires an ExecutionCheckpoint")
        request = checkpoint.materialize()
        if request.started_at is None:
            raise ValueError("started execution failure lacks its original start time")
        _require_utc(request.started_at, "execution start")
        self._validate_execution_start(
            request, mismatch="failed execution does not match runtime custody",
        )
        try:
            return settle_failed_sync_execution(
                request.continuation,
                disposition,
                failure,
                self._deps,
            )
        finally:
            self._release_execution_start(request)

    def settle_failed_integrity(
        self,
        checkpoint: object,
        disposition: Disposition,
        failure: FailureDetail | None,
    ) -> OperationResult:
        """Settle a started integrity session that failed before running again."""

        self._require_open()
        if type(checkpoint) is not IntegrityWorkflowRequest:
            raise TypeError("integrity requires an IntegrityWorkflowRequest checkpoint")
        return settle_failed_integrity(checkpoint, disposition, failure)

    def prepare_storage(self, request: object) -> WorkflowPreparation:
        self._require_open()
        if type(request) is not StorageRequest:
            raise TypeError("storage requires StorageRequest")
        try:
            root = storage_root(request.path)
        except (OSError, ValueError) as error:
            raise StorageLocationUnavailable(
                "Choose an available local folder or drive. Network locations aren’t supported."
            ) from error
        key = _volume_resource_key(root.authority.expected_volume_id)
        return WorkflowPreparation(StorageCheckpoint(request, root), (("volume", key),))

    def open_storage(self, checkpoint: object) -> StorageInvocation:
        self._require_open()
        if type(checkpoint) is not StorageCheckpoint:
            raise TypeError("storage requires StorageCheckpoint")
        return StorageInvocation(checkpoint, self._save_storage)

    def _save_storage(self, request_id: str, snapshot: StorageSnapshot) -> None:
        with self._lock:
            self._storage[request_id] = snapshot

    def get_storage(self, request_id: str) -> StorageSnapshot:
        with self._lock:
            return self._storage[request_id]

    def drop_storage(self, request_id: str) -> None:
        with self._lock:
            self._storage.pop(request_id, None)

    def prepare_comparison(self, request: object) -> WorkflowPreparation:
        self._require_open()
        if type(request) is not ComparisonRequest:
            raise TypeError("comparison requires ComparisonRequest")
        try:
            volumes = (self._resource_resolver(request.a), self._resource_resolver(request.b))
        except (OSError, PathValidationError) as error:
            raise ComparisonLocationUnavailable("Choose two available folders.") from error
        resources = tuple(sorted(("volume", _volume_resource_key(v)) for v in set(volumes)))
        checkpoint = ComparisonCheckpoint(request, volumes)
        if request.record:
            require_utf8_text(
                request.request_id, "request id", minimum_bytes=1, maximum_bytes=MAX_REQUEST_ID_UTF8_BYTES,
            )
            # Use Inventory's admission result before request binding turns a
            # refused literal path into an undifferentiated ValueError.
            bindings: list[LocationBinding] = []
            for path, volume in zip((request.a, request.b), volumes):
                result = self.admit_location_candidate(LocationCandidate.literal(path))
                if result.state is not LocationCandidateState.RESOLVED:
                    raise ComparisonLocationUnavailable("Choose two available folders.")
                assert result.binding is not None
                if result.binding.volume_id != volume:
                    raise ComparisonLocationUnavailable("A folder changed while starting the comparison.")
                bindings.append(result.binding)
            self._validate_database_roots((request.a, request.b))
            self._ensure_database_contracts()
            checkpoint = ComparisonCheckpoint(request, volumes, tuple(bindings), self._ledger_instance_id())
        return WorkflowPreparation(checkpoint, resources)

    def open_comparison(self, checkpoint: object) -> ComparisonInvocation:
        self._require_open()
        if type(checkpoint) is not ComparisonCheckpoint:
            raise TypeError("comparison requires ComparisonCheckpoint")
        return ComparisonInvocation(checkpoint, self._scanner, self._resource_resolver, self._save_comparison,
                                    self._inventory_deps)

    def _save_comparison(self, request_id: str, snapshot: ComparisonSnapshot) -> None:
        with self._lock:
            self._comparisons[request_id] = snapshot

    def get_comparison(self, request_id: str) -> ComparisonSnapshot:
        with self._lock:
            return self._comparisons[request_id]

    def drop_comparison(self, request_id: str) -> None:
        with self._lock:
            self._comparisons.pop(request_id, None)
            self._adoptions.pop(request_id, None)

    def review_adoption(self, request_id: str, node_id: str | None, review_id: str) -> AdoptionReview | AdoptionRefusal:
        snapshot = self.get_comparison(request_id)
        if snapshot.recording is None:
            raise ValueError("Record a comparison before adopting checksums.")
        try:
            with acquire_database_claim(self.ledger_path, exclusive=False), self._ledger_read() as repository:
                selection = review_adoption(snapshot, repository, node_id)
        except DatabaseMaintenanceActive:
            return AdoptionRefusal("maintenance")
        with self._lock:
            if self._comparisons.get(request_id) is not snapshot:
                raise ValueError("The comparison is no longer open.")
            self._adoptions[request_id] = review_id, selection
        return selection.review

    def dismiss_adoption(self, request_id: str, review_id: str) -> bool:
        with self._lock:
            current = self._adoptions.get(request_id)
            if current is None or current[0] != review_id:
                return False
            del self._adoptions[request_id]
            return True

    def commit_adoption(self, request_id: str, token: str, direction: str) -> AdoptionResult | AdoptionRefusal:
        with self._lock:
            current = self._adoptions.get(request_id)
            if current is None or current[1].review.token != token:
                raise ValueError("Review the adoption again.")
            _, selection = current
            view = selection.review
            if direction == "a-to-b":
                source, target, pairs = view.a, view.b, selection.a_to_b
            elif direction == "b-to-a":
                source, target, pairs = view.b, view.a, selection.b_to_a
            else:
                raise ValueError("Unknown adoption direction.")
            if not pairs:
                raise ValueError("No eligible files in that direction.")
            del self._adoptions[request_id]

        try:
            claim = acquire_database_claim(self.ledger_path, exclusive=False)
        except DatabaseMaintenanceActive:
            return AdoptionRefusal("maintenance")
        with claim:
            recording = _MaintenanceRecording(
                self, ADOPTION_KIND, COMPARISON_KIND, direction, source, target,
                ledger_instance=lambda: selection.ledger_instance,
            )
            commit_began = False

            def committing() -> None:
                nonlocal commit_began
                commit_began = True

            try:
                try:
                    adopted = commit_adoption(
                        self.ledger_path, database=self._database(), claim=claim,
                        ledger_instance=selection.ledger_instance, pairs=pairs, committing=committing,
                    )
                except BaseException as error:
                    # If SQLite may have committed, leave History without an end.
                    if commit_began:
                        raise
                    changed = isinstance(error, LedgerChanged)
                    recording.end(OperationResult(
                        SessionState.REFUSED if changed else SessionState.FAILED,
                        disposition=Disposition.UNRUN,
                        phases=(PhaseResult(ADOPTION_KIND, PhaseStatus.FAILED, 0, len(pairs), 0, 0),),
                        error=FailureDetail(type(error).__name__, "The ledger changed since the comparison."
                                            if changed else "Could not adopt checksums."),
                    ))
                    if not isinstance(error, Exception):
                        raise
                    retire_exception_graph(error)
                    return AdoptionResult(0, 0, recording.state, "ledger-changed" if changed else "write-failed")
                recording.end(OperationResult(
                    SessionState.COMPLETED,
                    phases=(PhaseResult(ADOPTION_KIND, PhaseStatus.COMPLETED, adopted, len(pairs), 0, 0),),
                ))
                return AdoptionResult(adopted, len(pairs) - adopted, recording.state)
            finally:
                recording.close()

    def prepare_inventory(self, request: object) -> WorkflowPreparation:
        self._require_open()
        if not isinstance(request, InventoryRequest):
            raise TypeError("inventory requires InventoryRequest")
        prepared = bind_inventory_request(
            request,
            ledger_path=self.ledger_path,
            backend=self._scanner_backend,
            resolver=self._mounted_volume_resolver,
            database=self._database,
        )
        self._validate_prepared_location(prepared.binding)
        self._ensure_database_contracts()
        return WorkflowPreparation(
            prepared,
            (("volume", _volume_resource_key(prepared.binding.volume_id)),),
        )

    def open_inventory(self, checkpoint: object) -> _InventoryInvocation:
        self._require_open()
        if type(checkpoint) is not InventoryWorkflowRequest:
            raise TypeError("inventory requires an InventoryWorkflowRequest checkpoint")
        return _InventoryInvocation(
            checkpoint,
            self._inventory_deps,
        )

    def prepare_baseline(self, request: object) -> WorkflowPreparation:
        return self._prepare_integrity(request, IntegrityMode.BASELINE)

    def open_baseline(self, checkpoint: object) -> _IntegrityInvocation:
        return self._open_integrity(checkpoint, IntegrityMode.BASELINE)

    def prepare_verify(self, request: object) -> WorkflowPreparation:
        return self._prepare_integrity(request, IntegrityMode.VERIFY)

    def open_verify(self, checkpoint: object) -> _IntegrityInvocation:
        return self._open_integrity(checkpoint, IntegrityMode.VERIFY)

    def prepare_rebaseline(self, request: object) -> WorkflowPreparation:
        return self._prepare_integrity(request, IntegrityMode.REBASELINE)

    def open_rebaseline(self, checkpoint: object) -> _IntegrityInvocation:
        return self._open_integrity(checkpoint, IntegrityMode.REBASELINE)

    def settle_canceled_baseline(
        self,
        checkpoint: object,
        disposition: Disposition,
    ) -> OperationResult:
        return self._settle_canceled_integrity(
            checkpoint,
            disposition,
            IntegrityMode.BASELINE,
        )

    def settle_canceled_verify(
        self,
        checkpoint: object,
        disposition: Disposition,
    ) -> OperationResult:
        return self._settle_canceled_integrity(
            checkpoint,
            disposition,
            IntegrityMode.VERIFY,
        )

    def settle_canceled_rebaseline(
        self,
        checkpoint: object,
        disposition: Disposition,
    ) -> OperationResult:
        return self._settle_canceled_integrity(
            checkpoint,
            disposition,
            IntegrityMode.REBASELINE,
        )

    def read_execution_inventory(
        self, execution: RetainedExecutionBinding, plan: Plan,
    ) -> InventoryPublication:
        """Read the original execution target ledger without admitting its root."""
        with self._lock:
            self._require_open()
            review = self._retained_execution_review_locked(execution.task_id)
            artifact = self._plans.get(execution.request_id)
            if review.binding != execution or artifact is None or artifact.plan is not plan:
                raise ValueError("execution inventory binding changed")
        if plan.target_volume_id is None:
            raise KeyError("execution target location is unavailable")
        relative = _volume_relative_path(plan.target_root.path, plan.target_volume_evidence)
        with self._ledger_read() as repository:
            found = repository.get_inventory_at(plan.target_volume_id, relative)
        if found is None:
            raise KeyError("execution target location is unavailable")
        ledger_instance, location_id, rows = found
        from .inventory_projection import build_inventory_projection
        return InventoryPublication(
            build_inventory_projection(location_id, rows, root=ShellPath.scanned(
                plan.target_root, plan.target_volume_id, plan.target_volume_evidence,
            )), plan.target_root.path, None,
            ledger_instance,
        )

    def read_copied_paths(self, execution: RetainedExecutionBinding) -> tuple[str, ...]:
        with self._lock:
            self._require_open()
            review = self._retained_execution_review_locked(execution.task_id)
            if review.binding != execution:
                raise ValueError("copied-file scope execution binding changed")
            return successful_copied_paths(review)

    def audit_observer(self, record: SessionRecord) -> _LedgerClaimedObserver | None:
        """Open a session's History observer, or refuse it during maintenance.

        The observer holds shared claims on both the ledger and History, so a
        refusal on either means maintenance holds it. Any other failure stays
        the dispatcher's degraded audit.
        """
        try:
            return self._open_audit_observer(record)
        except DatabaseMaintenanceActive as error:
            message = str(error)
        # Raised outside the handler, so no refused-claim frames ride along.
        raise SessionAdmissionRefused(message)

    def _open_audit_observer(self, record: SessionRecord) -> _LedgerClaimedObserver | None:
        if record.checkpoint is None:
            raise ValueError("audit observer requires a nonterminal checkpoint")
        checkpoint = record.checkpoint
        if isinstance(checkpoint, RecoveryTask):
            queue = checkpoint.queue
            roots = (queue.source, queue.target) if checkpoint.execution else ()
            # History owns the first RUNNING envelope's time, which can
            # differ from the dispatcher's start just before publication.
            record = SessionRecord._from_stored(replace(record.stored, started_at=None), checkpoint)
            return self._stamped_observer(roots, record, self._held_context(checkpoint))
        if record.kind == COMPARISON_KIND:
            if type(checkpoint) is not ComparisonCheckpoint:
                raise TypeError("comparison history requires its typed checkpoint")
            pair = checkpoint.request
            if not pair.record:
                return None
            return self._stamped_observer(
                (pair.a, pair.b), record,
                HistoryContext(
                    run_token=pair.request_id, host_key=self.host_key, activity_kind=COMPARISON_KIND,
                    source_context=pair.a, target_context=pair.b, ledger_instance_id=checkpoint.ledger_instance,
                    family_id=self._desktop_family.get(),
                ),
            )
        if record.kind == EXECUTION_KIND:
            if type(checkpoint) is not ExecutionCheckpoint:
                raise TypeError("execution history requires its typed checkpoint")
            execution, _, _ = checkpoint.saved_state()
            plan_value = execution.plan
            return self._stamped_observer(
                (plan_value.source_root.path, plan_value.target_root.path),
                record,
                HistoryContext(
                    run_token=str(execution.run_id),
                    host_key=self.host_key,
                    activity_kind="sync",
                    source_context=plan_value.source_root.path,
                    target_context=plan_value.target_root.path,
                    family_id=self._desktop_family.get(),
                ),
            )
        if record.kind == INVENTORY_KIND:
            if type(checkpoint) is not InventoryWorkflowRequest:
                raise TypeError("inventory history requires its typed checkpoint")
            request = checkpoint
            activity_kind = INVENTORY_KIND
        elif record.kind in _INTEGRITY_KINDS:
            if type(checkpoint) is not IntegrityWorkflowRequest:
                raise TypeError("integrity history requires its typed checkpoint")
            request = checkpoint
            expected_mode = _INTEGRITY_KINDS[record.kind]
            if request.mode is not expected_mode:
                raise ValueError("integrity history kind does not match its checkpoint")
            activity_kind = request.mode.value
        else:
            return None
        root = _binding_root(request.binding)
        return self._stamped_observer(
            (root,),
            record,
            HistoryContext(
                run_token=request.request_id,
                host_key=self.host_key,
                activity_kind=activity_kind,
                subject_kind="location",
                subject_id=_location_subject_id(request.binding),
                ledger_instance_id=request.ledger_instance_id,
                family_id=self._desktop_family.get(),
            ),
        )

    def _stamped_observer(
        self, managed_roots: tuple[str, ...], record: SessionRecord, context: HistoryContext,
    ) -> _LedgerClaimedObserver:
        """Open the observer stamped with the ledger read under both claims.

        A context that names the ledger its subject id was read from keeps that
        stamp: if another process replaced it since, the run refuses the
        replacement, and its id must not name a folder there.

        Both shared claims are taken, ledger first in maintenance's order,
        before either database is opened, so maintenance on either refuses
        here with ``DatabaseMaintenanceActive`` instead of failing the cold
        open as an ordinary audit failure. The ledger's claim is held until
        the observer closes, so no maintenance can replace the ledger the
        stamp names while the run lives, whichever History it names; the
        observer holds History's own. Every failure here releases both.
        """

        claim = acquire_database_claim(self.ledger_path, exclusive=False)
        try:
            with acquire_database_claim(self.history_path, exclusive=False):
                observer = self._ensure_history_store(managed_roots).observer(
                    record, replace(context, ledger_instance_id=self._audit_stamp(context.ledger_instance_id)),
                )
            return _LedgerClaimedObserver(observer, claim)
        except BaseException:
            claim.release()
            raise

    def _audit_stamp(self, subject: str | None) -> str:
        current = self._ledger_instance_id()
        return subject or current

    def read_ledger_instance(self) -> str:
        """The open ledger's instance, for ids the caller reads after it.

        Read it first: a restore between the two leaves ids of the new ledger
        with the old instance, which refuses them. The other order would pass.
        """

        return self._ledger_instance_id()

    def require_ledger_instance(self, expected: str) -> None:
        """Refuse what ids read from the ledger ``expected`` found, once another replaced it.

        Call it after reading by them: every restore mints an instance and none
        returns, so ``expected`` still being there means it answered.
        """

        if self._ledger_instance_id() != expected:
            raise RememberedLocationReplaced(expected)

    def _ledger_instance_id(self) -> str:
        # The ledger a run records against; workflows is where the pair meets.
        with self._ledger_read() as repository:
            return repository.ledger_instance_id()

    def get_plan_review(
        self,
        request_id: str,
        *,
        user_deselected: frozenset[str] = frozenset(),
        expected_artifact: object | None = None,
    ) -> PlanReview:
        artifact = self.get_plan(request_id)
        if expected_artifact is not None and artifact is not expected_artifact:
            raise ValueError("plan changed before review projection")
        plan_value = artifact.plan
        decision = derive_execution_selection(
            plan_value,
            user_deselected=user_deselected,
        )
        exclusions = {item.op_id: item for item in decision.exclusions}
        warnings = tuple(
            _warning_text("source", warning.code.value, warning.rel_path, warning.detail)
            for warning in artifact.source_scan.warnings
        ) + tuple(
            _warning_text("target", warning.code.value, warning.rel_path, warning.detail)
            for warning in artifact.target_scan.warnings
        )
        return PlanReview(
            request_id=request_id,
            source_path=plan_value.source_root.path,
            target_path=plan_value.target_root.path,
            source_volume=_volume_text(plan_value.source_volume_id),
            target_volume=_volume_text(plan_value.target_volume_id),
            deletion_policy=plan_value.deletion_policy.value,
            trash_on_update=plan_value.trash_on_update,
            semantic_settings=_sync_options_view(
                artifact.request.options
            ),
            fingerprint=str(plan_value.fingerprint),
            selection_digest_hex=execution_selection_digest_hex(decision),
            required_bytes=scalar_64_to_text(
                calculate_required_bytes(
                    tuple(
                        operation
                        for operation in plan_value.operations
                        if operation.op_id in decision.selection
                    ),
                    target_profile=plan_value.target_profile,
                    trash_on_update=plan_value.trash_on_update,
                ),
                "plan review required_bytes",
            ),
            free_bytes=(
                None
                if artifact.verdict.observed.free_space is None
                else scalar_64_to_text(
                    artifact.verdict.observed.free_space,
                    "plan review free_bytes",
                )
            ),
            reclaimable_temp_bytes=scalar_64_to_text(
                artifact.verdict.observed.reclaimable_temp_bytes,
                "plan review reclaimable_temp_bytes",
            ),
            warnings=warnings,
            refusals=refusal_views(artifact.verdict),
            operations=tuple(
                PlanOperationView(
                    operation_id=str(operation.op_id),
                    kind=operation.kind.value,
                    source_path=operation.source_rel_path,
                    target_path=operation.target_rel_path,
                    prior_target_path=operation.prior_target_rel_path,
                    reason=operation.reason.value,
                    blocked_reason=None
                    if operation.blocked_reason is None
                    else operation.blocked_reason.value,
                    selection_outcome=None
                    if operation.op_id not in exclusions
                    else exclusions[operation.op_id].outcome.value,
                    selection_reason=None
                    if operation.op_id not in exclusions
                    else exclusions[operation.op_id].reason,
                    content_bytes=scalar_64_to_text(
                        operation.content_bytes,
                        "plan operation content_bytes",
                    ),
                )
                for operation in plan_value.operations
            ),
        )

    def commit_plan(
        self,
        request_id: str,
        *,
        run_id: str | None = None,
        committed_at: datetime | None = None,
        verify_after_execute: bool = False,
        user_deselected: frozenset[str] = frozenset(),
        expected_artifact: object | None = None,
        selection_decision: ExecutionSelection | None = None,
        expected_token: CommitToken | None = None,
    ) -> ExecutionRequest:
        artifact, decision = self._committable_selection(
            request_id,
            user_deselected=user_deselected,
            expected_artifact=expected_artifact,
            selection_decision=selection_decision,
        )
        if expected_token is not None:
            require_commit_token_match(
                expected_token, _commit_token(artifact, decision)
            )
        selection = decision.selection
        if not selection:
            raise ValueError("Nothing is selected to synchronize")
        committed = committed_at or self.clock.now()
        _require_utc(committed, "commitment")
        commitment = Commitment(
            artifact.plan.fingerprint,
            decision.selection_digest,
            committed,
            artifact.request.ledger_instance_id,
        )
        token = run_id or uuid4().hex
        return ExecutionRequest(
            ExecuteContinuation(
                ExecutionSet(
                    artifact.plan,
                    selection,
                    token,
                    commitment=commitment,
                    user_deselected=user_deselected,
                ),
                verify_after_execute=verify_after_execute,
            )
        )

    def issue_commit_token(
        self,
        request_id: str,
        *,
        user_deselected: frozenset[str] = frozenset(),
        expected_artifact: object | None = None,
        selection_decision: ExecutionSelection | None = None,
    ) -> CommitToken:
        """Return the token a later ``commit_plan`` must be given for this review."""

        artifact, decision = self._committable_selection(
            request_id,
            user_deselected=user_deselected,
            expected_artifact=expected_artifact,
            selection_decision=selection_decision,
        )
        if not decision.selection:
            raise ValueError("Nothing is selected to synchronize")
        return _commit_token(artifact, decision)

    def resolve_selection(
        self,
        request_id: str,
        request: SelectionRequest,
        *,
        expected_artifact: object | None = None,
        expected_token: CommitToken | None = None,
    ) -> frozenset[str]:
        """Return the user deselection one command's selection makes on this plan.

        A selection naming ids the plan does not have, or ids it already
        leaves out, raises ``SelectionRequestError``. With ``expected_token``
        the token's ledger and plan are compared first, so a plan that
        changed since review is refused as changed (``CommitTokenMismatch``),
        not for the ids it no longer holds.
        """

        artifact = self.get_plan(request_id)
        if expected_artifact is not None and artifact is not expected_artifact:
            raise ValueError("plan changed before selection")
        try:
            return resolve_selection_request(artifact.plan, request)
        except SelectionRequestError:
            if expected_token is not None:
                current = _commit_token(
                    artifact, derive_execution_selection(artifact.plan)
                )
                try:
                    require_commit_token_match(expected_token, current)
                except CommitTokenMismatch as mismatch:
                    if mismatch.difference is not CommitMismatch.SELECTION_DIGEST:
                        raise
            raise

    def _committable_selection(
        self,
        request_id: str,
        *,
        user_deselected: frozenset[str],
        expected_artifact: object | None,
        selection_decision: ExecutionSelection | None,
    ) -> tuple[PlanArtifact, ExecutionSelection]:
        artifact = self.get_plan(request_id)
        if expected_artifact is not None and artifact is not expected_artifact:
            raise ValueError("plan changed before selection commitment")
        if isinstance(artifact, CommittedPlan) or not artifact.verdict.ok:
            raise ValueError("a refused plan cannot be committed")
        decision = (
            derive_execution_selection(
                artifact.plan,
                user_deselected=user_deselected,
            )
            if selection_decision is None
            else require_derived_execution_selection(
                selection_decision,
                plan=artifact.plan,
                user_deselected=user_deselected,
            )
        )
        return artifact, decision

    def get_execution_details(self, run_id: str) -> ExecutionDetails:
        with self._lock:
            details = self._execution_details.get(run_id)
        return details or ExecutionDetails(run_id)

    def read_execution_evidence(
        self,
        run_token: str,
        subjects: tuple[ExecutionEvidenceSubject, ...],
    ) -> ExecutionEvidenceWindow:
        admit_execution_evidence_subjects(run_token, subjects)
        self._require_open()
        if not subjects:
            return ExecutionEvidenceWindow(run_token, ())
        with self._ledger_read() as repository:
            return classify_execution_evidence(repository, run_token, subjects)

    def read_live_execution_evidence(
        self, run_token: str, operation_ids: tuple[str, ...], *,
        plan: Plan, selection: frozenset[str], ledger_instance: str | None,
    ) -> ExecutionEvidenceWindow:
        admit_execution_ids(operation_ids)
        empty = ExecutionEvidenceWindow(run_token, ())
        with self._lock:
            self._require_open()
            live = self._live_executions.get(run_token)
            if live is None or not operation_ids:
                return empty
            expected = ledger_instance or live.ledger_instance_id
            copies = live.copy_operations
        if expected is None:
            return empty
        if copies is None:
            # Index once, away from the runtime lock. The run owns this cache
            # across pauses and drops it with its start record at settlement.
            copies = live_copy_operations(plan, selection)
            with self._lock:
                if self._live_executions.get(run_token) is not live:
                    return empty
                live.copy_operations = copies
        operations = tuple(copies[key] for key in operation_ids if key in copies)
        if not operations:
            return empty
        with self._ledger_read() as repository:
            if repository.ledger_instance_id() != expected:
                return empty
            return read_live_copy_evidence(repository, run_token, operations)

    def capture_execution_review(
        self,
        binding: RetainedExecutionBinding,
        result: OperationResult | None,
        *,
        plan: Plan | None = None,
        selection: frozenset[str] | None = None,
    ) -> RetainedExecutionSummary:
        """Publish or revalidate one exact task-bound terminal result."""

        with self._lock:
            self._require_open()
            current = self._retained_execution_reviews.get(binding.task_id)
            if current is not None:
                if current.binding != binding:
                    raise ValueError("retained execution binding changed")
                if result is not None and current.result is not result:
                    raise ValueError("retained execution result identity changed")
                return current.summary
            if result is None or plan is None or selection is None:
                raise ValueError("retained execution capture authority is unavailable")
            review = build_retained_execution_review(
                binding,
                result,
                plan,
                selection,
                details=self._execution_details.get(binding.run_id),
            )
            self._retained_execution_reviews[binding.task_id] = review
            return review.summary

    def read_task_execution_summary(self, task_id: str) -> RetainedExecutionSummary:
        with self._lock:
            self._require_open()
            return self._retained_execution_review_locked(task_id).summary

    def read_task_execution_items(
        self,
        task_id: str,
        operation_ids: tuple[str, ...],
    ) -> RetainedExecutionItemWindow:
        with self._lock:
            self._require_open()
            review = self._retained_execution_review_locked(task_id)
            return read_retained_operation_items(review, operation_ids)

    def read_task_integrity_items(
        self,
        task_id: str,
        operation_ids: tuple[str, ...],
    ) -> RetainedIntegrityItemWindow:
        with self._lock:
            self._require_open()
            review = self._retained_execution_review_locked(task_id)
            return read_retained_integrity_items(review, operation_ids)

    def read_task_execution_evidence(
        self,
        task_id: str,
        operation_ids: tuple[str, ...],
    ) -> ExecutionEvidenceWindow:
        with self._lock:
            self._require_open()
            review = self._retained_execution_review_locked(task_id)
            run_id = review.binding.run_id
            subjects = retained_evidence_subjects(review, operation_ids)
        return self.read_execution_evidence(run_id, subjects)

    def retire_captured_execution_review(self, task_id: str) -> None:
        """Idempotently release a review after its task association is retired."""

        with self._lock:
            self._retained_execution_reviews.pop(task_id, None)

    def _retained_execution_review_locked(
        self,
        task_id: str,
    ) -> RetainedExecutionReview:
        review = self._retained_execution_reviews.get(task_id)
        if review is None:
            raise KeyError(task_id)
        return review

    def drop_execution_details(self, run_id: str) -> None:
        with self._lock:
            self._execution_details.pop(run_id, None)

    def get_inventory_details(self, request_id: str) -> InventoryDetails:
        with self._lock:
            details = self._inventory_details.get(request_id)
        if details is None:
            raise KeyError(request_id)
        return details

    def capture_inventory_integrity(
        self, task_id: str, request_id: str, session_id: str, mode: str,
        location_id: int, result: OperationResult | None,
    ) -> RetainedInventoryIntegrity:
        """Retain ordinary terminal facts independently of the current ledger."""
        with self._lock:
            self._require_open()
            current = self._retained_inventory_integrity.get(task_id)
            identity = (task_id, request_id, session_id, mode, location_id)
            if current is not None:
                if identity != (current.task_id, current.request_id, current.session_id,
                                current.mode, current.location_id):
                    raise ValueError("ordinary integrity result binding changed")
                return current
            if type(result) is not OperationResult or mode not in _INTEGRITY_KINDS:
                raise ValueError("ordinary terminal result is unavailable")
            if len(result.items) > MAX_PLAN_REVIEW_ROWS:
                raise ValueError("ordinary integrity results exceed inventory capacity")
            items = tuple(result_item_view(item) for item in result.items
                          if type(item) is IntegrityOutcome)
            if any(item.location_id != str(location_id) or item.phase != mode for item in items):
                raise ValueError("ordinary integrity result changed location or mode")
            retained = RetainedInventoryIntegrity(*identity, operation_result_view(result), items)
            self._retained_inventory_integrity[task_id] = retained
            return retained

    def read_inventory_integrity(self, task_id: str) -> RetainedInventoryIntegrity:
        with self._lock:
            return self._retained_inventory_integrity[task_id]

    def retire_inventory_integrity(self, task_id: str) -> None:
        with self._lock:
            self._retained_inventory_integrity.pop(task_id, None)

    def drop_inventory_details(self, request_id: str) -> None:
        with self._lock:
            self._inventory_details.pop(request_id, None)

    def list_inventory(
        self, location_id: int, selected_paths: tuple[str, ...] = ()
    ) -> tuple[InventorySnapshot, ...]:
        with self._ledger_read() as repository:
            return repository.get_inventory(
                location_id,
                None if not selected_paths else selected_paths,
            )

    def read_inventory_checksums(
        self, location_id: int, row_ids: tuple[str, ...], *, ledger_instance: str,
    ) -> InventoryChecksums:
        """One bounded location window. A reused row id cannot attest an old path."""
        if type(row_ids) is not tuple or len(row_ids) > RETAINED_EXECUTION_READ_LIMIT:
            raise ValueError("inventory checksum read exceeds one review window")
        self._require_open()
        if not row_ids:
            return {}
        with self._ledger_read() as repository:
            rows = repository.get_inventory_by_row_ids(location_id, row_ids)
        self.require_ledger_instance(ledger_instance)
        return {(row.row_id, row.rel_path_key): None if row.attestation is None else row.attestation.content
                for row in rows}

    def read_inventory_row(self, location_id: int, row_id: str) -> InventorySnapshot | None:
        """Read exactly one location-owned current subject and its evidence."""
        with self._ledger_read() as repository:
            rows = repository.get_inventory_by_row_ids(location_id, (row_id,))
        return rows[0] if rows else None

    def mapping_ids_for_location(self, location_id: int) -> tuple[int, ...]:
        with self._ledger_read() as repository:
            return repository.mapping_ids_for_location(location_id)

    def list_stale_inventory(
        self, location_id: int, verified_before: datetime
    ) -> tuple[InventorySnapshot, ...]:
        self._require_open()
        _require_utc(verified_before, "stale inventory cutoff")
        with self._ledger_read() as repository:
            return repository.get_stale_inventory(location_id, verified_before)

    def list_unacknowledged_missing(
        self, location_id: int
    ) -> tuple[InventorySnapshot, ...]:
        with self._ledger_read() as repository:
            return repository.get_unacknowledged_missing(location_id)

    def list_inventory_page(
        self,
        location_id: int,
        *,
        limit: int,
        after_row_id: str | None = None,
        missing: bool = False,
        acknowledged: bool = False,
    ) -> InventoryRowPageView:
        """One page of a location's ledger rows by path, without scanning or writing.

        ``KeyError`` for a location the ledger does not hold;
        ``InventoryCursorError`` for a cursor that is not one of its rows.
        """

        self._require_open()
        after = None
        if after_row_id is not None:
            if (
                type(after_row_id) is not str
                or not after_row_id.isascii()
                or not after_row_id.isdecimal()
                or len(after_row_id) > 15
            ):
                raise InventoryCursorError(f"{after_row_id!r} is not a row id")
            after = int(after_row_id)
        with self._ledger_read() as repository:
            page = repository.get_inventory_page(
                location_id, limit=limit, after_row_id=after,
                missing=missing, acknowledged=acknowledged,
            )
        location = page.location
        return InventoryRowPageView(
            location.location_id,
            None if location.mount_hint is None else _join_volume_root(
                location.mount_hint, location.volume_relative_path,
            ),
            tuple(inventory_row_view(row) for row in page.rows),
            page.rows[-1].row_id if page.has_more else None,
        )

    def missing_row_scope(
        self,
        location_id: int,
        paths: tuple[str, ...] = (),
        *,
        whole_location: bool = False,
    ) -> MissingRowScope:
        """Check a visibility change's scope, as the desktop's review tree scopes it.

        A path names its own row and every row under it, as a folder node in
        the inventory review does; ``whole_location`` names the location's
        root. Reads only path-key ranges, never the whole location, and
        writes nothing. ``KeyError`` for an unknown location;
        ``PathValidationError`` for a path that is not a safe relative path.
        """

        self._require_open()
        keys = _missing_scope_keys(paths, whole_location)
        with self._ledger_read() as repository:
            repository.get_location(location_id)
            unmatched = tuple(
                path for path in paths
                if not repository.has_rows_at_or_under(location_id, normalize_relative_path(path))
            )
            has_missing = any(
                repository.get_missing_row_page(
                    location_id, path_key=key, after_key=None, limit=1,
                )[0]
                for key in keys
            )
        return MissingRowScope(has_missing, unmatched)

    def change_missing_visibility(
        self,
        action: str,
        location_id: int,
        paths: tuple[str, ...] = (),
        *,
        whole_location: bool = False,
        command_id: str,
        changed_at: datetime,
        ledger_instance: str | None = None,
    ) -> MissingVisibilityCounts:
        """Acknowledge or restore the missing rows at or under ``paths`` (or all of them).

        Reads one page of row ids at a time by path-key range and changes each
        row through the ledger owner, which applies it only while the row is
        still missing; a location of any size is changed in pages. A failure
        can leave earlier rows changed. Each row's command id derives from
        ``command_id``, which must be new for each call: a row already in the
        target state is left without a receipt, so a rerun writes nothing.

        ``ledger_instance`` is the ledger the caller checked the scope in, else
        the one open now. Once another replaces it nothing more is changed:
        ``RememberedLocationReplaced`` says what was, in its ``changed``.
        """

        self._require_open()
        visibility = InventoryVisibilityAction(action)
        keys = _missing_scope_keys(paths, whole_location)
        _require_utc(changed_at, "inventory visibility change")
        if type(command_id) is not str or not command_id:
            raise ValueError("command_id must be nonempty")
        self._ensure_database_contracts()
        expected = self.read_ledger_instance() if ledger_instance is None else ledger_instance
        counts: Counter[str] = Counter()
        try:
            for key in keys:
                after: str | None = None
                while True:
                    with self._ledger_read() as repository:
                        rows, has_more = repository.get_missing_row_page(
                            location_id, path_key=key, after_key=after,
                            limit=_MISSING_VISIBILITY_PAGE_ROWS,
                        )
                    # A replaced ledger's empty page is not the end of the scope.
                    self.require_ledger_instance(expected)
                    for row_id, _key in rows:
                        disposition = change_inventory_visibility(
                            _visibility_row_command_id(command_id, row_id),
                            location_id,
                            row_id,
                            visibility,
                            ledger_path=self.ledger_path,
                            clock=self.clock,
                            changed_at=changed_at,
                            database=self._database(),
                            replayable=False,
                            ledger_instance=expected,
                        )
                        counts[disposition.value] += 1
                    if not has_more:
                        break
                    after = rows[-1][1]
        except RememberedLocationReplaced:
            raise RememberedLocationReplaced(expected, _visibility_counts(counts)) from None
        return _visibility_counts(counts)

    def acknowledge_inventory(
        self,
        command_id: str,
        location_id: int,
        row_id: str,
        *,
        changed_at: datetime | None = None,
        replayable: bool = True,
        ledger_instance: str | None = None,
    ) -> RecordDisposition:
        self._require_open()
        self._ensure_database_contracts()
        return self._change_inventory_visibility(
            command_id,
            location_id,
            row_id,
            InventoryVisibilityAction.ACKNOWLEDGE,
            changed_at=changed_at,
            replayable=replayable,
            ledger_instance=ledger_instance,
        )

    def restore_inventory(
        self,
        command_id: str,
        location_id: int,
        row_id: str,
        *,
        changed_at: datetime | None = None,
        replayable: bool = True,
        ledger_instance: str | None = None,
    ) -> RecordDisposition:
        self._require_open()
        self._ensure_database_contracts()
        return self._change_inventory_visibility(
            command_id,
            location_id,
            row_id,
            InventoryVisibilityAction.RESTORE,
            changed_at=changed_at,
            replayable=replayable,
            ledger_instance=ledger_instance,
        )

    def _change_inventory_visibility(
        self,
        command_id: str,
        location_id: int,
        row_id: str,
        action: InventoryVisibilityAction,
        *,
        changed_at: datetime | None,
        replayable: bool,
        ledger_instance: str | None,
    ) -> RecordDisposition:
        at = self.clock.now() if changed_at is None else changed_at
        _require_utc(at, "inventory visibility change")
        return change_inventory_visibility(
            command_id,
            location_id,
            row_id,
            action,
            ledger_path=self.ledger_path,
            clock=self.clock,
            changed_at=at,
            database=self._database(),
            replayable=replayable,
            ledger_instance=ledger_instance,
        )

    def list_history(
        self, limit: int = 50, *, read_ledger: bool = True,
    ) -> tuple[HistoryRunSummaryView, ...]:
        """Summaries with ledger membership; ``read_ledger=False`` marks it unknown."""

        with self._history_read() as repository:
            if repository is None:
                return ()
            summaries = repository.list_summaries(limit)
            ledger = self._history_ledger(summaries, repository) if read_ledger and summaries else None
            return tuple(_history_summary_view(item, ledger) for item in summaries)

    def list_history_page(
        self,
        limit: int = 50,
        *,
        activity_kind: str | tuple[str, ...] | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        after: str | None = None,
        read_ledger: bool = True,
    ) -> HistoryRunPageView:
        """One page of run summaries, newest first, filtered by kind and start time.

        ``after`` is a page's ``next_cursor``, or ``HistoryCursorError``; ``since``
        (inclusive) and ``until`` (exclusive) must be aware UTC, ``since``
        earlier. Like ``list_history``, writes nothing and reads the ledger
        only to mark membership.
        """

        if not is_history_activity_filter(activity_kind):
            raise ValueError(f"unknown history activity kind: {activity_kind}")
        if since is not None:
            _require_utc(since, "history lower time bound")
        if until is not None:
            _require_utc(until, "history upper time bound")
        cursor = None
        if after is not None:
            try:
                cursor = HistorySummaryCursor.parse(after)
            except ValueError:
                raise HistoryCursorError("not a History cursor (<run id>@<UTC time>)") from None
        with self._history_read() as repository:
            if repository is None:
                return HistoryRunPageView((), None)
            page = repository.list_summary_page(
                limit, activity_kind=activity_kind, since=since, until=until, after=cursor,
            )
            ledger = (
                self._history_ledger(page.summaries, repository) if read_ledger and page.summaries else None
            )
            return HistoryRunPageView(
                tuple(_history_summary_view(item, ledger) for item in page.summaries),
                None if page.next_cursor is None else page.next_cursor.text(),
            )

    def get_history_summary(
        self, run_token: str, *, read_ledger: bool = True,
    ) -> HistoryRunSummaryView:
        with self._history_read() as repository:
            if repository is None:
                raise KeyError(run_token)
            summary = repository.get_summary(run_token)
            ledger = self._history_ledger((summary,), repository) if read_ledger else None
            return _history_summary_view(summary, ledger)

    def save_history_note(
        self, run_token: str, expected: str | None, note: str | None,
    ) -> HistoryNoteSaveView:
        """Save, or with blank text remove, one run's note (``HistoryStore.save_note``).

        One short transaction under History's shared claim, so it runs beside
        sessions recording there and is refused, never queued, while
        maintenance holds History. Every expected failure is the view's
        ``reason``. A missing History knows no run and is not created: the
        check below creates nothing, and once it passes the open owner keeps
        the file in place.
        """

        if type(run_token) is not str or not (expected is None or type(expected) is str):
            raise TypeError("a note save needs a run token and the note it replaces")
        self._require_open()
        problem = self._history_recording_problem()
        if problem is None:
            try:
                with acquire_database_claim(self.history_path, exclusive=False):
                    saved = self._ensure_history_store(()).save_note(run_token, expected, note)
                return HistoryNoteSaveView(saved.check.value, saved.note)
            except HistoryNoteInvalid as error:
                return HistoryNoteSaveView("refused", None, "note-invalid", str(error))
            except DatabaseMaintenanceActive:
                problem = _HISTORY_MAINTAINED
            except (RecordingError, sqlite3.Error, OSError) as error:
                problem = _history_write_problem(error)
        if problem.remedy.kind is HistoryRemedyKind.CREATE:
            return HistoryNoteSaveView("unknown-run", None)
        busy = problem.remedy.kind is HistoryRemedyKind.WAIT
        return HistoryNoteSaveView(
            "refused", None, "history-in-use" if busy else "history-unavailable",
            problem.text, problem.remedy,
        )

    def resolve_run_scope(
        self, run_token: str, *, ledger_instance_sink: Callable[[str], None] | None = None,
    ) -> RunScope:
        """The files one sync run copied, as History records them, or why not.

        Reads History and the ledger and writes neither. History defines the
        files only for a finished sync run with a healthy audit that belongs
        to the current ledger (the read rule History marks runs by); the
        ledger defines where, by the location it recorded the run writing.
        A run History holds only part of is never narrowed to that part: it
        is refused with what History holds and, when the ledger recorded the
        whole run, how many copies it made. A scope is never truncated.

        ``ledger_instance_sink`` gets the instance of the ledger its location
        id belongs to, whenever that ledger was read.
        """

        if type(run_token) is not str:
            raise TypeError("run token must be text")
        with self._history_read() as repository:
            if repository is None:
                return RunScope(run_token, RunScopeRefusal.UNKNOWN_RUN)
            try:
                summary = repository.get_summary(run_token)
            except KeyError:
                return RunScope(run_token, RunScopeRefusal.UNKNOWN_RUN)
        kind = summary.activity_kind
        target = summary.target_context
        if kind != "sync":
            return RunScope(run_token, RunScopeRefusal.NOT_A_SYNC, kind, target)
        healthy = _history_holds(summary) == "whole"
        # Unlike History listings, an unreadable ledger is an error here.
        with self._ledger_read() as ledger:
            lineage = ledger.ledger_lineage()
            if ledger_instance_sink is not None:
                # Read before the id below, as read_ledger_instance says.
                ledger_instance_sink(lineage.instance_id)
            current = _ledger_membership(summary, lineage) == "current"
            # The ledger's ids are looked up only for a run of this ledger.
            recorded = ledger.read_run_record(run_token) if current else None
        if not current:
            return RunScope(run_token, RunScopeRefusal.EARLIER_LEDGER, kind, target)
        location_id = None if recorded is None else recorded.target_location_id
        if not summary.finalized and (recorded is None or not recorded.finished):
            # Still running, or stopped before either database recorded its end.
            return RunScope(
                run_token, RunScopeRefusal.UNFINISHED, kind, target, location_id
            )
        # Stage one keeps every successful copy, even when the set is empty.
        if summary.prune_stage == 2:
            return RunScope(
                run_token, RunScopeRefusal.PRUNED, kind, target, location_id,
                pruned_at=summary.pruned_at,
            )
        copies: list[str] = []
        read = after_order = 0
        while after_order < summary.held_item_count:
            with self._history_read() as repository:
                if repository is None:
                    raise RuntimeError("History closed while its run was read")
                try:
                    page = repository.get_item_page(
                        run_token,
                        after_order=after_order,
                        through_order=summary.held_item_count,
                        removed_item_count=summary.removed_item_count,
                        limit=MAX_HISTORY_PAGE_SIZE,
                    )
                except (KeyError, ValueError) as error:
                    raise RuntimeError(
                        "History changed while the run was read. Nothing was verified. Run the command again."
                    ) from error
            copies.extend(
                snapshot.item.path
                for snapshot in page.items
                if is_successful_copy(snapshot.item)
            )
            read += len(page.items)
            if not page.has_more:
                break
            if page.next_after_order <= after_order:
                raise RuntimeError("history item page did not advance")
            after_order = page.next_after_order
        # A short read would narrow the scope without saying so.
        if read != summary.held_item_count:
            raise RuntimeError("history item watermark is incomplete")
        if not healthy:
            whole = recorded is not None and recorded.finished and recorded.recording_ok
            return RunScope(
                run_token,
                RunScopeRefusal.DEGRADED_AUDIT,
                kind,
                target,
                location_id,
                history_copies=len(copies),
                run_copies=recorded.copied_count if whole else None,
                # The ledger may finish a run moments before History does.
                history_finished=summary.finalized,
            )
        if location_id is None:
            return RunScope(run_token, RunScopeRefusal.TARGET_UNRECORDED, kind, target)
        try:
            paths = copied_path_scope(copies)
        except IntegrityCandidateLimitError:
            # Refused whole with its count; a scope is never truncated.
            return RunScope(
                run_token,
                RunScopeRefusal.TOO_MANY_COPIES,
                kind,
                target,
                location_id,
                history_copies=len({normalize_relative_path(path) for path in copies}),
                copy_limit=INTEGRITY_CANDIDATE_ROW_LIMIT,
            )
        return RunScope(run_token, None, kind, target, location_id, paths)

    def _history_ledger(
        self, summaries: Iterable[HistoryRunSummary], history: HistoryRepository,
    ) -> _HistoryLedger | None:
        # Read once after History, as a second snapshot: a restore between the
        # two reads only leaves the view behind. The lineage and the page's
        # location subjects come from that one snapshot, so a location shown
        # belongs to the ledger that judged membership. A missing, damaged or
        # refused ledger never blocks History; its runs' membership is unknown.
        ids = {
            location_id
            for run in summaries
            if run.activity_kind not in (PURGE_KIND, FORGET_KIND) or _recorded_path(run.source_context) is None
            if (location_id := _subject_location_id(run)) is not None
        }
        if len(ids) > MAX_LINEAGE_LOCATIONS:
            # A History page holds at most that many runs: a caller's bug.
            raise ValueError("a History page names too many locations")
        try:
            with self._ledger_read() as repository:
                lineage, locations = repository.ledger_lineage_with_locations(ids)
        except (sqlite3.Error, OSError, ValueError):
            return None
        except RuntimeError:
            # Close began while this History read was active: it still
            # completes, but no ledger reader may open now.
            if self._closing or self._closed:
                return None
            raise
        return lineage, locations, _forget_runs(
            history, lineage, tuple(sorted(ids - locations.keys())),
        )

    def get_history_items(
        self,
        run_token: str,
        *,
        after_order: int = 0,
        through_order: int | None = None,
        removed_item_count: int | None = None,
        limit: int = 256,
    ) -> HistoryItemPageView:
        with self._history_read() as repository:
            if repository is None:
                raise KeyError(run_token)
            return _history_item_page_view(
                repository.get_item_page(
                    run_token,
                    after_order=after_order,
                    through_order=through_order,
                    removed_item_count=removed_item_count,
                    limit=limit,
                )
            )

    def get_history_events(
        self,
        run_token: str,
        *,
        after_seq: int = 0,
        through_seq: int | None = None,
        limit: int = 256,
    ) -> HistoryEventPageView:
        with self._history_read() as repository:
            if repository is None:
                raise KeyError(run_token)
            return _history_event_page_view(
                repository.get_event_page(
                    run_token,
                    after_seq=after_seq,
                    through_seq=through_seq,
                    limit=limit,
                )
            )

    @contextmanager
    def _ledger_read(self) -> Iterator[LedgerRepository]:
        with self._ledger_reader_lock:
            self._require_open()
            if self._ledger_reader is None:
                self._database_exists(history=False)
                self._ledger_reader = LedgerRepository(self.ledger_path, database=self._database())
            try:
                yield self._ledger_reader
            except BaseException as error:
                if self._close_failed_reader(self._ledger_reader, error):
                    self._ledger_reader = None
                raise

    @contextmanager
    def _history_read(self) -> Iterator[HistoryRepository | None]:
        with self._history_reader_lock:
            self._require_open()
            if self._history_reader is None:
                if not self._database_exists(history=True):
                    yield None
                    return
                self._history_reader = HistoryRepository(
                    self.history_path,
                    classification_query=_HISTORY_CLASSIFICATION_QUERY,
                    database=self._database(history=True),
                )
            try:
                yield self._history_reader
            except BaseException as error:
                if self._close_failed_reader(self._history_reader, error):
                    self._history_reader = None
                raise

    def _close_failed_reader(
        self, reader: LedgerRepository | HistoryRepository, primary: BaseException,
    ) -> bool:
        try:
            reader.close()
        except BaseException as cleanup:
            with self._lock:
                self._closing = True
            if isinstance(primary, Exception) and not isinstance(cleanup, Exception):
                raise cleanup from primary
            primary.add_note("runtime database reader close was incomplete")
            return False
        return True

    def close(self) -> None:
        # After any maintenance run still under way, its History record included.
        with self._close_lock, self._maintenance_lock:
            with self._lock:
                if self._closed:
                    return
                self._closing = True
                store = self._history_store
            if store is not None:
                store.close()
                with self._lock:
                    self._history_store = None
            with self._ledger_reader_lock:
                if self._ledger_reader is not None:
                    self._ledger_reader.close()
                    self._ledger_reader = None
            with self._history_reader_lock:
                if self._history_reader is not None:
                    self._history_reader.close()
                    self._history_reader = None
            with self._database_pair_lock:
                if self._history_database is not None:
                    self._history_database.close()
                    self._history_database = None
                if self._ledger_database is not None:
                    self._ledger_database.close()
                    self._ledger_database = None
            if self._recovery is not None:
                self._recovery.close()
            with self._lock:
                self._plans.clear()
                self._packed_plans = PackedPlans()
                self._execution_details.clear()
                self._retained_execution_reviews.clear()
                self._retained_inventory_integrity.clear()
                self._comparisons.clear()
                self._storage.clear()
                self._adoptions.clear()
                self._inventory_details.clear()
                self._live_executions.clear()
                self._closed = True

    def _resolve_volume(self, path: str) -> VolumeId:
        resolved = self._scanner_backend.resolve_root(path)
        return self._scanner_backend.volume_snapshot(resolved).volume_id

    def _resources_for_paths(
        self, source_path: str, target_path: str
    ) -> tuple[tuple[str, str], ...]:
        volumes = {
            self._resource_resolver(source_path),
            self._resource_resolver(target_path),
        }
        return tuple(
            sorted(("volume", _volume_resource_key(volume)) for volume in volumes)
        )

    def _prepare_integrity(
        self, request: object, mode: IntegrityMode
    ) -> WorkflowPreparation:
        self._require_open()
        if not isinstance(request, IntegrityRequest):
            raise TypeError(f"{mode.value} requires IntegrityRequest")
        if request.mode is not mode:
            raise ValueError(
                f"{mode.value} preparation requires mode={mode.value}"
            )
        prepared = bind_integrity_request(
            request,
            ledger_path=self.ledger_path,
            backend=self._scanner_backend,
            resolver=self._mounted_volume_resolver,
            database=self._database,
        )
        self._validate_prepared_location(prepared.binding)
        self._ensure_database_contracts()
        return WorkflowPreparation(
            prepared,
            (("volume", _volume_resource_key(prepared.binding.volume_id)),),
        )

    def _open_integrity(
        self, checkpoint: object, mode: IntegrityMode
    ) -> _IntegrityInvocation:
        self._require_open()
        if type(checkpoint) is not IntegrityWorkflowRequest:
            raise TypeError("integrity requires an IntegrityWorkflowRequest checkpoint")
        request = checkpoint
        if request.mode is not mode:
            raise ValueError(
                f"{mode.value} invocation checkpoint contains {request.mode.value}"
            )
        if request.refresh_generation and self._recovery is not None:
            try:
                resolution = resolve_binding(request.binding, self._mounted_volume_resolver)
            except OSError as error:
                raise ResumeBlocked("Reconnect the drive and check folder access, then select Resume.") from error
            if resolution.state is not VolumeResolutionState.RESOLVED:
                raise ResumeBlocked("Reconnect the original drive and check folder access, then select Resume.")
        return _IntegrityInvocation(request, self._integrity_deps)

    def _settle_canceled_integrity(
        self,
        checkpoint: object,
        disposition: Disposition,
        mode: IntegrityMode,
    ) -> OperationResult:
        self._require_open()
        if type(checkpoint) is not IntegrityWorkflowRequest:
            raise TypeError("integrity requires an IntegrityWorkflowRequest checkpoint")
        request = checkpoint
        if request.mode is not mode:
            raise ValueError(
                f"{mode.value} cancellation checkpoint contains {request.mode.value}"
            )
        return settle_canceled_integrity(request, disposition)

    def _validate_prepared_location(self, binding: LocationBinding) -> None:
        self._validate_database_roots((_binding_root(binding),))

    def _correspondence(
        self, source: ScanResult, target: ScanResult
    ) -> MappingSnapshot:
        if source.volume_id is None or target.volume_id is None:
            return MappingSnapshot.empty(source.volume_id, target.volume_id)
        if not self.ledger_path.exists():
            return MappingSnapshot.empty(source.volume_id, target.volume_id)
        source_relative = _volume_relative_path(
            source.root.path, source.volume_evidence
        )
        target_relative = _volume_relative_path(
            target.root.path, target.volume_evidence
        )
        with LedgerRepository(self.ledger_path, database=self._database()) as repository:
            found = repository.find_current_mapping(
                source.volume_id,
                source_relative,
                target.volume_id,
                target_relative,
                target_path_keys=tuple(record.rel_path_key for record in target.files),
                source_identities=frozenset(
                    record.file_identity
                    for record in source.files
                    if record.file_identity is not None
                ),
                target_identities=frozenset(
                    record.file_identity
                    for record in target.files
                    if record.file_identity is not None
                ),
            )
        return (
            MappingSnapshot.empty(source.volume_id, target.volume_id)
            if found is None
            else found.snapshot
        )

    def _open_recording(
        self, spec: RecordingSpec
    ) -> AbstractContextManager[_LedgerRunRecording]:
        return _LedgerRunRecording(self, spec, self._recording_start(str(spec.run_id)))

    def _recording_start(self, run_token: str) -> datetime:
        with self._lock:
            live = self._live_executions.get(run_token)
            if live is None:
                raise RuntimeError("execution start time was not established")
            return live.started_at

    def _validate_execution_start(
        self, request: ExecutionRequest, *, mismatch: str | None = None,
    ) -> None:
        if request.started_at is None:
            raise ValueError("execution start time was not established")
        run_token = str(request.execution_set.run_id)
        with self._lock:
            live = self._live_executions.get(run_token)
            if live is not None and live.started_at == request.started_at:
                return
        if mismatch is not None:
            raise ValueError(mismatch)
        if live is None:
            raise ValueError("resumed execution was not established by this runtime")
        raise ValueError("resumed execution start time does not match custody")

    def _claim_execution_start(
        self,
        request: ExecutionRequest,
        resumed: bool,
    ) -> None:
        if resumed:
            self._validate_execution_start(request)
            return
        started_at = request.started_at
        if started_at is None:
            raise ValueError("execution start time was not established")
        run_token = str(request.execution_set.run_id)
        with self._lock:
            if run_token in self._live_executions:
                raise ValueError("execution run token is already in use")
            self._live_executions[run_token] = _LiveExecution(started_at)

    def _release_execution_start(self, request: ExecutionRequest) -> None:
        started_at = request.started_at
        if started_at is None:
            return
        run_token = str(request.execution_set.run_id)
        with self._lock:
            live = self._live_executions.get(run_token)
            if live is not None and live.started_at == started_at:
                self._forget_execution(run_token)

    def _forget_execution(self, run_token: str) -> None:
        # Caller holds ``_lock``.
        self._live_executions.pop(run_token, None)
        self._packed_plans.finished(run_token)

    def _execution_binding(self, run_token: str) -> str | None:
        with self._lock:
            live = self._live_executions.get(run_token)
            return None if live is None else live.ledger_instance_id

    def _require_run_ledger(self, spec: RecordingSpec, *, bind: bool) -> None:
        """Refuse a ledger writer for a run whose ledger was replaced.

        Called under the writer's shared claim, which a restore needs
        exclusively, so the result holds until its last write. A plan made
        before any ledger existed carries no instance; its run's first
        recorder (``bind``) binds it to the instance read here, and every
        later writer and resume of that run is held to it.
        """

        run_token = str(spec.run_id)
        bound = self._execution_binding(run_token)
        require_planned_ledger(spec.commitment, self._ledger_instance_id, bound)
        if (
            bind
            and bound is None
            and spec.commitment is not None
            and spec.commitment.ledger_instance_id is None
        ):
            current = self._ledger_instance_id()
            with self._lock:
                live = self._live_executions.get(run_token)
                if live is not None and live.ledger_instance_id is None:
                    live.ledger_instance_id = current

    def _finish_existing_recording(
        self,
        spec: RecordingSpec,
        status: SessionState,
        recording: RecordingStatus,
    ) -> None:
        run_token = str(spec.run_id)
        self._recording_start(run_token)
        with LedgerRecorder(
            self.ledger_path,
            clock=self.clock,
            database=self._database(),
        ) as recorder:
            self._require_run_ledger(spec, bind=False)
            recorder.finish_run(
                FinishRunCommand(
                    run_token,
                    status,
                    recording,
                    self.clock.now(),
                )
            )
        with self._lock:
            self._forget_execution(run_token)

    def save_plan(self, artifact: PlanArtifact | CommittedPlan) -> None:
        with self._lock:
            self._plans[artifact.request.request_id] = artifact

    def get_plan(self, request_id: str) -> PlanArtifact | CommittedPlan:
        with self._lock:
            artifact = self._plans.get(request_id)
        if artifact is None:
            raise KeyError(request_id)
        return artifact

    def drop_plan(self, request_id: str) -> None:
        with self._lock:
            self._plans.pop(request_id, None)
            self._packed_plans.discard(request_id)

    def _save_execution_details(self, details: ExecutionDetails) -> None:
        with self._lock:
            self._execution_details[details.run_id] = details

    def _save_inventory_details(self, details: InventoryDetails) -> None:
        with self._lock:
            self._inventory_details[details.request_id] = details

    def _validate_database_locations(self, plan_value: Plan) -> None:
        self._validate_database_roots(
            (
                plan_value.source_root.path,
                plan_value.target_root.path,
            )
        )

    def _validate_database_roots(
        self, roots: tuple[str, ...]
    ) -> None:
        if self.ledger_path == self.history_path:
            raise ValueError("ledger and history databases must use distinct paths")
        managed_roots = tuple(Path(root) for root in roots)
        validate_database_path(self.ledger_path, managed_roots=managed_roots)
        validate_database_path(self.history_path, managed_roots=managed_roots)
        for path in self._recovery_paths:
            for suffix in ("", *DATABASE_FILE_SUFFIXES):
                validate_database_path(f"{path}{suffix}", managed_roots=managed_roots)
        try:
            validate_database_path(
                self.settings_path,
                managed_roots=managed_roots,
            )
        except ValueError as error:
            raise ValueError(
                "semantic settings must be outside managed roots"
            ) from error
        try:
            validate_database_path(self.presets_path, managed_roots=managed_roots)
        except ValueError as error:
            raise ValueError("presets must be outside managed roots") from error

    def _ensure_history_store(self, managed_roots: tuple[str, ...]) -> HistoryStore:
        self._validate_database_roots(managed_roots)
        with self._lock:
            self._require_open()
            if self._history_store is None:
                self._history_store = HistoryStore(
                    self.history_path,
                    clock=self.clock,
                    window_policy=self.history_window_policy,
                    retry_timeout_seconds=HISTORY_WRITER_RETRY_TIMEOUT_SECONDS,
                    managed_roots=managed_roots,
                    database=self._database(history=True),
                )
            return self._history_store

    def _require_open(self) -> None:
        if self._closed or self._closing:
            raise RuntimeError("workflow runtime is closed")


class _LedgerClaimedObserver:
    """A run's History observer, holding the ledger's shared claim until close.

    History holds only its own claim; the pair meets here, so the ledger's
    claim is released with the observer, after its final History flush.
    """

    def __init__(self, observer: HistoryObserver, claim: DatabaseClaim) -> None:
        self._observer = observer
        self._claim = claim

    def on_event(self, envelope: Envelope) -> RecordingStatus:
        return self._observer.on_event(envelope)

    def flush(self) -> None:
        self._observer.flush()

    def finalize(self, result: OperationResult) -> RecordingStatus:
        return self._observer.finalize(result)

    def close(self) -> None:
        try:
            self._observer.close()
        finally:
            self._claim.release()


class _PlanInvocation:
    def __init__(self, request: PlanRequest, deps: SyncDependencies) -> None:
        self._request = request
        self._deps = deps

    def run(self, context) -> object:
        return run_plan(self._request, context, self._deps)

    def snapshot(self) -> PlanRequest:
        return self._request


class _ExecutionInvocation:
    def __init__(
        self,
        request: ExecutionRequest,
        deps: SyncDependencies,
        *,
        resumed: bool,
        claim_start: Callable[[ExecutionRequest, bool], None],
        release_start: Callable[[ExecutionRequest], None],
    ) -> None:
        self._request = request
        self._continuation = request.continuation
        self._deps = deps
        self._resumed = resumed
        self._claim_start = claim_start
        self._release_start = release_start
        self._started = False

    def run(self, context) -> object:
        self._ensure_started()
        paused = False
        try:
            return run_execution(
                self._continuation,
                context,
                self._deps,
                continuation_sink=self._capture_continuation,
                resumed=self._resumed,
            )
        except PauseRequested:
            paused = True
            raise
        finally:
            if not paused:
                self._release_start(self._request)
                self._started = False

    def snapshot(self) -> ExecutionCheckpoint:
        self._ensure_started()
        return ExecutionCheckpoint(
            ExecutionRequest(
                self._continuation,
                self._request.started_at,
            )
        )

    def _capture_continuation(
        self,
        continuation,
    ) -> None:
        self._continuation = continuation

    def _ensure_started(self) -> None:
        if self._started:
            return
        self._claim_start(self._request, self._resumed)
        self._started = True


class _InventoryInvocation:
    def __init__(
        self,
        request: InventoryWorkflowRequest,
        deps: InventoryDependencies,
    ) -> None:
        self._request = request
        self._deps = deps

    def run(self, context) -> object:
        return run_inventory(self._request, context, self._deps)

    def snapshot(self) -> InventoryWorkflowRequest:
        return self._request


class _IntegrityInvocation:
    def __init__(
        self,
        request: IntegrityWorkflowRequest,
        deps: IntegrityDependencies,
    ) -> None:
        self._request = request
        self._deps = deps
        self._selection: IntegritySelection | None = None
        self._recording = request.recording
        self._recording_issues = request.recording_issues
        self._omitted_detail_count = request.omitted_detail_count
        self._ledger_instance_id: str | None = None

    def run(self, context) -> object:
        return run_integrity(
            self._request,
            context,
            self._deps,
            selection_sink=self._capture_selection,
            recording_sink=self._capture_recording,
            ledger_instance_sink=self._capture_ledger_instance,
        )

    def snapshot(self) -> IntegrityWorkflowRequest:
        selection_paths = self._request.selection_paths
        completed_bytes = self._request.completed_bytes
        processed_bytes = self._request.processed_bytes
        bytes_total_high_water = self._request.bytes_total_high_water
        if self._selection is not None:
            if selection_paths is None:
                selection_paths = tuple(item.display_path for item in self._selection.items)
            completed = self._selection.completed_bytes
            completed_bytes = tuple(
                (item.item_id, completed[item.item_id])
                for item in self._selection.items
                if item.item_id in completed
            )
            processed_bytes = self._selection.processed_bytes
            bytes_total_high_water = self._selection.bytes_total_high_water
        return replace(
            self._request,
            selection_paths=selection_paths,
            selection_item_ids=(
                self._request.selection_item_ids
                if self._selection is None
                else tuple(
                    item.item_id for item in self._selection.items
                )
            ),
            completed_bytes=completed_bytes,
            processed_bytes=processed_bytes,
            bytes_total_high_water=bytes_total_high_water,
            recording=self._recording,
            recording_issues=self._recording_issues,
            omitted_detail_count=self._omitted_detail_count,
            refresh_generation=require_safe_int(
                self._request.refresh_generation + 1,
                "inventory refresh generation",
            ),
            # The first recorder binds the check even if the scan paused before selection.
            ledger_instance_id=self._ledger_instance_id or self._request.ledger_instance_id,
        )

    def _capture_selection(self, selection: IntegritySelection) -> None:
        self._selection = selection

    def _capture_ledger_instance(self, instance_id: str) -> None:
        self._ledger_instance_id = instance_id

    def _capture_recording(
        self,
        recording: RecordingStatus,
        recording_issues: tuple[TaskRecordingIssue, ...],
        omitted_detail_count: int,
    ) -> None:
        if recording is RecordingStatus.DEGRADED:
            self._recording = RecordingStatus.DEGRADED
        self._recording_issues = recording_issues
        self._omitted_detail_count = omitted_detail_count


class _LedgerRunRecording:
    def __init__(
        self,
        runtime: LocalWorkflowRuntime,
        spec: RecordingSpec,
        started_at: datetime,
    ) -> None:
        self._runtime = runtime
        self._spec = spec
        self._owner = LedgerRecorder(
            runtime.ledger_path,
            clock=runtime.clock,
            database=runtime._database(),
            managed_roots=(
                spec.plan.source_root.path,
                spec.plan.target_root.path,
            ),
        )
        try:
            # The recorder now holds the ledger's shared claim.
            runtime._require_run_ledger(spec, bind=True)
            self.recorder = self._begin(started_at)
        except BaseException:
            self._owner.close()
            raise

    def _begin(self, started_at: datetime) -> SyncRunRecorder:
        plan_value = self._spec.plan
        if (
            plan_value.source_volume_id is None
            or plan_value.target_volume_id is None
            or plan_value.source_volume_evidence is None
            or plan_value.target_volume_evidence is None
            or self._spec.commitment is None
        ):
            raise ValueError("executable plan lacks volume or commitment evidence")
        now = self._runtime.clock.now()
        host_id = self._owner.ensure_host(
            HostCommand(self._runtime.host_key, self._runtime.host_name, now)
        )
        source_volume = self._owner.observe_volume(
            VolumeCommand(
                plan_value.source_volume_id,
                plan_value.source_volume_evidence,
                now,
            )
        )
        target_volume = self._owner.observe_volume(
            VolumeCommand(
                plan_value.target_volume_id,
                plan_value.target_volume_evidence,
                now,
            )
        )
        source_location = self._owner.ensure_location(
            LocationCommand(
                source_volume,
                _volume_relative_path(
                    plan_value.source_root.path,
                    plan_value.source_volume_evidence,
                ),
                now,
            )
        )
        target_location = self._owner.ensure_location(
            LocationCommand(
                target_volume,
                _volume_relative_path(
                    plan_value.target_root.path,
                    plan_value.target_volume_evidence,
                ),
                now,
            )
        )
        mapping_id = self._owner.ensure_mapping(
            MappingCommand(source_location, target_location, now)
        )
        return self._owner.begin_sync_run(
            SyncRunCommand(
                run_token=str(self._spec.run_id),
                host_id=host_id,
                mapping_id=mapping_id,
                source_location_id=source_location,
                target_location_id=target_location,
                plan=plan_value,
                selection=self._spec.selection,
                selection_digest=self._spec.commitment.selection_digest,
                started_at=started_at,
            )
        )

    def finish(
        self, status: SessionState, recording: RecordingStatus
    ) -> None:
        self.recorder.finish(
            FinishRunCommand(
                str(self._spec.run_id),
                status,
                recording,
                self._runtime.clock.now(),
            )
        )
        with self._runtime._lock:
            self._runtime._forget_execution(str(self._spec.run_id))

    def __enter__(self) -> _LedgerRunRecording:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self._owner.close()


def _ledger_membership(value: HistoryRunSummary, lineage: LedgerLineage | None) -> str:
    """The ancestor-chain read rule: whether a run belongs to the current ledger.

    A run belongs if it was recorded against this ledger's instance, or against
    an ancestor a backup was cut from and started before that cut. Times are
    wall-clock UTC; a run that never started is judged by its creation. A
    restore or reset with no instance found no ledger it could identify, so it belongs
    to none, whatever ledger there is now.
    """

    instance_id = value.ledger_instance_id
    if instance_id is None and value.activity_kind in (RESTORE_KIND, RESET_KIND, PRUNE_KIND):
        return "unrecorded"
    if lineage is None:
        return "unknown"
    if instance_id is None:
        return "earlier"
    if instance_id == lineage.instance_id:
        return "current"
    at = value.created_at if value.started_at is None else value.started_at
    if any(cut.instance_id == instance_id and at < cut.cut_at for cut in lineage.cuts):
        return "current"
    return "earlier"


# The ledger snapshot a History read judges membership in: its lineage, the
# page's location subjects it holds, and paths recorded for missing locations.
_HistoryLedger = tuple[
    LedgerLineage,
    Mapping[int, LocationSnapshot | None],
    Mapping[int, HistoryForgetRun],
]


def _forget_runs(
    history: HistoryRepository, lineage: LedgerLineage, location_ids: tuple[int, ...],
) -> Mapping[int, HistoryForgetRun]:
    """Prefer a completed forget for display, otherwise the latest unfinished one."""

    if not location_ids:
        return {}
    try:
        runs = history.location_forget_runs(location_ids)
    except (sqlite3.Error, OSError, ValueError):
        return {}
    found: dict[int, HistoryForgetRun] = {}
    for run in runs:
        if _ledger_membership(run, lineage) != "current":
            continue
        location_id = int(run.subject_id)
        if run.finalized:
            if run.state == SessionState.COMPLETED.value:
                found[location_id] = run
        elif location_id not in found or not found[location_id].finalized:
            found[location_id] = run
    return found


def _recorded_path(source_context: str | None) -> str | None:
    """The location's path as a purge or forget run recorded it, or None."""

    if source_context is None:
        return None
    try:
        return require_utf16_path(source_context, "recorded location text")
    except (TypeError, ValueError):
        return None


_UNFINISHED = "History has no recorded end for this {}"


def _unfinished_run(value: HistoryRunSummary) -> UnfinishedRunView | None:
    """Restore and reset start recording after the operation is confirmed."""

    if value.finalized or value.activity_kind not in (ADOPTION_KIND, PURGE_KIND, FORGET_KIND, RESTORE_KIND, RESET_KIND):
        return None
    ended = _UNFINISHED.format(value.activity_kind)
    if value.activity_kind == ADOPTION_KIND:
        return UnfinishedRunView("unknown", f"{ended}. The number of checksums adopted is unknown.")
    if value.activity_kind in (RESTORE_KIND, RESET_KIND):
        outcome = "restored" if value.activity_kind == RESTORE_KIND else "reset"
        return UnfinishedRunView(
            outcome,
            f"{ended}. The database had already been {outcome}: a {value.activity_kind} is recorded "
            "only after it is confirmed.",
        )
    what = "its rows" if value.activity_kind == PURGE_KIND else "the location"
    return UnfinishedRunView("unknown", f"{ended}, so whether it removed {what} is not known.")


def _subject_location_id(value: HistoryRunSummary) -> int | None:
    """A location subject's ledger id; never the volume-key-and-path form."""

    subject = value.subject_id
    if value.subject_kind != "location" or subject is None:
        return None
    # Bound the text before int(): History holds any subject text.
    if not (subject.isascii() and subject.isdecimal() and len(subject) <= 19):
        return None
    if subject != str(int(subject)):
        return None
    location_id = int(subject)
    return location_id if 0 < location_id <= MAX_SIGNED_64 else None


def _recorded_location_text(subject: str) -> str | None:
    """A volume-key subject's root-relative path and volume serial, as text.

    Read from the subject alone, with no ledger or filesystem access; None
    when it does not decode or the text would pass the UTF-16 path bound.
    """

    recorded = _recorded_location_subject(subject)
    if recorded is None:
        return None
    volume, relative = recorded
    text = (f"{relative} on volume {volume.serial}" if relative
            else f"the root of volume {volume.serial}")
    try:
        return require_utf16_path(text, "recorded location text")
    except ValueError:
        return None


def _history_location(
    value: HistoryRunSummary, ledger: _HistoryLedger | None, membership: str,
) -> HistoryLocationView | None:
    """Where a location subject was last mounted, only from the run's own ledger.

    A purge or forget shows the path it recorded, and a subject recorded as a
    volume key and path, not a ledger id, that recorded place, each whatever
    the ledger holds now. Display only, never authority: the
    lookup resolves nothing on disk, and an operation on the location admits
    it afresh.
    """

    if value.subject_kind != "location" or value.subject_id is None:
        return None
    location_id = _subject_location_id(value)
    if location_id is None:
        text = _recorded_location_text(value.subject_id)
        if text is None:
            return HistoryLocationView("unavailable", None, None, "no-id")
        return HistoryLocationView("recorded", None, text, None)
    shown = str(location_id)
    if value.activity_kind in (PURGE_KIND, FORGET_KIND):
        text = _recorded_path(value.source_context)
        if text is not None:
            return HistoryLocationView("recorded", shown, text, None)
    if ledger is None:
        return HistoryLocationView("unavailable", shown, None, "ledger-unavailable")
    if membership != "current":
        return HistoryLocationView("unavailable", shown, None, "earlier-ledger")
    if location_id not in ledger[1]:
        forget = ledger[2].get(location_id)
        if forget is not None:
            return HistoryLocationView(
                "forgotten", shown, _recorded_path(forget.source_context), None,
            )
        return HistoryLocationView("unavailable", shown, None, "not-in-ledger")
    location = ledger[1][location_id]
    if location is None:
        # Its ledger row does not decode; the run's membership still stands.
        return HistoryLocationView("unavailable", shown, None, "location-unreadable")
    if location.mount_hint is None:
        return HistoryLocationView("unavailable", shown, None, "no-path")
    return HistoryLocationView(
        "resolved",
        shown,
        _join_volume_root(location.mount_hint, location.volume_relative_path),
        None,
    )


def _history_summary_view(
    value: HistoryRunSummary, ledger: _HistoryLedger | None,
) -> HistoryRunSummaryView:
    lineage = None if ledger is None else ledger[0]
    membership = _ledger_membership(value, lineage)
    terminal_values = (
        value.ended_at,
        value.filesystem_status,
        value.recording,
        value.audit,
        value.disposition,
        value.canceled,
        value.bytes_done,
        value.bytes_total,
        value.recording_degraded_items,
        value.omitted_detail_count,
    )
    if value.finalized and any(item is None for item in terminal_values):
        raise ValueError("finalized history has incomplete terminal fields")
    if not value.finalized and any(item is not None for item in terminal_values):
        raise ValueError("incomplete history exposes terminal fields")
    phases = tuple(snapshot.phase for snapshot in value.phases)
    integrity, terminal_headline = classify_result_facts(
        _history_classification_facts(value, phases)
    )
    headline = (
        terminal_headline.value
        if value.finalized
        else "incomplete"
    )
    return HistoryRunSummaryView(
        run_token=value.run_token,
        session_id=value.session_id,
        activity_kind=value.activity_kind,
        subject_kind=value.subject_kind,
        subject_id=value.subject_id,
        source_context=value.source_context,
        target_context=value.target_context,
        created_at=value.created_at,
        started_at=value.started_at,
        ended_at=value.ended_at,
        completion_status="finalized" if value.finalized else "incomplete",
        current_state=value.current_state.value,
        current_phase=value.current_phase,
        last_committed_seq=value.last_committed_seq,
        item_count=value.item_count,
        held_item_count=value.held_item_count,
        removed_item_count=value.removed_item_count,
        prune_stage=value.prune_stage,
        pruned_at=value.pruned_at,
        duplicate_item_count=value.duplicate_item_count,
        rejected_event_count=value.rejected_event_count,
        last_committed_at=value.last_committed_at,
        filesystem_status=(
            None
            if value.filesystem_status is None
            else value.filesystem_status.value
        ),
        recording_status=(
            None if value.recording is None else value.recording.value
        ),
        audit_status=None if value.audit is None else value.audit.value,
        disposition=value.disposition,
        canceled=value.canceled,
        integrity_status=integrity,
        headline=headline,
        bytes_done=(
            None
            if value.bytes_done is None
            else scalar_64_to_text(value.bytes_done, "history bytes_done")
        ),
        bytes_total=(
            None
            if value.bytes_total is None
            else scalar_64_to_text(value.bytes_total, "history bytes_total")
        ),
        recording_degraded_items=value.recording_degraded_items,
        recording_issues=tuple(
            RecordingIssueView(issue.reason.value, issue.detail)
            for issue in value.recording_issues
        ),
        omitted_detail_count=value.omitted_detail_count,
        review_refusal=(
            None
            if value.review_fact_limit is None
            else ReviewFactLimitView(
                reason=value.review_fact_limit.reason,
                tree_kind=value.review_fact_limit.tree_kind.value,
                population=value.review_fact_limit.population.value,
                axis=value.review_fact_limit.axis.value,
                row_limit=value.review_fact_limit.row_limit,
                byte_limit=(
                    None
                    if value.review_fact_limit.byte_limit is None
                    else scalar_64_to_text(
                        value.review_fact_limit.byte_limit,
                        "history review byte_limit",
                    )
                ),
            )
        ),
        succeeded_count=value.succeeded_count,
        skipped_count=value.skipped_count,
        failed_count=value.failed_count,
        canceled_count=value.canceled_count,
        deferred_count=value.deferred_count,
        blocked_count=value.blocked_count,
        phases=tuple(phase_result_view(phase) for phase in phases),
        error=None
        if value.error_type is None
        else f"{value.error_type}: {value.error_message or ''}".rstrip(),
        ledger_membership=membership,
        history_holds=_history_holds(value),
        subject_location=_history_location(value, ledger, membership),
        unfinished=_unfinished_run(value),
        note=value.note,
        earlier_related_run=value.earlier_related_run,
        later_related_run=value.later_related_run,
    )


def _history_holds(value: HistoryRunSummary) -> str:
    """Audit completeness before pruning, shared by summaries and run scope.

    "whole" only for a finalized run with a healthy audit. A finalized run
    whose audit degraded holds a "prefix": rejected receipts and a lost tail
    hold items History does not have. A run History has not finalized is
    "unfinished", which never says it was interrupted (HISTORY.md).
    """

    if not value.finalized:
        return "unfinished"
    return "whole" if value.audit is RecordingStatus.OK else "prefix"


def _history_item_page_view(value: HistoryItemPage) -> HistoryItemPageView:
    return HistoryItemPageView(
        run_token=value.run_token,
        through_order=value.through_order,
        removed_item_count=value.removed_item_count,
        next_after_order=value.next_after_order,
        has_more=value.has_more,
        items=tuple(
            HistoryItemView(
                item_order=snapshot.item_order,
                event_seq=snapshot.event_seq,
                item=result_item_view(snapshot.item),
            )
            for snapshot in value.items
        ),
    )


def _history_event_page_view(value: HistoryEventPage) -> HistoryEventPageView:
    return HistoryEventPageView(
        run_token=value.run_token,
        through_seq=value.through_seq,
        next_after_seq=value.next_after_seq,
        has_more=value.has_more,
        events=tuple(
            HistoryEventView(
                session_id=value.session_id,
                sequence=snapshot.event_seq,
                at=snapshot.event_at.isoformat(),
                schema_version=snapshot.schema_version,
                body_type=snapshot.body_type,
                disposition=snapshot.disposition.value,
                body=(
                    None
                    if snapshot.envelope is None
                    else session_event_view(snapshot.envelope).body
                ),
                payload_hash=snapshot.payload_hash.hex(),
                receipt_hash=snapshot.receipt_hash.hex(),
                duplicate_of_seq=snapshot.duplicate_of_seq,
                rejection_reason=snapshot.rejection_reason,
            )
            for snapshot in value.events
        ),
    )


def _history_classification_facts(
    value: HistoryRunSummary, phases: tuple[PhaseResult, ...]
) -> ResultClassificationFacts:
    aggregate = value.classification
    verify_phase = next(
        (phase for phase in phases if phase.phase == IntegrityMode.VERIFY.value),
        None,
    )
    return ResultClassificationFacts(
        filesystem=(
            value.current_state.value
            if value.filesystem_status is None
            else value.filesystem_status.value
        ),
        recording=(
            RecordingStatus.OK.value
            if value.recording is None
            else value.recording.value
        ),
        audit=(
            RecordingStatus.OK.value
            if value.audit is None
            else value.audit.value
        ),
        canceled=bool(value.canceled),
        operation_results=aggregate.operation_results,
        selected_operation_count=aggregate.selected_operation_count,
        selected_other_operation_count=(
            aggregate.selected_other_operation_count
        ),
        integrity_results=aggregate.integrity_results,
        verify_phase_status=(
            None if verify_phase is None else verify_phase.status.value
        ),
        verify_phase_baseline=aggregate.verify_phase_baseline,
    )


def _semantic_settings_view(
    value: SemanticSettings,
) -> SemanticSettingsView:
    return _sync_options_view(value.to_sync_options())


def _saved_settings(value: SemanticSettings) -> SavedSettingsView:
    return SavedSettingsView(setup_defaults_view(value), value.all_details_days, value.changes_days, value.auto_prune)


def _settings_patch_keeps(current: SemanticSettings, patch: SemanticSettingsPatch) -> bool:
    """Whether every value ``patch`` sets equals ``current``'s, so committing changes nothing."""

    for field in fields(patch):
        value = getattr(patch, field.name)
        if value is None:
            continue
        held = (
            current.preservation
            if field.name in ("preserve_created", "preserve_acl")
            else current
        )
        if getattr(held, field.name) != value:
            return False
    return True


def _sync_options_view(value: SyncOptions) -> SemanticSettingsView:
    return SemanticSettingsView(
        filters=value.filters.patterns,
        deletion_policy=value.deletion_policy.value,
        trash_on_update=value.trash_on_update,
        preservation=PreservationSettingsView(
            preserve_ads=value.preservation.preserve_ads,
            preserve_created=value.preservation.preserve_created,
            preserve_acl=value.preservation.preserve_acl,
        ),
        propagate_source_casing=value.propagate_source_casing,
    )


def _semantic_settings_patch(
    value: SemanticSettingsPatchView,
) -> SemanticSettingsPatch:
    preservation = value.preservation
    return SemanticSettingsPatch(
        filters=(
            None if value.filters is None else FilterSet(value.filters)
        ),
        deletion_policy=(
            None
            if value.deletion_policy is None
            else DeletionPolicy(value.deletion_policy)
        ),
        trash_on_update=value.trash_on_update,
        preservation=(
            None
            if preservation is None
            else PreservationPolicy(
                preserve_ads=preservation.preserve_ads,
                preserve_created=preservation.preserve_created,
                preserve_acl=preservation.preserve_acl,
            )
        ),
        propagate_source_casing=value.propagate_source_casing,
        verify_after_execute=value.verify_after_execute,
        preserve_created=value.preserve_created,
        preserve_acl=value.preserve_acl,
    )


def _preset_location(result: LocationCandidateResult) -> PresetLocation:
    """Keep only a fresh admission's volume identity and relative path."""

    binding = result.binding
    assert binding is not None
    return PresetLocation(
        VolumeId(binding.volume_id.serial, binding.volume_id.fs_type),
        binding.volume_relative_path,
    )


def _volume_relative_path(path: str, evidence: VolumeEvidence | None) -> str:
    mount = None if evidence is None else evidence.device_id
    if not mount:
        mount = Path(path).anchor
    if not mount:
        raise ValueError("volume mount evidence is unavailable")
    relative = os.path.relpath(path, mount)
    if relative == ".":
        return ""
    if relative == ".." or relative.startswith(".." + os.sep):
        raise ValueError("managed root is outside its observed volume mount")
    return relative.replace(os.sep, "\\")


def _volume_resource_key(volume: VolumeId) -> str:
    return f"{volume.serial}:{volume.fs_type}"


def _location_filter(query: str) -> Callable[[LocationSnapshot, str | None], bool] | None:
    folded = query.casefold()
    field, colon, rest = folded.partition(":")
    if colon and field in ("path", "volume", "vol"):
        needle = rest.lstrip()
    else:
        field, needle = "", folded
    if not needle:
        return None

    def matches(location: LocationSnapshot, label: str | None) -> bool:
        if field != "path":
            serial = location.volume_id.serial
            identity = f"{label} {serial}" if label else serial
            if needle in identity.casefold():
                return True
        if field in ("volume", "vol"):
            return False
        path = location.volume_relative_path
        if location.mount_hint is not None:
            path = _join_volume_root(location.mount_hint, path)
        return needle in path.casefold()

    return matches


def _forget_location_text(location: LocationSnapshot) -> str:
    """A location's path as the user knows it: where it was last mounted, or on which volume."""

    if location.mount_hint is not None:
        return _join_volume_root(location.mount_hint, location.volume_relative_path)
    return unmounted_location_text(location.volume_relative_path, location.volume_id.serial)


def _plan_uses_location(
    artifact: PlanArtifact, location_id: int, volume_id: VolumeId, path_key: str,
) -> bool:
    """Whether a retained plan's source or target is this ledger location.

    Its roots resolve as its execution would record them (volume and
    root-relative path key), and a request binding may name the id itself.
    """

    plan_value = artifact.plan
    for root, volume, evidence in (
        (plan_value.source_root, plan_value.source_volume_id, plan_value.source_volume_evidence),
        (plan_value.target_root, plan_value.target_volume_id, plan_value.target_volume_evidence),
    ):
        if volume != volume_id or evidence is None:
            continue
        try:
            relative = validate_relative_path(
                _volume_relative_path(root.path, evidence), allow_root=True,
            )
        except (TypeError, ValueError):
            continue
        if fold_validated_path(relative) == path_key:
            return True
    return _request_binds_location(artifact.request, location_id, volume_id, path_key) is True


def _forget_tasks_text(
    tasks: tuple[ForgetTaskReference, ...], location_id: int, kind: str = FORGET_KIND,
) -> str:
    named = sum(1 for task in tasks if task.task_id is not None)
    if named == len(tasks):
        return (
            f"{named} open task(s) in this window use location {location_id}. "
            f"Close them, then {kind} again."
        )
    others = len(tasks) - named
    tasks_text = f"{named} open task(s) and " if named else ""
    return (
        f"{tasks_text}{others} other plan(s) or scan(s) in this window may use "
        f"location {location_id}. Let them finish, close or discard them, then "
        f"{kind} again."
    )


def _purge_paired_warning(source_paired_rows: int) -> str | None:
    """What purging rows that are still a pair's source side may do to a later sync.

    Says only what the ledger holds and what losing it can cost: whether the
    target files exist now, and whether a sync first would keep a move, the
    ledger cannot know.
    """

    if not source_paired_rows:
        return None
    have = "has" if source_paired_rows == 1 else "have"
    return (
        f"{source_paired_rows:,} of these rows still {have} recorded file correspondence as the "
        "source side of a sync, and purging removes it. NamiSync uses it to recognize "
        "renames: without it, a later sync may copy a renamed file under its new name "
        "instead of moving the old target file."
    )


def _request_binds_location(
    request: PlanRequest, location_id: int, volume_id: VolumeId, path_key: str,
) -> bool | None:
    """Whether a plan request's reviewed bindings name this ledger location.

    None when the request has no binding: its roots are only resolved when
    it plans.
    """

    bindings = (request.source_binding, request.target_binding)
    if all(binding is None for binding in bindings):
        return None
    for binding in bindings:
        if binding is None:
            continue
        if binding.location_id == location_id or (
            binding.volume_id == volume_id
            and fold_validated_path(binding.volume_relative_path) == path_key
        ):
            return True
    return False


@dataclass(frozen=True, slots=True)
class _HistoryProblem:
    """Why History cannot record, and what would let it."""

    text: str
    remedy: HistoryRemedy


_HISTORY_WAIT = HistoryRemedy(HistoryRemedyKind.WAIT)
_HISTORY_CHECK = HistoryRemedy(HistoryRemedyKind.CHECK)
_HISTORY_BUSY = _HistoryProblem("other work is changing History", _HISTORY_WAIT)
_HISTORY_MAINTAINED = _HistoryProblem("database maintenance holds History", _HISTORY_WAIT)
_ERROR_SHARING_VIOLATION = 32


def _holds_sqlite_lock(error: BaseException | None) -> bool:
    """Whether History failed to open or to record because of another program's SQLite lock.

    SQLite reports busy or locked, and the writer raises ``RecordingBusyError``
    once its wait ends.
    """

    while error is not None:
        if isinstance(error, RecordingBusyError) or is_sqlite_busy(error):
            return True
        error = error.__cause__
    return False


def _history_access_problem(error: OSError, path: Path) -> _HistoryProblem:
    """An access Windows denied, on the file or folder the error names, else ``path``."""

    denied = path if error.filename is None else Path(
        from_extended_length_path(str(error.filename))
    )
    if same_place(denied, path.parent):
        return _HistoryProblem(
            f"NamiSync cannot create files in History's folder ({type(error).__name__})",
            HistoryRemedy(HistoryRemedyKind.ALLOW_FOLDER),
        )
    return _history_file_problem(error, denied)


def _history_file_problem(error: OSError, denied: Path) -> _HistoryProblem:
    if denied.is_dir():
        return _HistoryProblem(
            f"A folder is in the way of History's file {denied.name}",
            HistoryRemedy(HistoryRemedyKind.FILE_REQUIRED, denied.name),
        )
    if getattr(error, "winerror", None) == _ERROR_SHARING_VIOLATION:
        return _HistoryProblem(
            f"another program holds History's file {denied.name}",
            HistoryRemedy(HistoryRemedyKind.RELEASE_FILE, denied.name),
        )
    return _HistoryProblem(
        f"NamiSync cannot write to History's file {denied.name} ({type(error).__name__})",
        HistoryRemedy(HistoryRemedyKind.ALLOW_FILE, denied.name),
    )


def _history_write_problem(error: Exception) -> _HistoryProblem:
    """Why a write to a History that looked able to record failed."""

    if _holds_sqlite_lock(error):
        return _HISTORY_BUSY
    return _HistoryProblem(
        f"History could not record ({type(error).__name__})",
        HistoryRemedy(HistoryRemedyKind.FREE),
    )


class _MaintenanceRecording:
    """A maintenance History run, advisory: it never fails or undoes the work.

    Opened before a forget's or purge's ledger transaction, and after a
    restore or reset is confirmed, under History's own shared claim (the observer's),
    with its running state flushed so an unfinished run is durable;
    ``ledger_instance`` gives the ledger the run is stamped with.
    ``state`` is "partial" from then until its end is recorded
    ("recorded"), and stays "not-recorded" if History could hold none of it.
    A History already known unable to record is not opened for writing, so a
    missing one stays missing and another file there is left as it is.
    """

    def __init__(
        self,
        runtime: LocalWorkflowRuntime,
        kind: str,
        subject_kind: str,
        subject_id: str,
        source_context: str,
        target_context: str | None = None,
        *,
        ledger_instance: Callable[[], str | None],
    ) -> None:
        self.state = "not-recorded"
        self.run_token: str | None = None
        self.problem: str | None = None
        self.remedy: HistoryRemedy | None = None
        self._observer: HistoryObserver | None = None
        known = runtime._history_recording_problem()
        if known is not None:
            self.problem, self.remedy = known.text, known.remedy
            return
        run_token = uuid4().hex
        session_id = SessionId(uuid4().hex)
        try:
            # No dispatcher session runs these: the record only frames the
            # History run, and its checkpoint (the subject) is never stored.
            record = SessionRecord(
                session_id, kind, SessionState.PENDING, (), subject_id, False, 1,
                runtime.clock.now(),
            )
            observer = runtime._ensure_history_store(()).observer(
                record,
                HistoryContext(
                    run_token,
                    runtime.host_key,
                    activity_kind=kind,
                    subject_kind=subject_kind,
                    subject_id=subject_id,
                    source_context=source_context,
                    target_context=target_context,
                    ledger_instance_id=ledger_instance(),
                ),
            )
        except Exception as error:
            self._failed(error)
            return
        self._observer = observer
        try:
            observer.on_event(Envelope(
                session_id, 1, runtime.clock.now(), CORE_EVENT_SCHEMA_VERSION,
                StateChanged(SessionState.RUNNING),
            ))
            observer.flush()
        except Exception as error:
            self._failed(error)
            self.close()
            return
        self.run_token = run_token
        self.state = "partial"

    def end(self, result: OperationResult) -> None:
        if self._observer is None:
            return
        try:
            self._observer.finalize(result)
        except Exception as error:
            self._failed(error)
        else:
            self.state = "recorded"
        finally:
            self.close()

    def result(self) -> MaintenanceRecord:
        return MaintenanceRecord(self.state, self.run_token, self.problem, self.remedy)

    def _failed(self, error: Exception) -> None:
        known = _history_write_problem(error)
        self.problem, self.remedy = known.text, known.remedy

    def close(self) -> None:
        """Release History; a run not ended stays without a recorded end."""

        observer, self._observer = self._observer, None
        if observer is None:
            return
        try:
            observer.close()
        except Exception:
            # The claim is released, and what History holds was settled before:
            # its end committed, or ``problem`` already says why it did not.
            pass


def _binding_root(binding: LocationBinding) -> str:
    if not binding.volume_relative_path:
        return binding.selected_mount
    return os.path.join(
        binding.selected_mount,
        *binding.volume_relative_path.split("\\"),
    )


def _location_subject_id(binding: LocationBinding) -> str:
    if binding.location_id is not None:
        return str(binding.location_id)
    relative = binding.volume_relative_path or "."
    return f"{_volume_resource_key(binding.volume_id)}:{relative}"


def _recorded_location_subject(subject: str) -> tuple[VolumeId, str] | None:
    """Decode ``_location_subject_id``'s volume-key form; None for other text.

    A relative path holds no colon, so the last one ends the volume key; a
    key whose serial or filesystem type held one is ambiguous and refused.
    Only what that encoder can write decodes: its volume and canonical path.
    """

    key, separator, relative = subject.rpartition(":")
    if not separator or key.count(":") != 1:
        return None
    serial, _, fs_type = key.partition(":")
    try:
        volume = VolumeId(serial, fs_type)
        if relative == ".":
            return volume, ""
        if validate_relative_path(relative) != relative:
            return None
    except (TypeError, ValueError):
        return None
    return volume, relative


def _volume_text(volume: VolumeId | None) -> str:
    return "unavailable" if volume is None else _volume_resource_key(volume)


def _warning_text(
    side: str, code: str, path: str | None, detail: str
) -> str:
    subject = side if path is None else f"{side}:{path}"
    return f"{subject}: {code}" + (f" ({detail})" if detail else "")


def _require_utc(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    if value.utcoffset() != timezone.utc.utcoffset(value):
        raise ValueError(f"{field_name} must be UTC")
