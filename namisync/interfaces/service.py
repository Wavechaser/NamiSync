"""Shared process-local facade for NamiSync interface adapters."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timezone
from dataclasses import asdict, astuple, dataclass, replace
from hashlib import sha256
from json import dumps
import logging
from pathlib import Path
from threading import Lock, Thread
from types import MappingProxyType
from typing import Callable, Iterator, Mapping, Never
from uuid import uuid4

from namisync.dispatcher import (
    AdmissionAttachment,
    AdmissionClosed,
    Dispatcher,
    EventStream,
    ExitSummary as DesktopExit,
    PreparedSession,
    retire_exception_graph,
    SessionAdmissionRefused,
    SessionCleanupPending,
    SessionNotFound,
    WorkflowRegistration,
)
from namisync.workflows import (
    unmounted_location_text,
    RecoveryBrowse,
    RecoveryFolder as _AdmittedFolder,
    RecoveryRefused,
    RecoveryUncertain,
    BASELINE_KIND,
    CommitMismatch,
    CommitToken,
    CommitTokenError,
    CommitTokenMismatch,
    CommittedPlan,
    DatabaseAdmissionError,
    DatabasePairContract,
    EXECUTION_KIND,
    DeletionPolicy,
    FilterSet,
    ExecutionEvidenceSubject,
    ExecutionEvidenceWindow,
    HistoryEventPageView,
    HistoryItemPageView,
    HistoryNoteSaveView,
    HistoryRunPageView,
    HistoryRunSummaryView,
    HISTORY_ACTIVITY_KINDS,
    COMPARISON_KIND, STORAGE_KIND, StorageRequest, StorageSnapshot, AdoptionRefusal, AdoptionResult, AdoptionReview, ComparisonRequest, ComparisonSnapshot,
    INVENTORY_KIND,
    PLAN_KIND,
    PreservationPolicy,
    REBASELINE_KIND,
    VERIFY_KIND,
    InventoryRequest,
    InventoryDetails,
    InventoryProjection,
    ShellPath,
    InventoryPublication,
    build_inventory_projection,
    LocationCandidate,
    LocationCandidateResult,
    LocationCandidateState,
    RememberedLocationReplaced,
    validate_location_candidate_pair,
    LocationBinding,
    ForgetRefusal,
    ForgetRefused,
    ForgetResultView,
    ForgetReviewView,
    ForgetTaskReference,
    LedgerLocationPageView,
    LocalWorkflowRuntime,
    LocationCountsView,
    MissingRowScope,
    MissingVisibilityCounts,
    PathValidationError,
    RememberedLocations,
    RetainedExecutionBinding,
    RetainedExecutionItemWindow,
    RetainedExecutionSummary,
    ExecutionRefusalView,
    RetainedIntegrityItemWindow,
    RetainedInventoryIntegrity,
    SyncOptions,
    RememberedLocationGone,
    VolumeId,
    VolumeResolutionRequired,
    VolumeResolutionState,
    default_database_paths,
    validate_database_spelling,
    integrity_request,
    parse_commit_token,
    PlanOptionOverrides,
    PlanReadiness,
    PurgeRefused,
    PurgeResultView,
    PurgeReviewView,
    RunScope,
    RunScopeRefusal,
    SELECTION_KINDS,
    SelectionRequest,
    SelectionRequestError,
    is_operation_id,
)
from namisync.workflows.database_maintenance import (
    DatabaseLeftoverListing,
    DatabasePairBackup,
    DatabasePairCheck,
    DatabasePairReset,
    DatabasePairRestore,
    ResetReview,
    RestoreReview,
)
from namisync.workflows.database_pair import DatabaseFacts
from namisync.workflows.disk_scheduling import DiskSchedulingReader
from namisync.workflows.presets import (
    PresetApplicationView,
    PresetChangeView,
    PresetProbeView,
    PresetsView,
)
from namisync.workflows.node_tree import (
    NodeTree,
    NodeTreeKind,
    NodeTreeMember,
    build_node_tree,
)
from namisync.workflows.runtime import (
    HISTORY_WRITER_RETRY_TIMEOUT_SECONDS,
    InventoryChecksums,
    PruneRefused,
    PruneResult,
    prune_removals,
    PruneReview,
    build_plan_node_tree,
    execution_selection_digest_hex,
)
from namisync.workflows import PlanProjection, build_plan_projection
from namisync.workflows.selection import (
    ExecutionSelection,
    apply_selection_mutation,
    derive_execution_selection,
    require_derived_execution_selection,
)
from namisync.workflows.views import (
    InventoryRowPageView,
    InventoryRowView,
    OperationResultView,
    PreservationSettingsView,
    SemanticSettingsPatchView,
    SemanticSettingsView,
    SavedSettingsView,
    SettingsSaveView,
    SetupOptionsView,
    SessionEventView,
    SessionRecordView,
    inventory_row_view,
    inventory_current_detail,
    result_item_to_dict,
    session_event_view,
    session_record_view,
    terminal_result_event_data,
)

from namisync.interfaces.database_guidance import DesktopGuidance
from namisync.interfaces.session_observer import (
    SessionObserver,
    SessionSink,
    SessionUpdate,
)
from namisync.interfaces.task_recovery import TaskRecovery
from namisync.interfaces.task_lifecycle import (
    LifecycleAssociationError,
    LifecycleMaintenanceTimeoutError,
    LifecycleReceiptConflictError,
    LifecycleTaskCapacityError,
    LifecycleTaskSlotReservedError,
    LifecycleTaskStartPendingError,
    PlanToken,
    StartReceipt,
    TaskLifecycle,
    TaskStartClaim,
)
from namisync.interfaces.task_port import (
    RestoredTask,
    released_run_facts,
    _PlanSelectionSummary,
    TaskCloseView,
    TaskCloseSaveRefused,
    TaskDeliveryFactory,
    TaskDeliverySink,
    TaskIntentConflictError,
    PlanAgainReadinessView,
    TaskSessionReleaseView,
    TaskDetach,
    TaskShellDeliveryFactory,
    TaskShellView,
    TaskStartView,
    TaskSetupDraftView,
    TaskSetupLocationView,
    TaskSetupView,
    BROWSE_KINDS, TaskStartOutcome,
    TaskTerminalDelivery,
    TaskCapacityError,
    TaskSlotReservedError,
    TaskUnavailableError,
    TaskAdmissionBusyError,
    TaskMaintenancePendingError,
    LedgerRestoredError,
    LedgerRestoringError,
)


FINALIZATION_TIMEOUT_MARGIN_SECONDS = 1.0
# Keep one contended history retry inside the audit cutoff, and shutdown long
# enough for a late pump claim to consume both bounds in sequence. A pump queued
# behind other sessions' commits can outlast both; close then reports incomplete.
AUDIT_FINALIZATION_TIMEOUT_SECONDS = (
    HISTORY_WRITER_RETRY_TIMEOUT_SECONDS + FINALIZATION_TIMEOUT_MARGIN_SECONDS
)
SERVICE_CLOSE_TIMEOUT_SECONDS = (
    AUDIT_FINALIZATION_TIMEOUT_SECONDS
    + HISTORY_WRITER_RETRY_TIMEOUT_SECONDS
    + FINALIZATION_TIMEOUT_MARGIN_SECONDS
)
# Producer backpressure only. A wedged audit writer must degrade the audit axis
# quickly rather than stall the emitting workflow thread, so this bound is
# deliberately independent of the finalization cutoff above and must not scale
# with the history writer's retry bound.
AUDIT_OFFER_TIMEOUT_SECONDS = 5.0
# What a task reference calls a session of these kinds; the others are named as they are.
_TASK_KINDS = {PLAN_KIND: "plan", EXECUTION_KIND: "sync"}
_SERVICE_OBSERVER_CLEANUP_FAILURE = "service observer cleanup failed"
_SERVICE_OBSERVER_CLEANUP_INTERRUPTED = (
    "service observer cleanup was interrupted"
)
def _raise_service_observer_failure(*, interrupted: bool) -> Never:
    if interrupted:
        raise KeyboardInterrupt(_SERVICE_OBSERVER_CLEANUP_INTERRUPTED) from None
    raise RuntimeError(_SERVICE_OBSERVER_CLEANUP_FAILURE) from None


class PlanningRefusedError(RuntimeError):
    """Setup choices were refused before plan admission."""


class SyncPathInputError(ValueError):
    """A source/target pair failed interface-level path validation."""

    def __init__(
        self,
        detail: str,
        result: LocationCandidateResult | None = None,
    ) -> None:
        super().__init__(detail)
        self.result = result


class CommandIdConflictError(ValueError):
    """A receipted command id was reused for different admitted intent."""


@dataclass(frozen=True, slots=True)
class _TaskSubmission:
    """One claimed task start's admission request and its publication."""

    workflow_kind: str
    request: object
    request_id: str
    sink: SessionSink
    publish: Callable[[StartReceipt, SessionId], object]
    detail_owner: tuple[str, str] | None = None
    # A first session's Setup record, kept with the task once it is published.
    setup: _TaskSetup | None = None


@dataclass(frozen=True, slots=True)
class _TaskSetup:
    """The one record of the folders and options a task was started with.

    The task lifecycle holds it from the first session's admission until the
    task goes, whatever that session came to. Edit setup, Plan again and its
    readiness all read it, and each resolves the folders afresh: the record is
    evidence of what was admitted, never authority to use it.
    """

    task_kind: str
    folders: tuple[_AdmittedFolder, ...]
    options: SetupOptionsView | None
    browse_id: str | None = None
    comparison_family: str | None = None
    browse: RecoveryBrowse | None = None


class _DeclinedTaskStart(Exception):
    """Carry a declined start view to the single task-start cleanup site."""

    def __init__(self, view: object) -> None:
        super().__init__("task start was declined")
        self.view = view


def _task_start_error(error: Exception) -> Exception:
    """Map one lifecycle start claim or replay refusal to its port error."""

    if type(error) is LifecycleReceiptConflictError:
        return TaskIntentConflictError("task command intent conflicts")
    if type(error) is LifecycleTaskSlotReservedError:
        return TaskSlotReservedError(str(error))
    if type(error) is LifecycleTaskCapacityError:
        return TaskCapacityError(str(error))
    if type(error) is LifecycleTaskStartPendingError:
        return TaskUnavailableError(str(error))
    assert type(error) is LifecycleAssociationError
    return TaskUnavailableError("task is unavailable")


def _require_admitted_folder(result: LocationCandidateResult) -> LocationCandidateResult:
    """A folder's own admission, or its refusal as a start reports it."""

    if result.state is not LocationCandidateState.RESOLVED:
        raise SyncPathInputError(result.detail or result.state.value, result)
    assert result.root_path is not None
    assert result.binding is not None
    return result


def _require_admitted_pair(
    source: LocationCandidateResult, target: LocationCandidateResult,
) -> tuple[LocationCandidateResult, LocationCandidateResult]:
    pair = _require_admitted_folder(source), _require_admitted_folder(target)
    try:
        validate_location_candidate_pair(*pair)
    except ValueError as error:
        raise SyncPathInputError(str(error)) from error
    return pair


@dataclass(slots=True)
class _TaskInventoryVisibilityReceipt:
    task_id: str
    signature: tuple[object, ...]
    changed_at: datetime
    result: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class PlanSession:
    request_id: str
    session_id: str


@dataclass(frozen=True, slots=True)
class ExecutionSession:
    run_id: str
    session_id: str


@dataclass(frozen=True, slots=True)
class LocationSession:
    request_id: str
    session_id: str


@dataclass(frozen=True, slots=True)
class RunVerifyStart:
    """A run-scoped verify: the workflow's scope and its session, if one started."""

    scope: RunScope
    session: LocationSession | None


@dataclass(frozen=True, slots=True)
class LocationResolutionView:
    state: str
    root_path: str | None
    location_id: int | None
    selected_mount: str | None
    candidates: tuple[str, ...]
    detail: str | None


@dataclass(frozen=True, slots=True)
class DatabaseContractView:
    state: str
    reason: str | None
    facts: DatabaseFacts | None
    guidance: str | None


class LocationResolutionError(ValueError):
    """An explicit location could not be safely bound before admission."""

    def __init__(self, resolution: LocationResolutionView) -> None:
        super().__init__(
            resolution.state
            if resolution.detail is None
            else f"{resolution.state}: {resolution.detail}"
        )
        self.resolution = resolution


@dataclass(frozen=True, slots=True)
class InventoryDetailsView:
    request_id: str
    state: str
    root_path: str | None
    location_id: int | None
    selected_mount: str | None
    candidates: tuple[str, ...]
    detail: str | None
    selected_paths: tuple[str, ...]
    observed_count: int
    missing_count: int
    complete: bool
    warnings: tuple[ScanWarningView, ...] = ()
    recall: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class ScanWarningView:
    code: str
    path: str | None
    detail: str


@dataclass(frozen=True, slots=True)
class SelectionOperationView:
    operation_id: str
    selected: bool
    outcome: str | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class SelectionPreviewView:
    request_id: str
    revision: int
    state: str
    selection_digest: str
    selected_operation_ids: tuple[str, ...]
    user_deselected: tuple[str, ...]
    requires_destructive_confirmation: bool
    irreversible_update_count: int
    destructive_operation_count: int
    irreversible_operation_count: int
    destructive_operation_counts: Mapping[str, int]
    required_bytes: str
    operations: tuple[SelectionOperationView, ...]


@dataclass(frozen=True, slots=True)
class SelectionMutationView:
    disposition: str
    revision: int
    state: str
    preview: SelectionPreviewView


@dataclass(frozen=True, slots=True)
class ExecutionAdmissionView:
    disposition: str
    revision: int
    state: str
    session: ExecutionSession | None = None
    refusal: ExecutionRefusalView | None = None


@dataclass(frozen=True, slots=True)
class InventoryDispositionView:
    row_id: str
    disposition: str


@dataclass(frozen=True, slots=True)
class ResultClassificationView:
    headline: str
    filesystem: str
    integrity: str
    recording: str
    audit: str
    disposition: str
    canceled: bool


@dataclass(frozen=True, slots=True)
class ControlView:
    code: str
    session_id: str
    before: str | None
    after: str | None
    detail: str
    accepted: bool


@dataclass(frozen=True, slots=True)
class BulkControlView:
    """Counts from one bulk control. The dispatcher owns their meaning, except ``opening``,
    the saved tasks the registry found still opening after a Resume all."""

    paused: int
    held: int
    already_pausing: int
    still_running: int
    resumed: int
    canceling: int
    opening: int = 0


@dataclass(frozen=True, slots=True)
class ShutdownView:
    complete: bool
    unfinished: tuple[str, ...]
    custody_released: bool


@dataclass(slots=True)
class _PlanSelectionState:
    artifact: object
    plan_token: PlanToken
    revision: int = 0
    user_deselected: frozenset[str] = frozenset()
    phase: str = "reviewing"
    execution_session: ExecutionSession | None = None
    selection_decision: ExecutionSelection | None = None


@dataclass(slots=True)
class _ExecutionAdmission:
    """Call-local freeze and dispatcher result, independent of response delivery."""

    selection: _PlanSelectionState | None = None
    session: ExecutionSession | None = None
    save_uncertain: bool = False


class NamiSyncService:
    """Compose the local runtime, dispatcher, and session observer."""

    _recovery: TaskRecovery | None = None

    def __init__(
        self,
        ledger_path: str | Path,
        history_path: str | Path,
        *,
        settings_path: str | Path | None = None,
    ) -> None:
        self._runtime = LocalWorkflowRuntime(
            ledger_path,
            history_path,
            settings_path=settings_path,
        )
        self._dispatcher = _dispatcher(self._runtime)
        self._observer = SessionObserver(self._dispatcher)
        self._lock = Lock()
        self._close_lock = Lock()
        # The in-window start gate of a forget, a purge and a ledger restore
        # (commit_forget, commit_purge, restore_database, _submit).
        self._forget_gate = Lock()
        self._forgets = 0
        self._purges = 0
        self._ledger_restores = 0
        # Counts the ledgers restored here, so a start that read one ledger
        # is never admitted on the next.
        self._ledger_epoch = 0
        # Held across a forget, a purge, a leftover listing, a check, a backup
        # and a restore, so none of this window's own refuses another as in
        # use. Only automatic pruning tries it under the priority gate,
        # always without waiting.
        self._claims_lock = Lock()
        self._claims_work: str | None = None  # what holds it; written by its holder
        self._maintenance_finished = False
        self._prune_gate = Lock()
        self._manual_claims = 0
        self._pruning = False
        self._pending_collection: Callable[[], None] | None = None
        self._prune_day: date | None = None
        self._prune_failure: PruneRefused | None = None
        self._admitting: list[str] = []
        self._lifecycle = TaskLifecycle()
        self._plan_selections: dict[str, _PlanSelectionState] = {}
        self._task_execution_bindings: dict[str, RetainedExecutionBinding] = {}
        self._visibility_receipts: dict[str, tuple[object, ...] | _TaskInventoryVisibilityReceipt] = {}
        self._task_inventory_details: dict[str, tuple[str, InventoryDetails | None]] = {}
        # The location each task's last ordinary integrity session started on.
        self._task_integrity_locations: dict[str, int] = {}
        self._closed = False
        self._shutdown: ShutdownView | None = None
        self._runtime_closed = False
        self._observer_closed = False

    def prepare_recovery(
        self, path: Path, confirm: Callable[[str], bool],
        bind_order: Callable[[tuple[str, ...]], Callable[[], tuple[str, ...]]],
    ) -> Callable[[], None]:
        self._require_open()
        store = self._runtime.prepare_recovery(path, lambda: confirm(
            "NamiSync cannot read this saved task format. Discard ALL saved tasks? "
            "This cannot be undone. History and your files will stay intact."
        ))
        self._recovery_ready = False

        def publish() -> None:
            self._runtime.publish_recovery()
            remaining = store.read()
            order = bind_order(tuple(task.task_id for task in remaining))
            self._recovery = TaskRecovery(store, remaining, order)
            next_order = max((task.queue.order + 1 for task in remaining if task.queue), default=0)
            self._dispatcher.bind_queue(
                self._recovery.change_queue, next_order=next_order,
                save_pause=lambda record, items, gap: self._recovery.pause(
                    record, items, gap, self._runtime.pause_input,
                ),
                clear_pause=self._recovery.clear,
            )

        return publish

    def restore_tasks(self) -> tuple[RestoredTask, ...]:
        """Restore unstarted admissions and deliberate pauses held."""

        if self._recovery is None or not self._recovery_ready:
            raise RuntimeError("desktop recovery is not ready")
        attempts = self._runtime.reconcile_attempts(self._recovery.tasks)
        tasks = []
        for saved in self._recovery.tasks:
            options = self._runtime.recovered_options(saved)
            if saved.browse is not None:
                restored = RestoredTask(saved, saved.kind, tuple(
                    TaskSetupLocationView(path) for path in saved.browse.paths
                ))
                self._lifecycle.restore_task(restored, _TaskSetup(
                    saved.kind, (), None, comparison_family=saved.history_family, browse=saved.browse,
                ))
                tasks.append(restored)
                continue
            kind = INVENTORY_KIND if options is None else PLAN_KIND
            interrupted = False
            held = None
            if saved.task_id in attempts:
                run, execution = attempts[saved.task_id]
                if saved.queue is not None:
                    try:
                        held = self._runtime.held_record(saved, run)
                        if held:
                            gap = saved.queue.audit_gap or run is None or run.rejected
                            self._dispatcher.restore_held(held, 0 if run is None else run.last_committed_seq, gap)
                            saved = replace(saved, queue=replace(saved.queue, audit_gap=gap))
                    except (RecoveryRefused, SessionAdmissionRefused):
                        # A later launch can recheck. Never consume on a read failure.
                        held = False
                if held:
                    if saved.execution is None:
                        self._task_integrity_locations[saved.task_id] = saved.queue.location_id
                elif held is False:
                    pass
                elif run is None or run.terminal is None:
                    # Keep a missing outcome visible alongside a fresh Retry.
                    interrupted = True
                    saved = replace(saved, degraded=True, queue=None)
                else:
                    # A lightweight terminal cannot prove check coverage. Keep
                    # any earlier missing check without reading item history.
                    token, degraded, lost = released_run_facts(
                        saved.kind, run.current_state, run.terminal.disposition, run.terminal.audit,
                        saved.request_id, execution, saved.last_run, saved.degraded,
                        saved.lost_inventory_audit, checked_files=False,
                    )
                    saved = replace(saved, unresolved=False, last_run=token, degraded=degraded, queue=None,
                                    lost_inventory_audit=lost)
            restored = RestoredTask(saved, kind, tuple(
                TaskSetupLocationView(unmounted_location_text(folder.relative_path, folder.volume_id.serial))
                for folder in saved.folders
            ), interrupted, bool(held), run.last_committed_seq if held and run is not None else 0)
            self._lifecycle.restore_task(restored, _TaskSetup(kind, saved.folders, options))
            tasks.append(restored)
        # Carry reconciled replacement facts into the next transaction without
        # changing the expected on-disk rail or writing anything at launch.
        self._recovery.tasks = tuple(item.saved for item in tasks)
        return tuple(tasks)

    def limit_exit_audit(self, deadline: float) -> None:
        """Reserve recovery time when Windows confirms session end."""
        self._dispatcher.limit_exit_audit(deadline)

    def prepare_desktop_exit(self) -> DesktopExit:
        """Pause before the decision, without closing maintenance or observers."""
        return self._dispatcher.prepare_exit()

    def stay_open(self) -> None:
        self._dispatcher.stay_open()

    def desktop_stopping_count(self) -> int:
        return self._dispatcher.stopping_count()

    def quiesce_queue(self) -> None:
        if self._recovery is not None:
            self._dispatcher.quiesce_queue()

    def open_held_task(self, task_id, session_id, prepare, *, check, guard, review):
        """Install the exact committed selection before dispatcher release."""
        invalid = None
        state = install = publish_input = None

        def load(saved):
            nonlocal invalid, state, install, publish_input
            if saved.task_id != task_id:
                raise TaskUnavailableError("task is unavailable")
            try:
                checkpoint, artifact, items, progress, publish_input = self._runtime.load_input(saved, check)
            except (StopIteration, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
                check()
                if saved.queue.started_at is None:
                    raise RecoveryRefused("The saved input is invalid. Stop this task and retry from Setup.") from None
                invalid = saved
                raise
            check()
            projection = None
            if artifact is not None:
                execution = saved.execution
                token = self._lifecycle.require_plan(execution.plan_request_id)
                state = _PlanSelectionState(
                    artifact, token, execution.revision, artifact.user_deselected, "committed",
                    ExecutionSession(saved.request_id, session_id), artifact.decision,
                )
                if review:
                    projection, _ = self._project_plan(token.request_id, state, artifact, check)
                scope = tuple(op.op_id for op in artifact.plan.operations)
                rows = None
            else:
                scope = checkpoint.selected_paths
                rows = None if checkpoint.selection_paths is None else frozenset(
                    key.partition(":")[2] for key in checkpoint.selection_item_ids
                )
            install = prepare(scope, map(result_item_to_dict, items), progress, rows, projection)
            check()
            return checkpoint, items

        def publish():
            with guard():
                publish_input()
                if state is not None:
                    with self._lock:
                        self._plan_selections[state.plan_token.request_id] = state
                install()

        try:
            self._dispatcher.open_held(session_id, lambda saved: self._recovery.open(saved, load), publish=publish)
        except Exception:
            if invalid is None:
                raise
            retiring = False
            try:
                with guard():
                    retiring = True
                    self._recovery.finish_open(invalid, invalid=True)
                    self._observer.release(session_id)
                    self._dispatcher.close(session_id, invalid_pause=True)
                    restored = RestoredTask(
                        replace(invalid, queue=None, degraded=True), INVENTORY_KIND if invalid.options is None else PLAN_KIND,
                        tuple(TaskSetupLocationView(unmounted_location_text(folder.relative_path, folder.volume_id.serial))
                              for folder in invalid.folders), interrupted=True,
                    )
                    self._lifecycle.interrupt_saved_task(restored)
                    return restored
            except RecoveryRefused:
                if not retiring:
                    self._recovery.finish_open(invalid)
                raise

    def discard_repair_blockers(self, confirm: Callable[[str], bool]) -> None:
        self._runtime.discard_repair_blockers(lambda: confirm(
            "Saved work prevents database repair. Discard the tasks blocking repair? "
            "This cannot be undone. Other tasks, History and your files will stay intact."
        ))

    def save_task_release(
        self, task_id: str, session_id: str, last_run: str | None, degraded: bool,
        lost_inventory_audit: str | None,
    ) -> None:
        if self._recovery is not None:
            try:
                self._recovery.release(task_id, session_id, last_run, degraded, lost_inventory_audit)
            except (RecoveryRefused, RecoveryUncertain):
                # Keep the visible result and the original admission on disk.
                logging.getLogger("namisync").warning("task.release_save_failed")

    def validate_database_contracts(self) -> DatabaseContractView:
        """Classify the database pair through the read-only workflow preflight."""

        self._require_open()
        return _database_contract_view(
            self._runtime.validate_database_contracts()
        )

    def ledger_contract_state(self) -> str:
        """Whether the ledger alone can be used, whatever its History is.

        ``"ready"``, ``"migration-required"`` (it is updated only with its
        pair) or ``"refused"``. For forget and purge, whose History record is
        advisory, once the pair did not validate; writes nothing.
        """

        self._require_open()
        return self._runtime.classify_ledger_contract().value

    def adopt_database_contracts(self) -> DatabaseContractView:
        """Adopt both databases now and validate the pair live through them.

        For a host that has pinned the files of a pair it classified ready;
        work after it neither classifies cold again nor adopts on first need.
        A cold ready result cannot clear a busy refusal during adoption.
        """

        self._require_open()
        contract = _database_contract_view(self._runtime.adopt_database_contracts())
        self._recovery_ready = contract.state == "ready"
        return contract

    def initialize_database_contracts(self) -> DatabaseContractView:
        """Publish a fresh pair as one coordinated application operation."""

        self._require_open()
        return _database_contract_view(
            self._runtime.initialize_database_contracts()
        )

    def database_placement_admitted(
        self,
        roots: tuple[str, ...],
        *,
        selected_mount: str | None = None,
        selected_paths: tuple[str, ...] = (),
        paired: bool = False,
    ) -> bool:
        """Whether these literal roots admit with the databases outside them.

        Opens no database: ask before ``upgrade_database_contracts``, so a
        command whose roots are refused changes nothing.
        """

        self._require_open()
        return self._runtime.database_placement_admitted(
            roots, selected_mount=selected_mount,
            selected_paths=selected_paths, paired=paired,
        )

    def upgrade_database_contracts(
        self, *, create: bool,
        report: Callable[[str, str | None], None] | None = None,
    ) -> tuple[
        DatabaseContractView,
        tuple[tuple[str, int, str], ...],
        tuple[tuple[str, str], ...],
    ]:
        """Migrate an older pair, or create a missing database, before any is opened.

        Returns the resulting contract, whose refusal carries its guidance;
        one ``(role, source schema version, backup path)`` per database this
        call migrated; and one ``(role, path)`` per database it created
        (in-process callers only; no bridge shape carries them). Any other
        pair is returned unchanged. Without ``create`` a missing database is
        never created: an incomplete pair is returned as ``incomplete`` with
        nothing changed. ``report`` is told each phase as it starts, as the
        phase's value (such as ``"backing-up"``) and its role or None; what it
        raises is dropped and never changes the outcome.
        """

        self._require_open()
        upgrade = self._runtime.upgrade_database_contracts(
            create=create,
            report=None if report is None else (
                lambda phase, role: report(phase.value, role)
            ),
        )
        return (
            _database_contract_view(upgrade.contract),
            tuple(
                (database.role, database.source_version, str(database.backup))
                for database in upgrade.migrated
            ),
            tuple((database.role, str(database.path)) for database in upgrade.created),
        )

    def validate_plan_output_path(
        self, path: str | Path, source: str, target: str,
    ) -> Path:
        """Refuse (``ValueError``) a plan output file on a database's files or inside a root.

        Decided by place identity, however the path is spelled. Opens no
        database; ask before migration or planning, so a refused path changes
        nothing. Returns the path's logical absolute spelling.
        """

        self._require_open()
        return self._runtime.validate_plan_output_path(path, source, target)

    def validate_database_paths(self) -> None:
        """Raise ``ValueError`` when either database path cannot name a local file.

        Opens no database and creates no file; ask before a maintenance call.
        """

        self._require_open()
        self._runtime.validate_database_paths()

    @contextmanager
    def _claims(self, work: str) -> Iterator[None]:
        """Run one piece of database work alone in this window, under its name."""

        # Register before waiting. A background batch can never jump this queue.
        with self._prune_gate:
            if (work == "prune" and self._claims_work not in (None, "database file listing", "prune review")
                    and not (self._claims_work == "prune" and self._pruning)):
                raise PruneRefused("history-in-use", "Other maintenance is running. Try again later.")
            self._manual_claims += 1
        try:
            with self._claims_lock:
                self._claims_work = work
                try:
                    if self._maintenance_finished:
                        raise RuntimeError("service is closing")
                    yield
                finally:
                    self._claims_work = None
        finally:
            with self._prune_gate:
                self._manual_claims -= 1

    def finish_maintenance(self, waiting: Callable[[str | None], None]) -> None:
        """Let the database work running here end, and start no more for good.

        For a host closing the service: a check, backup, restore, prune, forget or
        purge that waits its turn is refused, having done nothing. Waits
        however long the running one takes, its History record included, and
        never interrupts it. ``waiting`` is told what it is, such as
        ``"restore"``, before the wait and ``None`` after it, and nothing when
        none runs.
        """

        if self._recovery is not None:
            self._dispatcher.quiesce_queue()
        with self._prune_gate:
            self._maintenance_finished = True
            work = "prune" if self._claims_work == "prune review" else self._claims_work
        if work is not None:
            waiting(work)
        with self._claims_lock:
            pass
        if work is not None:
            waiting(None)

    def check_databases(self) -> DatabasePairCheck:
        """Check each database as found, open here or not.

        Works on the pair as it is: it never migrates, completes or creates a
        database.
        """

        self._require_open()
        with self._claims("database check"):
            return self._runtime.check_databases()

    def list_database_leftovers(self) -> tuple[DatabaseLeftoverListing, ...]:
        """What interrupted operations and updates left beside each database, ledger first.

        Lists names only and opens, changes and removes nothing. Safe beside
        running tasks, unlike ``check_databases``: each role is listed under
        its own shared claim.
        """

        self._require_open()
        with self._claims("database file listing"):
            return self._runtime.list_database_leftovers()

    def backup_databases(self) -> DatabasePairBackup:
        """Back up a ready pair, open here or not, then rotate its backups.

        A pair that is not ready is refused with its contract and nothing is
        written.
        """

        self._require_open()
        with self._claims("backup"):
            return self._runtime.backup_databases()

    def delete_database_file(self, role: str, token: str) -> str:
        self._require_open()
        with self._claims("database file deletion"):
            return self._runtime.delete_database_file(role, token)

    def reset_database(
        self, role: str, confirm: Callable[[ResetReview], str | None],
    ) -> DatabasePairReset | None:
        """CLI only. A review returns its confirmed token, or None to stop."""

        self._require_open()
        with self._claims("reset"):
            return self._runtime.reset_database(role, confirm)

    def review_restore(self, role: str, backup: str) -> RestoreReview:
        """Look a listed backup up again, by its file name, before it is restored.

        Opens and writes nothing; says whether History can record a restore now.
        """

        self._require_open()
        with self._claims("database file listing"):
            return self._runtime.review_restore(role, backup)

    def restore_database(
        self, role: str, backup: str | Path, *, listed: bool = False,
    ) -> DatabasePairRestore:
        """Restore ``role`` ("ledger" or "history") from a backup, open here or not.

        ``backup`` is its path or, with ``listed``, a file name the backup
        listing gave, looked up again under the claims (``backup-gone``).
        The replaced database is kept, as a backup or as renamed files; one
        that would have to be renamed is refused while this service has it
        open (``target-held-open``), with the line that restores it once
        NamiSync is closed in ``command``. A ledger restore refuses, before it
        writes anything, while this service holds anything read from the
        ledger (``tasks``, naming the tasks): a start being admitted, a
        session not yet terminal, a retained plan, or a retained Inventory
        view or integrity result, whatever the location. Until it ends no
        session is admitted. Afterwards a task start (``start_task_*``, the
        only ones the desktop uses) that began before it is refused; a direct
        start is not, so its caller must not keep a location id across a
        restore. A folder remembered from the replaced ledger is refused
        wherever it is admitted (``LocationCandidate.ledger_instance``). A
        History restore asks
        neither; queued, running and paused sessions refuse both by their
        claims.
        """

        self._require_open()
        if role != "ledger":
            with self._claims("restore"):
                result = self._runtime.restore_database(role, backup, listed=listed)
                if result.restore is not None or result.contract.reason == "restore-unconfirmed":
                    self._reset_prune_status()
                self._log_awaited_restore(result)
            return self._with_restore_command(role, backup, result, listed)
        with self._forget_gate:
            self._ledger_restores += 1
        replaced = True  # unless the result says the ledger is unchanged
        try:
            with self._claims("restore"):
                result = self._runtime.restore_database(
                    role, backup, task_references=self._task_references, listed=listed,
                )
                self._log_awaited_restore(result)
            replaced = (
                result.restore is not None or result.contract.reason == "restore-unconfirmed"
            )
            return self._with_restore_command(role, backup, result, listed)
        finally:
            with self._forget_gate:
                self._ledger_restores -= 1
                if replaced:
                    self._ledger_epoch += 1

    def _log_awaited_restore(self, result: DatabasePairRestore) -> None:
        """Log, without paths, a restore that did not complete while a close waited for it."""

        if self._maintenance_finished and result.restore is None:
            logging.getLogger("namisync").warning(
                "shutdown.maintenance_ended work=restore reason=%s", result.contract.reason,
            )

    def _with_restore_command(
        self, role: str, backup: str | Path, result: DatabasePairRestore, listed: bool,
    ) -> DatabasePairRestore:
        """The result, with the command a ``target-held-open`` refusal needs."""

        if result.contract.reason != "target-held-open":
            return result
        guidance = self.desktop_guidance()
        # A listed backup is a name beside its database; a path stays itself.
        beside = (guidance.ledger if role == "ledger" else guidance.history).parent
        return replace(result, command=guidance.restore_command(
            role, (beside / backup if listed else Path(backup)).absolute(),
        ))

    def desktop_refusal(self, contract: DatabaseContractView | DatabasePairContract) -> str:
        """What the desktop says of a pair that is not ready and what to do next.

        Each command is on a line of its own, names both databases and runs as
        pasted.
        """

        return self.desktop_guidance().refusal(contract)

    def desktop_guidance(self) -> DesktopGuidance:
        """The desktop's directions for this service's own pair."""

        return DesktopGuidance(self._runtime.ledger_path, self._runtime.history_path)

    def admit_location_candidate(
        self,
        candidate: LocationCandidate,
    ) -> LocationCandidateResult:
        self._require_open()
        return self._runtime.admit_location_candidate(candidate)

    def remembered_locations(self) -> RememberedLocations:
        self._require_open()
        return self._runtime.remembered_locations()

    def ledger_exists(self) -> bool:
        """Whether there is a ledger to read; refused where its files lie without it."""

        self._require_open()
        return self._runtime.ledger_exists()

    def list_locations(self, *, after: int | None = None, query: str = "") -> LedgerLocationPageView:
        """One page of the ledger's locations by id; reads no root and writes nothing."""

        self._require_open()
        return self._runtime.list_locations(after=after, query=query)

    def read_location_counts(self, location_id: int) -> LocationCountsView | None:
        """One location's rows by Inventory's states and its pairings, or None
        for a location the ledger does not hold; writes nothing."""

        self._require_open()
        return self._runtime.read_location_counts(location_id)

    def review_forget(self, location_id: int) -> ForgetReviewView | None:
        """What forgetting a location removes, with its token, or None for a
        location the ledger does not hold; writes nothing."""

        self._require_open()
        return self._runtime.review_forget(location_id)

    def commit_forget(self, location_id: int, token: str) -> ForgetResultView:
        """Forget the reviewed location, or raise ``ForgetRefused`` having deleted nothing.

        Besides the workflow's own refusals, it refuses while this service
        holds work bound to the location (``ForgetRefusal.TASKS``, naming the
        tasks): a plan being admitted, a plan session not yet terminal whose
        reviewed binding names the location or that has none, a retained plan
        whose source or target is the location (a plan with no task is
        reported with no task id), or a retained Inventory view or integrity
        result of its id. Setup text is not a binding. The check runs under
        the ledger's exclusive claim, which refuses every session that
        records; plan sessions record nothing, so this service refuses to
        admit a plan from before the check until the forget ends.
        """

        self._require_open()
        with self._forget_gate:
            self._forgets += 1
        try:
            with self._claims("forget"):
                return self._runtime.commit_forget(
                    location_id, token, task_references=self._task_references,
                )
        finally:
            with self._forget_gate:
                self._forgets -= 1

    def start_auto_prune(self) -> None:
        """Desktop readiness and task settlement are the only triggers."""

        with self._prune_gate:
            if self._maintenance_finished or self._pruning or self._closed:
                return
            day = self._runtime.clock.now().astimezone().date()
            if self._prune_day == day:
                return
            self._pruning = True
            try:
                Thread(target=self._auto_prune, args=(day,), name="namisync-auto-prune").start()
            except Exception:
                self._pruning = False
                raise

    def _auto_prune(self, day: date) -> None:
        after = 0

        def batch() -> None:
            nonlocal after
            try:
                after = self._runtime.prune_when_idle(day, after)
            except PruneRefused as error:
                after = None
                if error.reason in ("disabled", "history-in-use") or (error.remedy and error.remedy.kind == "wait"):
                    return
                retire_exception_graph(error)
                self._prune_day = day
                self._prune_failure = error
            else:
                if after is None:
                    self._prune_day = day
                    self._prune_failure = None

        try:
            while after is not None:
                with self._prune_gate:
                    if (self._closed or self._maintenance_finished or self._manual_claims
                            or not self._claims_lock.acquire(False)):
                        return
                    self._claims_work = "prune"
                try:
                    if not self.run_when_idle(batch):
                        return
                    if after is None:
                        # Keep close waiting, but yield the idle interval to a waiting start.
                        with self._prune_gate:
                            if self._maintenance_finished or self._manual_claims:
                                return
                            collect = self._pending_collection
                        if collect is not None:
                            self.run_when_idle(collect)
                finally:
                    self._claims_work = None
                    self._claims_lock.release()
        finally:
            with self._prune_gate:
                self._pending_collection = None
                self._pruning = False

    def _reset_prune_status(self) -> None:
        with self._prune_gate:
            self._prune_failure = self._prune_day = None

    def prune_status(self) -> tuple[bool, PruneRefused | None, tuple[date, int] | None]:
        with self._prune_gate:
            if self._pruning:
                return True, None, None
            failure = self._prune_failure
        try:
            last = self._runtime.last_pruned()
        except Exception:
            # Unreadable marks must not hide the switch or the reason pruning stopped.
            last = None
        return False, failure, last

    def disable_auto_prune(self) -> SavedSettingsView:
        saved = self._runtime.disable_auto_prune()
        self._reset_prune_status()
        return saved

    def review_prune(
        self, *, all_details_days: int | None = None, changes_days: int | None = None,
    ) -> PruneReview:
        self._require_open()
        with self._claims("prune review"):
            return self._runtime.review_prune(all_details_days=all_details_days, changes_days=changes_days)

    def commit_prune(
        self, token: str, *, all_details_days: int | None = None, changes_days: int | None = None,
        enable: tuple[int, int] | None = None,
    ) -> PruneResult:
        self._require_open()
        with self._claims("prune"):
            result = self._runtime.commit_prune(
                token, all_details_days=all_details_days, changes_days=changes_days, enable=enable,
            )
            if result.check == "pruned":
                self._reset_prune_status()
            return result

    def review_purge(self, location_id: int) -> PurgeReviewView | None:
        """What purging a location's acknowledged-missing rows removes, with its
        token, or None for a location the ledger does not hold; writes nothing."""

        self._require_open()
        return self._runtime.review_purge(location_id)

    def commit_purge(self, location_id: int, token: str) -> PurgeResultView:
        """Purge the reviewed rows, or raise ``PurgeRefused`` having deleted nothing.

        The same in-window gate as ``commit_forget``: it refuses while this
        service holds work bound to the location (``ForgetRefusal.TASKS``,
        naming the tasks), and no plan is admitted until the purge ends.
        """

        self._require_open()
        with self._forget_gate:
            self._purges += 1
        try:
            with self._claims("purge"):
                return self._runtime.commit_purge(
                    location_id, token, task_references=self._task_references,
                )
        finally:
            with self._forget_gate:
                self._purges -= 1

    def _task_references(self, *location) -> tuple[ForgetTaskReference, ...]:
        """This window's work bound to one location, or with none given to any.

        A forget or purge names its location (id, volume and path key); a
        ledger restore names none, and every session being admitted or not
        yet terminal counts too.
        """

        # In this order, while none can start (the caller's gate): those
        # being admitted, then the sessions, then (in ledger_references) the
        # retained plans, so a plan moving from one to the next between the
        # reads is still seen.
        with self._forget_gate:
            admitting = [
                _TASK_KINDS.get(kind, kind) for kind in self._admitting
                if not location or kind == PLAN_KIND
            ]
        references = self._runtime.ledger_references(
            location or None, self._dispatcher.list(),
        )
        tasks = self._lifecycle.request_tasks(
            tuple(session_id for session_id, _kind in references.sessions)
            + references.plan_request_ids + references.inventory_request_ids,
        )
        found: dict[str, str] = {}
        untasked = [ForgetTaskReference(None, kind) for kind in admitting]
        for request_id, kind in (
            # What a task is running is named before what it holds.
            *((session_id, _TASK_KINDS.get(kind, kind)) for session_id, kind in references.sessions),
            *((request_id, "plan") for request_id in references.plan_request_ids),
            # An Inventory view the runtime still holds is a session not yet
            # settled into its task.
            *((request_id, "inventory") for request_id in references.inventory_request_ids),
        ):
            task_id = tasks.get(request_id)
            if task_id is None:
                untasked.append(ForgetTaskReference(None, kind))
            else:
                found.setdefault(task_id, kind)
        # The integrity mode is named before the Inventory view it was run from.
        for task_id, mode in references.integrity_tasks:
            found.setdefault(task_id, mode)
        with self._lock:
            captured = tuple(self._task_inventory_details.items())
        for task_id, (_request_id, details) in captured:
            if details is not None and details.location_id is not None and (
                not location or details.location_id == location[0]
            ):
                found.setdefault(task_id, "inventory")
        return tuple(
            ForgetTaskReference(task_id, kind) for task_id, kind in found.items()
        ) + tuple(untasked)

    def _submit(
        self,
        kind: str,
        request: object,
        attach: AdmissionAttachment,
        ledger_epoch: int | None,
    ) -> SessionId:
        """Admit a session unless this service's own ledger work forbids it.

        A plan session takes no ledger claim, so a forget's or purge's
        exclusive claim does not refuse it; this gate does. A ledger restore
        replaces what any admission reads before it takes its claim, such as
        a location's id, so none starts until it ends, and none that read
        the ledger at ``ledger_epoch`` starts once another was restored. The
        gate counts what it lets in until the dispatcher holds its record.
        """

        if kind == STORAGE_KIND or (kind == COMPARISON_KIND and type(request) is ComparisonRequest and not request.record):
            return self._dispatcher.submit(kind, request, attach=attach)
        with self._forget_gate:
            if self._ledger_restores:
                raise LedgerRestoringError(
                    "The ledger is being restored in this window. Try again when "
                    "it finishes."
                )
            if ledger_epoch not in (None, self._ledger_epoch):
                raise LedgerRestoredError(
                    "The ledger was restored in this window while this was "
                    "starting. Choose the folder again, then start again."
                )
            if kind == PLAN_KIND and self._forgets:
                raise SessionAdmissionRefused(
                    "A location is being forgotten in this window. Plan again "
                    "when it finishes."
                )
            if kind == PLAN_KIND and self._purges:
                raise SessionAdmissionRefused(
                    "A location's acknowledged-missing rows are being purged in "
                    "this window. Plan again when it finishes."
                )
            self._admitting.append(kind)
        try:
            return self._dispatcher.submit(kind, request, attach=attach)
        finally:
            with self._forget_gate:
                self._admitting.remove(kind)

    def read_setup_options(self) -> SetupOptionsView:
        self._require_open()
        return self._runtime.read_setup_options()

    def prepare_setup_options(self, value: SetupOptionsView) -> SetupOptionsView:
        self._require_open()
        return self._runtime.prepare_setup_options(value)

    @staticmethod
    def _mapped_claim[T](claim: Callable[[], T]) -> Callable[[], T]:
        """Wrap a lifecycle start claim or replay so its refusals surface
        as port errors."""

        def mapped() -> T:
            try:
                return claim()
            except (
                LifecycleReceiptConflictError,
                LifecycleAssociationError,
                LifecycleTaskCapacityError,
                LifecycleTaskStartPendingError,
            ) as error:
                raise _task_start_error(error) from (
                    error if type(error) is LifecycleAssociationError else None
                )

        return mapped

    def _start_task_session(
        self,
        command_id: str,
        kind: str,
        signature: tuple[object, ...],
        *,
        claim: Callable[[], TaskStartClaim],
        build: Callable[
            [str, Callable[[], SessionSink], object],
            _TaskSubmission | ExecutionAdmissionView,
        ],
        delivery_factory: TaskDeliveryFactory,
        replay: bool = False,
        task_id: str | None = None,
        prepare: Callable[[], object] | None = None,
        execution: _ExecutionAdmission | None = None,
        replacement: tuple[str, str, bool] | None = None,
    ) -> object:
        """Run one task start: guard, receipt replay, prepare, claim, build,
        admit and publish, with one cleanup for every failure after the claim.

        ``build`` runs after the claim and calls ``attach`` where its flavour
        creates the delivery sink; it returns the submission or a declined
        execution view. ``prepare`` may decline too, before anything is
        claimed. Replacement retires the prior review only on acceptance.
        """

        with self._lifecycle.command_guard(command_id):
            if replay:
                receipt = self._mapped_claim(
                    lambda: self._lifecycle.replay_start(command_id, kind, signature),
                )()
                if receipt is not None:
                    if task_id is not None and receipt.task_id != task_id:
                        raise TaskIntentConflictError("task command intent conflicts")
                    return TaskStartView(
                        receipt.task_id, receipt.request_id, receipt.session_id
                    )
            with self._forget_gate:
                ledger_epoch = self._ledger_epoch
            try:
                prepared = None if prepare is None else prepare()
            except _DeclinedTaskStart as declined:
                return declined.view
            started = claim()
            if started.replay is not None:
                return TaskStartView(
                    started.task_id,
                    started.replay.request_id,
                    started.replay.session_id,
                )

            def attach() -> SessionSink:
                sink = delivery_factory(started.task_id)
                if not callable(sink):
                    raise TypeError("task delivery factory must return a sink")
                return sink

            try:
                built = build(started.task_id, attach, prepared)
                if type(built) is ExecutionAdmissionView:
                    raise _DeclinedTaskStart(built)
                session_id, receipt = self._submit_session(
                    built.workflow_kind,
                    built.request,
                    effect_kind=kind,
                    command_id=command_id,
                    signature=signature,
                    request_id=built.request_id,
                    detail_owner=built.detail_owner,
                    observation_sink=built.sink,
                    task_id=started.task_id,
                    execution=execution,
                    ledger_epoch=ledger_epoch,
                    setup=built.setup,
                    replacement=replacement,
                )
                result = built.publish(receipt, session_id)
                if (type(result) is TaskStartOutcome and result.task_kind == PLAN_KIND and self._recovery is not None
                        and self._recovery.unsaved(receipt.request_id)):
                    return replace(result, unsaved=True)
                return result
            except BaseException as error:
                if execution is None or execution.session is None:
                    self._lifecycle.abort_task_start(started.task_id)
                if type(error) is _DeclinedTaskStart:
                    return error.view
                raise
            finally:
                if execution is not None:
                    self._settle_execution(execution)

    def _admit_plan_setup(
        self,
        source: LocationCandidate,
        target: LocationCandidate,
        options: SetupOptionsView,
    ) -> tuple[SetupOptionsView, LocationCandidateResult, LocationCandidateResult]:
        """A chosen Sync Setup, its folders admitted afresh as one pair."""

        try:
            canonical = self._runtime.prepare_setup_options(options)
        except ValueError as error:
            raise PlanningRefusedError("Setup options were refused") from error
        source_result = self._runtime.admit_location_candidate(source)
        target_result = self._runtime.admit_location_candidate(target)
        return (canonical, *_require_admitted_pair(source_result, target_result))

    def _build_plan_setup(self, claimed_task_id, attach, prepared) -> _TaskSubmission:
        """The first plan session of a task started from an admitted Setup."""

        canonical, source_result, target_result = prepared
        # Built before admission: nothing after it may fail on them.
        folders = (
            TaskSetupLocationView(source_result.root_path),
            TaskSetupLocationView(target_result.root_path),
        )
        sink = attach()
        request = self._runtime.create_plan_request(
            uuid4().hex,
            source_result.root_path,
            target_result.root_path,
            options=_setup_sync_options(canonical),
            source_binding=source_result.binding,
            target_binding=target_result.binding,
            verify_after_execute=canonical.verify_after_execute,
        )

        def publish(receipt, session_id):
            start = TaskStartView(
                claimed_task_id, receipt.request_id, str(session_id)
            )
            return TaskStartOutcome(start, PLAN_KIND, folders)

        return _TaskSubmission(
            PLAN_KIND, request, request.request_id, sink, publish,
            setup=_TaskSetup(PLAN_KIND, (
                _admitted_folder(source_result.binding),
                _admitted_folder(target_result.binding),
            ), canonical),
        )

    def _build_inventory_setup(self, claimed_task_id, attach, admitted) -> _TaskSubmission:
        """The first scan of a task started from one admitted folder."""

        folders = (TaskSetupLocationView(admitted.root_path),)
        sink = attach()
        request_id = uuid4().hex
        request = InventoryRequest(
            request_id=request_id,
            root_path=(
                admitted.root_path
                if admitted.binding.location_id is None
                else None
            ),
            location_id=admitted.binding.location_id,
            selected_mount=admitted.binding.selected_mount,
            ledger_instance=admitted.candidate.ledger_instance,
        )

        def publish(receipt, session_id):
            start = TaskStartView(
                claimed_task_id, receipt.request_id, str(session_id)
            )
            return TaskStartOutcome(start, INVENTORY_KIND, folders)

        return _TaskSubmission(
            INVENTORY_KIND, request, request_id, sink, publish,
            ("inventory", request_id),
            _TaskSetup(INVENTORY_KIND, (_admitted_folder(admitted.binding),), None),
        )

    def start_task_setup_plan(
        self,
        task_id: str,
        source: LocationCandidate,
        target: LocationCandidate,
        options: SetupOptionsView,
        *,
        command_id: str,
        signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | TaskStartOutcome:
        """Attach one fully admitted plan to an exact published blank task."""

        if not callable(delivery_factory):
            raise TypeError("task delivery factory must be callable")

        return self._start_task_session(
            command_id,
            "task-plan",
            signature,
            replay=True,
            task_id=task_id,
            prepare=lambda: self._admit_plan_setup(source, target, options),
            claim=self._mapped_claim(
                lambda: self._lifecycle.begin_task_shell_start(
                    task_id, command_id, "task-plan", signature,
                ),
            ),
            build=self._build_plan_setup,
            delivery_factory=delivery_factory,
        )

    def start_task_comparison(
        self, task_id: str, session_id: str | None, a: str, b: str, record: bool, *,
        retire: bool, command_id: str, signature: tuple[object, ...], delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartOutcome | TaskStartView:
        return self._start_browse(task_id, session_id, COMPARISON_KIND, (a, b), record, retire,
                                  command_id, signature, delivery_factory)

    def start_task_storage(
        self, task_id: str, session_id: str | None, path: str, *,
        retire: bool, command_id: str, signature: tuple[object, ...], delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartOutcome | TaskStartView:
        return self._start_browse(task_id, session_id, STORAGE_KIND, (path,), False, retire,
                                  command_id, signature, delivery_factory)

    def _start_browse(self, task_id, session_id, kind, paths, record, retire, command_id, signature, delivery_factory):
        effect = "task-" + kind

        def claim():
            if session_id is None:
                return self._lifecycle.begin_task_shell_start(task_id, command_id, effect, signature)
            if self._task_setup(task_id)[0].task_kind not in BROWSE_KINDS:
                raise TaskUnavailableError("comparison is unavailable")
            return self._lifecycle.begin_task_replacement(
                task_id, session_id, command_id, effect, signature,
            )

        def build(claimed_task_id, attach, _):
            request = (StorageRequest(uuid4().hex, *paths) if kind == STORAGE_KIND
                       else ComparisonRequest(uuid4().hex, *paths, record))
            family = claimed_task_id if session_id is None else self._task_setup(task_id)[0].comparison_family
            folders = tuple(TaskSetupLocationView(path) for path in paths)

            def publish(receipt, session):
                return TaskStartOutcome(TaskStartView(claimed_task_id, receipt.request_id, str(session)),
                                        kind, folders, record=record)

            setup = _TaskSetup(kind, (), None, request.request_id, family, RecoveryBrowse(paths, record))
            return _TaskSubmission(kind, request, request.request_id, attach(), publish, setup=setup)

        return self._start_task_session(
            command_id, effect, signature, replay=True,
            task_id=task_id if session_id is None else None,
            claim=self._mapped_claim(claim), build=build, delivery_factory=delivery_factory,
            replacement=None if session_id is None else (task_id, session_id, retire),
        )

    def get_task_storage(self, task_id: str, request_id: str) -> StorageSnapshot:
        setup = self._task_setup(task_id)[0]
        if setup.task_kind != STORAGE_KIND or setup.browse_id != request_id:
            raise TaskUnavailableError("Storage is unavailable")
        return self._runtime.get_storage(request_id)

    def get_task_comparison(self, task_id: str, request_id: str) -> ComparisonSnapshot:
        setup = self._task_setup(task_id)[0]
        if setup.task_kind != COMPARISON_KIND or setup.browse_id != request_id:
            raise TaskUnavailableError("comparison is unavailable")
        return self._runtime.get_comparison(request_id)

    def review_task_adoption(self, task_id: str, request_id: str, node_id: str | None, review_id: str) -> AdoptionReview | AdoptionRefusal:
        with self._claims("adoption review"):
            self.get_task_comparison(task_id, request_id)
            return self._runtime.review_adoption(request_id, node_id, review_id)

    def dismiss_task_adoption(self, task_id: str, request_id: str, review_id: str) -> bool:
        # Wait for an admitted preview to publish even if its reply never arrives.
        with self._claims("adoption review"):
            self.get_task_comparison(task_id, request_id)
            return self._runtime.dismiss_adoption(request_id, review_id)

    def commit_task_adoption(self, task_id: str, request_id: str, token: str, direction: str) -> AdoptionResult | AdoptionRefusal:
        with self._claims("adoption"):
            self.get_task_comparison(task_id, request_id)
            return self._runtime.commit_adoption(request_id, token, direction)

    def start_task_setup_inventory(
        self,
        task_id: str,
        root: LocationCandidate,
        *,
        command_id: str,
        signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | TaskStartOutcome:
        """Attach one standalone inventory session to a blank task."""

        if not callable(delivery_factory):
            raise TypeError("task delivery factory must be callable")

        return self._start_task_session(
            command_id,
            "task-inventory",
            signature,
            replay=True,
            task_id=task_id,
            prepare=lambda: _require_admitted_folder(
                self._runtime.admit_location_candidate(root)
            ),
            claim=self._mapped_claim(
                lambda: self._lifecycle.begin_task_shell_start(
                    task_id, command_id, "task-inventory", signature,
                ),
            ),
            build=self._build_inventory_setup,
            delivery_factory=delivery_factory,
        )

    def _inventory_task_mount(
        self, task_id: str, location_id: int, ledger_instance: str,
    ) -> str | None:
        """Resolve a claimed task's location, using a mount only from this ledger."""

        with self._lock:
            captured = self._task_inventory_details.get(task_id)
        details = captured[1] if captured is not None else None
        if details is not None and details.ledger_instance == ledger_instance:
            if details.location_id != location_id:
                raise TaskUnavailableError("inventory location is unavailable")
            return details.resolution.selected_mount

        self._require_location_ledger(location_id, ledger_instance)
        binding = self._task_execution_bindings.get(task_id)
        if binding is None or self.get_task_execution_inventory(
                task_id, binding.request_id, binding.session_id).projection.location_id != location_id:
            raise TaskUnavailableError("inventory location is unavailable")
        return None

    def start_task_inventory_refresh(
        self, task_id: str, request_id: str, *, location_id: int, ledger_instance: str,
        selected_paths: tuple[str, ...], subtree_roots: tuple[str, ...],
        command_id: str, signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView:
        """Attach a fresh location-scoped scan to a released inventory task.

        ``ledger_instance`` is the ledger the caller read ``location_id`` from;
        any other refuses it with ``RememberedLocationReplaced``.
        """

        def build(claimed_task_id, attach, _prepared):
            mount = self._inventory_task_mount(task_id, location_id, ledger_instance)
            fresh_id = uuid4().hex
            request = InventoryRequest(fresh_id, location_id=location_id, ledger_instance=ledger_instance,
                selected_paths=selected_paths, subtree_roots=subtree_roots,
                selected_mount=mount)
            sink = attach()
            return _TaskSubmission(
                INVENTORY_KIND, request, fresh_id, sink,
                lambda receipt, session_id: TaskStartView(
                    claimed_task_id, receipt.request_id, str(session_id)
                ),
                ("inventory", fresh_id),
            )

        return self._start_task_session(
            command_id,
            "task-inventory",
            signature,
            claim=self._mapped_claim(
                lambda: self._lifecycle.begin_task_inventory_refresh(
                    task_id, request_id, command_id, signature,
                ),
            ),
            build=build,
            delivery_factory=delivery_factory,
        )

    def start_task_inventory_integrity(
        self, task_id: str, request_id: str, *, location_id: int, ledger_instance: str,
        selected_paths: tuple[str, ...], mode: str, accept_current_evidence: bool,
        command_id: str, signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView:
        """Start one ordinary integrity session on a released inventory task.

        ``ledger_instance`` is checked as ``start_task_inventory_refresh`` does.
        """
        if mode not in {BASELINE_KIND, VERIFY_KIND, REBASELINE_KIND}:
            raise ValueError("ordinary integrity mode is invalid")
        if type(accept_current_evidence) is not bool or (mode == REBASELINE_KIND and not accept_current_evidence):
            raise ValueError("rebaseline requires explicit acceptance of current evidence")
        if not selected_paths:
            raise ValueError("ordinary integrity requires selected file paths")

        def build(claimed_task_id, attach, _prepared):
            mount = self._inventory_task_mount(task_id, location_id, ledger_instance)
            fresh_id = uuid4().hex
            request = integrity_request(mode, fresh_id, location_id=location_id, ledger_instance=ledger_instance,
                selected_paths=selected_paths, selected_mount=mount,
                accept_current_evidence=accept_current_evidence)
            sink = attach()

            def publish(receipt, session_id):
                self._runtime.retire_inventory_integrity(task_id)
                with self._lock:
                    self._task_integrity_locations[task_id] = location_id
                return TaskStartView(
                    claimed_task_id, receipt.request_id, str(session_id)
                )

            return _TaskSubmission(
                mode, request, fresh_id, sink, publish, ("inventory", fresh_id),
            )

        return self._start_task_session(
            command_id,
            "task-integrity",
            signature,
            claim=self._mapped_claim(
                lambda: self._lifecycle.begin_task_inventory_integrity(
                    task_id, request_id, command_id, signature,
                ),
            ),
            build=build,
            delivery_factory=delivery_factory,
        )

    def _require_location_ledger(self, location_id: int, ledger_instance: str) -> None:
        """Refuse an id of a replaced ledger as that, before its folder is looked up anew."""

        self._runtime.admit_location_candidate(
            LocationCandidate.remembered(location_id, ledger_instance=ledger_instance)
        )

    def read_task_inventory_integrity(self, task_id: str) -> RetainedInventoryIntegrity:
        self._require_open()
        return self._runtime.read_inventory_integrity(task_id)

    def read_task_scan_details(self, task_id: str, request_id: str) -> InventoryDetails | None:
        """What this released scan of the task recorded, or None if nothing."""

        self._require_open()
        with self._lock:
            captured = self._task_inventory_details.get(task_id)
        return captured[1] if captured is not None and captured[0] == request_id else None

    def change_task_inventory_visibility(
        self, task_id: str, request_id: str, *, action: str, location_id: int,
        ledger_instance: str, row_ids: tuple[str, ...], expected_revision: int, command_id: str,
        signature: tuple[object, ...],
    ) -> dict[str, object]:
        """Retain actual conditional outcomes without returning a per-row population.

        ``ledger_instance`` is the ledger the caller read the ids from. Any
        other refuses the command with ``RememberedLocationReplaced``; one that
        replaces it between rows ends the command there, and the result says so.
        """
        if action not in {"acknowledge", "restore"}:
            raise ValueError("inventory visibility action is invalid")
        canonical_rows = tuple(sorted(set(row_ids)))
        intent = (task_id, request_id, action, location_id, canonical_rows, expected_revision, signature)
        with self._lifecycle.command_guard(command_id):
            with self._lock:
                prior = self._visibility_receipts.get(command_id)
                if prior is not None:
                    if type(prior) is not _TaskInventoryVisibilityReceipt or prior.signature != intent:
                        raise CommandIdConflictError("inventory visibility command intent conflicts")
                    assert prior.result is not None
                    return dict(prior.result)
            try:
                claim = self._lifecycle.begin_inventory_visibility(task_id, request_id)
            except LifecycleAssociationError as error:
                raise TaskUnavailableError("inventory visibility is unavailable") from error
            try:
                self._runtime.require_ledger_instance(ledger_instance)
                with self._lock:
                    captured = self._task_inventory_details.get(task_id)
                    binding = self._task_execution_bindings.get(task_id)
                if binding is not None:
                    if self.get_task_execution_inventory(task_id, binding.request_id,
                            binding.session_id).projection.location_id != location_id:
                        raise TaskUnavailableError("inventory location is unavailable")
                elif (captured is None or captured[0] != request_id or captured[1] is None
                        or captured[1].location_id != location_id):
                    raise TaskUnavailableError("inventory publication is not current")
                receipt = _TaskInventoryVisibilityReceipt(task_id, intent, self._runtime.clock.now())
                with self._lock:
                    self._visibility_receipts[command_id] = receipt
                counts = dict.fromkeys(("applied", "noop", "stale", "conflict"), 0)
                change = self._runtime.acknowledge_inventory if action == "acknowledge" else self._runtime.restore_inventory
                incomplete = "partial"
                for row_id in canonical_rows:
                    try:
                        # The receipt above answers every replay of this command
                        # id, so no row's id reaches the ledger twice.
                        disposition = change(_row_command_id(command_id, row_id), location_id,
                                             row_id, changed_at=receipt.changed_at,
                                             replayable=False, ledger_instance=ledger_instance).value
                        counts[disposition] += 1
                    except RememberedLocationReplaced as error:
                        retire_exception_graph(error)
                        incomplete = "ledger-replaced"
                        break
                    except BaseException as error:
                        # The failed row may have committed; only the confirmed prefix is known.
                        retire_exception_graph(error)
                        break
                unresolved = len(canonical_rows) - sum(counts.values())
                result = {"task_id": task_id, "request_id": request_id, "action": action,
                          "expected_revision": expected_revision, "total": len(canonical_rows),
                          **counts, "unresolved_count": unresolved,
                          "disposition": incomplete if unresolved else "completed"}
                with self._lock:
                    receipt.result = result
                return dict(result)
            finally:
                self._lifecycle.end_observation(claim)

    def _task_setup(self, task_id: str) -> tuple[_TaskSetup, str | None]:
        """The task's Setup record and its current plan's request."""

        try:
            return self._lifecycle.task_setup(task_id)
        except LifecycleAssociationError as error:
            raise TaskUnavailableError("task Setup is unavailable") from error

    def _repeated_bindings(
        self, setup: _TaskSetup, request_id: str,
    ) -> tuple[LocationBinding, LocationBinding]:
        """The recorded folders of a reviewed plan, ready to resolve afresh.

        Only a task whose plan is still held can plan again, so that plan is
        required here. Of it, only the mount each side was reviewed at is
        used, and only as one more place to look: a volume mounted in a folder
        has no drive letter to be found by. Which volume and folder it must
        be is the record's.
        """

        request = self._runtime.get_plan(request_id).request
        return tuple(
            LocationBinding(
                folder.volume_id, folder.relative_path,
                reviewed.selected_mount, (reviewed.selected_mount,), False,
            )
            for folder, reviewed in zip(
                setup.folders, (request.source_binding, request.target_binding),
                strict=True,
            )
        )

    def read_task_setup(self, task_id: str) -> TaskSetupView:
        """A started task's kind and options, and whether it can plan again."""

        setup, request_id = self._task_setup(task_id)
        readiness = None
        if setup.task_kind == PLAN_KIND and request_id is not None:
            try:
                bindings = self._repeated_bindings(setup, request_id)
            except KeyError:
                pass  # No plan was produced, or it is gone.
            else:
                source, target = map(self._runtime.resolve_reviewed_location, bindings)
                readiness = PlanAgainReadinessView(
                    _plan_again_state(source.state),
                    tuple(source.candidates),
                    _plan_again_state(target.state),
                    tuple(target.candidates),
                )
        return TaskSetupView(setup.task_kind, setup.options, readiness)

    def admit_task_setup(self, task_id: str) -> TaskSetupDraftView:
        """Find and admit a started task's folders afresh, for an Edit setup draft.

        As applying a preset does: by volume identity alone, so a re-lettered
        volume is found where it is now, and an offline or replaced one is
        not. Nothing of the task changes.
        """

        setup, _request_id = self._task_setup(task_id)
        if setup.task_kind in BROWSE_KINDS:
            raise TaskUnavailableError("Use Browse to change comparison folders.")
        admitted = tuple(
            self._runtime.admit_saved_location(folder.volume_id, folder.relative_path)
            for folder in setup.folders
        )
        source, target, root = (
            (*admitted, None) if setup.task_kind == PLAN_KIND else (None, None, *admitted)
        )
        return TaskSetupDraftView(setup.task_kind, source, target, root, setup.options)

    def start_task_plan_again(
        self,
        old_task_id: str,
        request_id: str,
        *,
        source_mount: str | None,
        target_mount: str | None,
        command_id: str,
        signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | TaskStartOutcome:
        """Create a new plan task from freshly resolved reviewed identities."""

        if not callable(delivery_factory):
            raise TypeError("task delivery factory must be callable")

        def prepare():
            setup, _plan_request_id = self._task_setup(old_task_id)
            source_binding, target_binding = self._repeated_bindings(setup, request_id)
            source = self._runtime.resolve_reviewed_location(
                source_binding,
                selected_mount=source_mount,
            )
            target = self._runtime.resolve_reviewed_location(
                target_binding,
                selected_mount=target_mount,
            )
            refused = next(
                (
                    value
                    for value in (source, target)
                    if value.state is not VolumeResolutionState.RESOLVED
                ),
                None,
            )
            if refused is not None:
                raise SyncPathInputError(
                    refused.detail or _plan_again_state(refused.state)
                )
            assert source.root_path is not None
            assert target.root_path is not None
            return setup, source, target

        def build(claimed_task_id, attach, prepared):
            setup, source, target = prepared
            sink = attach()
            request = self._runtime.create_plan_request(
                uuid4().hex,
                source.root_path,
                target.root_path,
                options=_setup_sync_options(setup.options),
                source_binding=source.binding,
                target_binding=target.binding,
                verify_after_execute=setup.options.verify_after_execute,
            )

            def publish(receipt, session_id):
                start = TaskStartView(
                    claimed_task_id,
                    receipt.request_id,
                    str(session_id),
                )
                return TaskStartOutcome(start, PLAN_KIND, (
                    TaskSetupLocationView(source.root_path),
                    TaskSetupLocationView(target.root_path),
                ))

            return _TaskSubmission(
                PLAN_KIND, request, request.request_id, sink, publish,
                setup=setup,
            )

        return self._start_task_session(
            command_id,
            "task-plan",
            signature,
            replay=True,
            prepare=prepare,
            claim=self._mapped_claim(
                lambda: self._lifecycle.begin_task_start(command_id, signature),
            ),
            build=build,
            delivery_factory=delivery_factory,
        )

    def start_task_replacement(
        self,
        old_task_id: str,
        session_id: str,
        task_kind: str,
        folders: tuple[LocationCandidate, ...] | None,
        options: SetupOptionsView | None,
        *,
        accept_loss: bool,
        retire_plan: bool,
        command_id: str,
        signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | TaskStartOutcome | ExecutionAdmissionView:
        """Start a new task in place of a finished one, whose Close is the caller's.

        ``folders`` and ``options`` are an edited Setup; without folders the
        task's own record is started again, its folders found and admitted
        afresh. With ``retire_plan`` the replaced plan and its selection go
        just before the new session can run. A changed selection that was
        never committed is lost only with ``accept_loss``; without it the
        answer asks for confirmation, as an execution's does.
        """

        if not callable(delivery_factory):
            raise TypeError("task delivery factory must be callable")

        def prepare():
            setup, plan_request_id = self._task_setup(old_task_id)
            if setup.task_kind != task_kind or task_kind in BROWSE_KINDS:
                raise TaskUnavailableError("Setup is unavailable")
            if not accept_loss and plan_request_id is not None:
                with self._lock:
                    state = self._plan_selections.get(plan_request_id)
                    if state is not None and state.phase == "reviewing" and state.user_deselected:
                        raise _DeclinedTaskStart(ExecutionAdmissionView(
                            "confirmation-required", state.revision, state.phase,
                        ))
            if folders is not None:
                return (
                    self._admit_plan_setup(*folders, options) if task_kind == PLAN_KIND
                    else _require_admitted_folder(
                        self._runtime.admit_location_candidate(*folders)
                    )
                )
            admitted = []
            for folder in setup.folders:
                found = self._runtime.admit_saved_location(
                    folder.volume_id, folder.relative_path,
                )
                if found.result is None:
                    raise SyncPathInputError(found.detail or found.state.value)
                admitted.append(found.result)
            if task_kind == PLAN_KIND:
                return (setup.options, *_require_admitted_pair(*admitted))
            return _require_admitted_folder(*admitted)

        kind = "task-plan" if task_kind == PLAN_KIND else "task-inventory"
        return self._start_task_session(
            command_id,
            kind,
            signature,
            replay=True,
            prepare=prepare,
            claim=self._mapped_claim(
                lambda: self._lifecycle.begin_task_replacement(
                    old_task_id, session_id, command_id, kind, signature,
                ),
            ),
            build=(
                self._build_plan_setup if task_kind == PLAN_KIND
                else self._build_inventory_setup
            ),
            delivery_factory=delivery_factory,
            replacement=(old_task_id, session_id, retire_plan),
        )

    def start_plan(
        self,
        source: str,
        target: str,
        *,
        deletion_policy: str | None = None,
        overrides: PlanOptionOverrides | None = None,
        command_id: str | None = None,
    ) -> PlanSession:
        signature = (
            source,
            target,
            deletion_policy,
        ) + (() if overrides is None else (astuple(overrides),))
        with self._lifecycle.command_guard(command_id):
            replay = self._replay_start(
                command_id,
                "plan",
                signature,
            )
            if replay is not None:
                return PlanSession(replay.request_id, replay.session_id)
            source_path, target_path = self._admit_plan_locations(source, target)
            request = self._runtime.create_plan_request(
                uuid4().hex,
                source_path,
                target_path,
                deletion_policy=deletion_policy,
                # Only the CLI gives overrides; other starts keep their call shape.
                **({} if overrides is None else {"overrides": overrides}),
            )
            session_id, _receipt = self._submit_session(
                PLAN_KIND,
                request,
                effect_kind="plan",
                command_id=command_id,
                signature=signature,
                request_id=request.request_id,
            )
            result = PlanSession(request.request_id, str(session_id))
            return result

    def create_task_shell(
        self,
        command_id: str,
        delivery_factory: TaskShellDeliveryFactory,
    ) -> TaskShellView:
        """Create one process-live task without starting domain work."""

        if not callable(delivery_factory):
            raise TypeError("task shell delivery factory must be callable")
        guard = self._lifecycle.command_guard(command_id)
        with guard:
            try:
                claim = self._lifecycle.begin_task_shell(command_id)
            except LifecycleReceiptConflictError:
                raise TaskIntentConflictError(
                    "task command intent conflicts"
                ) from None
            except LifecycleTaskCapacityError as error:
                raise _task_start_error(error) from None
            try:
                delivery_factory(claim.task_id)
                self._lifecycle.complete_task_shell(claim)
                return TaskShellView(claim.task_id)
            except BaseException:
                self._lifecycle.abort_task_shell(claim)
                raise

    @property
    def settings_path(self) -> Path:
        """The ``settings.json`` beside the selected ledger, which may not exist yet."""

        return self._runtime.settings_path

    def read_semantic_settings(self) -> SemanticSettingsView:
        self._require_open()
        return self._runtime.read_semantic_settings()

    def commit_semantic_settings(
        self,
        patch: SemanticSettingsPatchView,
    ) -> SemanticSettingsView:
        self._require_open()
        return self._runtime.commit_semantic_settings(patch)

    def commit_setup_defaults(
        self, patch: SemanticSettingsPatchView,
    ) -> SetupOptionsView:
        self._require_open()
        return self._runtime.commit_setup_defaults(patch)

    def read_settings(self) -> SavedSettingsView:
        self._require_open()
        return self._runtime.read_settings()

    def save_changed_settings(
        self, patch: SemanticSettingsPatchView, *,
        all_details_days: int | None = None, changes_days: int | None = None,
    ) -> SettingsSaveView:
        """Save changed settings only. Equal values write nothing."""

        self._require_open()
        result = self._runtime.save_changed_settings(
            patch, all_details_days=all_details_days, changes_days=changes_days,
        )
        if result.before.auto_prune and not result.after.auto_prune:
            self._reset_prune_status()
        return result

    # Presets (M2-B13a): the runtime owns admission and the store; these pass
    # primitive views through.

    def read_presets(self) -> PresetsView:
        self._require_open()
        return self._runtime.read_presets()

    def probe_presets(self) -> PresetProbeView:
        self._require_open()
        return self._runtime.probe_presets()

    def save_sync_preset(
        self,
        name: str,
        source: LocationCandidate,
        target: LocationCandidate,
        options: SetupOptionsView,
    ) -> PresetChangeView:
        self._require_open()
        return self._runtime.save_sync_preset(name, source, target, options)

    def save_inventory_preset(
        self, name: str, root: LocationCandidate,
    ) -> PresetChangeView:
        self._require_open()
        return self._runtime.save_inventory_preset(name, root)

    def rename_preset(self, name: str, new_name: str) -> PresetChangeView:
        self._require_open()
        return self._runtime.rename_preset(name, new_name)

    def delete_preset(self, name: str) -> PresetChangeView:
        self._require_open()
        return self._runtime.delete_preset(name)

    def reorder_presets(
        self, kind: str, names: tuple[str, ...], from_index: int, to_index: int,
    ) -> PresetChangeView:
        self._require_open()
        return self._runtime.reorder_presets(kind, names, from_index, to_index)

    def recover_presets(self) -> PresetChangeView:
        self._require_open()
        return self._runtime.recover_presets()

    def apply_preset(self, name: str) -> PresetApplicationView:
        self._require_open()
        return self._runtime.apply_preset(name)

    def _review_selection(
        self, request_id: str, expected_revision: int | None,
    ) -> tuple[object, frozenset[str], ExecutionSelection]:
        if expected_revision is not None and type(expected_revision) is not int:
            raise TypeError("expected_revision must be an int or None")
        state, artifact = self._selection_state(request_id)
        with self._lock:
            if self._plan_selections.get(request_id) is not state or (
                expected_revision is not None and state.revision != expected_revision
            ):
                raise ValueError("selection changed since preview")
            return artifact, state.user_deselected, self._selection_decision_locked(state, artifact)

    def get_plan_review(self, request_id: str, *, expected_revision: int | None = None):
        artifact, user_deselected, decision = self._review_selection(request_id, expected_revision)
        return self._runtime.get_plan_review(
            request_id,
            user_deselected=user_deselected,
            expected_artifact=artifact,
            selection_decision=decision,
        )

    def preview_selection(self, request_id: str) -> SelectionPreviewView:
        state, artifact = self._selection_state(request_id)
        with self._lock:
            return self._selection_preview_locked(
                request_id,
                state,
                artifact,
            )

    def apply_selection_request(
        self,
        request_id: str,
        request: SelectionRequest,
        *,
        expected_token: CommitToken | None = None,
    ) -> SelectionPreviewView:
        """Apply one command's selection to an untouched review and return its preview.

        The workflow resolves the request into a deselection, applied as one
        desktop selection mutation. ``SelectionRequestError`` and, with
        ``expected_token``, a plan or ledger ``CommitTokenMismatch`` leave the
        review unchanged.
        """

        if type(request) is not SelectionRequest:
            raise TypeError("selection request must be an exact SelectionRequest")
        if expected_token is not None and type(expected_token) is not CommitToken:
            raise TypeError("expected_token must be a CommitToken or None")
        state, artifact = self._selection_state(request_id)
        with self._lock:
            if state.user_deselected or state.phase != "reviewing":
                raise ValueError("a selection request applies only to an untouched review")
            revision = state.revision
        deselect = self._runtime.resolve_selection(
            request_id,
            request,
            expected_artifact=artifact,
            expected_token=expected_token,
        )
        if not deselect:
            preview = self.preview_selection(request_id)
            if preview.revision != revision:
                raise ValueError("the selection was not applied: conflict")
            return preview
        view = self.mutate_selection(
            request_id, revision, deselect=tuple(sorted(deselect)),
        )
        if view.disposition != "applied":
            raise ValueError(f"the selection was not applied: {view.disposition}")
        return view.preview

    def mutate_selection(
        self,
        request_id: str,
        expected_revision: int,
        *,
        deselect: tuple[str, ...] = (),
        reselect: tuple[str, ...] = (),
        command_id: str | None = None,
        intent_scope_revision: int | None = None,
        intent_highlight_revision: int | None = None,
    ) -> SelectionMutationView:
        if type(expected_revision) is not int:
            raise TypeError("expected_revision must be an int")
        if intent_scope_revision is not None and type(intent_scope_revision) is not int:
            raise TypeError("intent_scope_revision must be an int or None")
        if intent_highlight_revision is not None and type(intent_highlight_revision) is not int:
            raise TypeError("intent_highlight_revision must be an int or None")
        state, artifact = self._selection_state(request_id)
        signature = (
            expected_revision,
            tuple(deselect),
            tuple(reselect),
            intent_scope_revision,
            intent_highlight_revision,
        )
        try:
            claim = self._lifecycle.begin_plan_mutation(
                state.plan_token,
                command_id,
                signature,
            )
        except LifecycleReceiptConflictError as error:
            raise CommandIdConflictError(str(error)) from None
        completed = False
        effect_applied = False
        try:
            with self._lock:
                current = self._plan_selections.get(request_id)
                if current is not state:
                    if current is None:
                        raise KeyError(request_id)
                    return SelectionMutationView(
                        "conflict",
                        current.revision,
                        current.phase,
                        self._selection_preview_locked(
                            request_id,
                            current,
                            current.artifact,
                        ),
                    )
                if claim.replay:
                    response = SelectionMutationView(
                        "noop",
                        state.revision,
                        state.phase,
                        self._selection_preview_locked(
                            request_id,
                            state,
                            artifact,
                        ),
                    )
                elif state.phase != "reviewing":
                    response = SelectionMutationView(
                        "in-flight"
                        if state.phase == "committing"
                        else "frozen",
                        state.revision,
                        state.phase,
                        self._selection_preview_locked(
                            request_id,
                            state,
                            artifact,
                        ),
                    )
                elif expected_revision != state.revision:
                    response = SelectionMutationView(
                        "conflict",
                        state.revision,
                        state.phase,
                        self._selection_preview_locked(
                            request_id,
                            state,
                            artifact,
                        ),
                    )
                else:
                    plan = artifact.plan
                    resolved_deselect = self._resolve_plan_selection_ids(
                        request_id,
                        plan,
                        deselect,
                    )
                    resolved_reselect = self._resolve_plan_selection_ids(
                        request_id,
                        plan,
                        reselect,
                    )
                    next_user_deselected = apply_selection_mutation(
                        plan,
                        state.user_deselected,
                        deselect=frozenset(resolved_deselect),
                        reselect=frozenset(resolved_reselect),
                    )
                    next_decision = derive_execution_selection(
                        plan,
                        user_deselected=next_user_deselected,
                    )
                    state.user_deselected = next_user_deselected
                    state.revision += 1
                    state.selection_decision = next_decision
                    effect_applied = True
                    response = SelectionMutationView(
                        "applied",
                        state.revision,
                        state.phase,
                        self._selection_preview_locked(
                            request_id,
                            state,
                            artifact,
                        ),
                    )
            if self._runtime.get_plan(request_id) is artifact:
                if effect_applied:
                    self._lifecycle.complete_plan_mutation(claim)
                    completed = True
                return response
            current, current_artifact = self._selection_state(request_id)
            with self._lock:
                return SelectionMutationView(
                    "conflict",
                    current.revision,
                    current.phase,
                    self._selection_preview_locked(
                        request_id,
                        current,
                        current_artifact,
                    ),
                )
        finally:
            if not completed:
                self._lifecycle.abandon_plan_mutation(claim)

    def start_execution(
        self,
        request_id: str,
        *,
        verify_after_execute: bool = False,
        expected_revision: int | None = None,
        destructive_acknowledged: bool = False,
        command_id: str | None = None,
        expected_token: CommitToken | None = None,
    ) -> ExecutionSession | ExecutionAdmissionView:
        """Commit and submit one reviewed plan.

        With ``expected_token``, the workflow refuses with
        ``CommitTokenMismatch`` before any session when the plan made now
        is not the one the token was issued for.
        """

        if type(verify_after_execute) is not bool:
            raise TypeError("verify_after_execute must be a bool")
        if expected_revision is not None and type(expected_revision) is not int:
            raise TypeError("expected_revision must be an int or None")
        if type(destructive_acknowledged) is not bool:
            raise TypeError("destructive_acknowledged must be a bool")
        if expected_token is not None and type(expected_token) is not CommitToken:
            raise TypeError("expected_token must be a CommitToken or None")
        with self._lifecycle.command_guard(command_id):
            return self._start_execution_once(
                request_id,
                verify_after_execute=verify_after_execute,
                expected_revision=expected_revision,
                destructive_acknowledged=destructive_acknowledged,
                command_id=command_id,
                expected_token=expected_token,
            )

    def issue_commit_token(
        self, request_id: str, *, expected_revision: int | None = None,
    ) -> CommitToken:
        """Return the workflow's commit token for the current review."""

        artifact, user_deselected, decision = self._review_selection(request_id, expected_revision)
        return self._runtime.issue_commit_token(
            request_id,
            user_deselected=user_deselected,
            expected_artifact=artifact,
            selection_decision=decision,
        )

    def start_task_execution(
        self,
        task_id: str,
        request_id: str,
        *,
        expected_revision: int,
        destructive_acknowledged: bool,
        command_id: str,
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | ExecutionAdmissionView:
        """Commit one reviewed selection and attach execution to its task."""

        if type(expected_revision) is not int:
            raise TypeError("expected_revision must be an int")
        if type(destructive_acknowledged) is not bool:
            raise TypeError("destructive_acknowledged must be a bool")
        if not callable(delivery_factory):
            raise TypeError("delivery_factory must be callable")
        signature = (
            request_id,
            expected_revision,
            destructive_acknowledged,
        )

        execution = _ExecutionAdmission()

        def build(claimed_task_id, attach, _prepared):
            decision = self._freeze_execution(
                execution, request_id, expected_revision, destructive_acknowledged,
                task=True,
            )
            if isinstance(decision, ExecutionAdmissionView):
                return decision
            state = execution.selection
            assert state is not None
            artifact = state.artifact
            sink = attach()
            request = self._runtime.commit_plan(
                request_id,
                verify_after_execute=artifact.request.verify_after_execute,
                user_deselected=state.user_deselected,
                expected_artifact=artifact,
                selection_decision=decision,
            )
            run_id = str(request.execution_set.run_id)

            def publish(receipt, session_id):
                return TaskStartView(
                    claimed_task_id, receipt.request_id, receipt.session_id
                )

            return _TaskSubmission(
                EXECUTION_KIND, request, run_id, sink, publish,
                ("execution", run_id),
            )

        return self._start_task_session(
            command_id,
            "task-execution",
            signature,
            claim=self._mapped_claim(
                lambda: self._lifecycle.begin_task_followup(
                    task_id, request_id, command_id, "task-execution", signature,
                ),
            ),
            build=build,
            delivery_factory=delivery_factory,
            execution=execution,
        )

    def get_plan_projection(
        self,
        request_id: str,
    ) -> tuple[PlanProjection, _PlanSelectionSummary, str, str]:
        """Return one immutable projection bound to the current plan artifact."""

        state, artifact = self._selection_state(request_id)
        result, user_deselected = self._project_plan(request_id, state, artifact)
        summary = result[1]
        if self._runtime.get_plan(request_id) is not artifact:
            raise ValueError("plan changed before review projection")
        with self._lock:
            if (
                self._plan_selections.get(request_id) is not state
                or state.user_deselected != user_deselected
                or state.revision != summary.revision
                or state.phase != summary.state
            ):
                raise ValueError("selection changed before review projection")
        return result

    def _project_plan(self, request_id, state, artifact, check=None):
        with self._lock:
            user_deselected = state.user_deselected
            decision = self._selection_decision_locked(state, artifact)
            summary = _PlanSelectionSummary(
                revision=state.revision,
                state=state.phase,
                requires_destructive_confirmation=(
                    decision.requires_destructive_confirmation
                ),
                irreversible_update_count=decision.irreversible_update_count,
                destructive_operation_count=decision.destructive_operation_count,
                irreversible_operation_count=decision.irreversible_operation_count,
                destructive_operation_counts=MappingProxyType(
                    {
                        "update": decision.destructive_operation_counts.update,
                        "move_update": decision.destructive_operation_counts.move_update,
                        "trash": decision.destructive_operation_counts.trash,
                        "delete": decision.destructive_operation_counts.delete,
                    }
                ),
                required_bytes=decision.required_bytes,
            )
        projection = build_plan_projection(
            request_id,
            artifact,
            user_deselected=user_deselected,
            selection_decision=decision, checkpoint=check,
        )
        return (
            projection,
            summary,
            artifact.request.source_path,
            artifact.request.target_path,
        ), user_deselected

    def get_plan_selection_phase(self, request_id: str, expected_revision: int) -> str:
        """Project the phase of a cached review without rebuilding its selection."""
        with self._lock:
            state = self._plan_selections.get(request_id)
            if state is None or state.revision != expected_revision:
                raise TaskUnavailableError("reviewed selection is no longer current")
            return state.phase

    def get_plan_selection_membership(
        self,
        request_id: str,
        expected_revision: int,
    ) -> frozenset[str]:
        """Return the workflow-owned membership for one exact review revision."""

        if type(expected_revision) is not int:
            raise TypeError("expected_revision must be an int")
        state, artifact = self._selection_state(request_id)
        with self._lock:
            if (
                self._plan_selections.get(request_id) is not state
                or state.artifact is not artifact
                or state.revision != expected_revision
            ):
                raise ValueError("selection changed before membership read")
            return self._selection_decision_locked(state, artifact).selection

    def recover_task_execution(
        self,
        task_id: str,
        request_id: str,
        *,
        expected_revision: int,
        destructive_acknowledged: bool,
        command_id: str,
    ) -> TaskStartView | None:
        """Read an admitted execution receipt without starting new work."""

        signature = (
            request_id,
            expected_revision,
            destructive_acknowledged,
        )
        with self._lifecycle.command_guard(command_id):
            try:
                receipt = self._lifecycle.replay_start(
                    command_id,
                    "task-execution",
                    signature,
                )
            except LifecycleReceiptConflictError:
                raise TaskIntentConflictError(
                    "task command intent conflicts"
                ) from None
        if receipt is None:
            return None
        if receipt.task_id != task_id:
            raise LifecycleAssociationError(
                "task execution receipt changed its task"
            )
        return TaskStartView(task_id, receipt.request_id, receipt.session_id)

    def _start_execution_once(
        self,
        request_id: str,
        *,
        verify_after_execute: bool,
        expected_revision: int | None,
        destructive_acknowledged: bool,
        command_id: str | None,
        expected_token: CommitToken | None,
    ) -> ExecutionSession | ExecutionAdmissionView:
        signature = (
            request_id,
            verify_after_execute,
            expected_revision,
            destructive_acknowledged,
        ) + (() if expected_token is None else (expected_token.encode(),))
        replay = self._replay_start(
            command_id,
            "execution",
            signature,
        )
        if replay is not None:
            return ExecutionSession(replay.request_id, replay.session_id)

        execution = _ExecutionAdmission()
        decision = self._freeze_execution(
            execution, request_id, expected_revision, destructive_acknowledged,
            task=False, expected_token=expected_token,
        )
        if isinstance(decision, ExecutionAdmissionView):
            return decision
        try:
            state = execution.selection
            assert state is not None
            request = self._runtime.commit_plan(
                request_id,
                verify_after_execute=verify_after_execute,
                user_deselected=state.user_deselected,
                expected_artifact=state.artifact,
                selection_decision=decision,
                expected_token=expected_token,
            )
            self._submit_session(
                EXECUTION_KIND,
                request,
                effect_kind="execution",
                command_id=command_id,
                signature=signature,
                request_id=str(request.execution_set.run_id),
                detail_owner=(
                    "execution",
                    str(request.execution_set.run_id),
                ),
                execution=execution,
            )
            assert execution.session is not None
            return execution.session
        finally:
            self._settle_execution(execution)

    def _freeze_execution(
        self,
        execution: _ExecutionAdmission,
        request_id: str,
        expected_revision: int | None,
        destructive_acknowledged: bool,
        *,
        task: bool,
        expected_token: CommitToken | None = None,
    ) -> ExecutionSelection | ExecutionAdmissionView:
        if self._recovery is not None:
            if self._recovery.unsaved(request_id):
                raise RecoveryRefused("An unsaved plan cannot execute.")
            if not task and request_id in self._lifecycle.request_tasks((request_id,)):
                raise RecoveryRefused("Execute this plan from its desktop task.")
        state, artifact = self._selection_state(request_id)
        with self._lock:
            if self._plan_selections.get(request_id) is not state:
                raise ValueError("plan changed before execution")
            if state.phase == "committing":
                return ExecutionAdmissionView("in-flight", state.revision, state.phase)
            if state.phase in ("committed", "save_uncertain"):
                return ExecutionAdmissionView(
                    "frozen", state.revision, state.phase, state.execution_session
                )
            if expected_revision is None:
                conflict = state.revision != 0 or bool(state.user_deselected)
            else:
                conflict = expected_revision != state.revision
            if conflict:
                return ExecutionAdmissionView("conflict", state.revision, state.phase)
            if task and not artifact.verdict.ok:
                return ExecutionAdmissionView(
                    "preflight-refused", state.revision, state.phase,
                    refusal=ExecutionRefusalView("preflight", tuple(dict.fromkeys(
                        refusal.code.value for refusal in artifact.verdict.refusals
                    ))),
                )
            decision = self._selection_decision_locked(state, artifact)
            # A token is compared first, so an emptied plan names its change.
            if not decision.selection and expected_token is None:
                raise ValueError("Nothing is selected to synchronize")
            if decision.requires_destructive_confirmation and not destructive_acknowledged:
                return ExecutionAdmissionView(
                    "confirmation-required", state.revision, state.phase
                )
            execution.selection = state
            state.phase = "committing"
            return decision

    def _settle_execution(self, execution: _ExecutionAdmission) -> None:
        state = execution.selection
        if state is None:
            return
        with self._lock:
            if self._plan_selections.get(state.plan_token.request_id) is state:
                state.execution_session = execution.session
                state.phase = (
                    "committed" if execution.session is not None
                    else "save_uncertain" if execution.save_uncertain else "reviewing"
                )

    def start_inventory(
        self,
        *,
        root_path: str | None = None,
        location_id: int | None = None,
        selected_paths: tuple[str, ...] = (),
        selected_mount: str | None = None,
        selected_ids: tuple[str, ...] | None = None,
        command_id: str | None = None,
    ) -> LocationSession:
        signature = (
            root_path,
            location_id,
            tuple(selected_paths),
            selected_mount,
            _canonical_id_gesture(selected_ids),
        )
        with self._lifecycle.command_guard(command_id):
            replay = self._replay_start(
                command_id,
                INVENTORY_KIND,
                signature,
            )
            if replay is not None:
                return LocationSession(replay.request_id, replay.session_id)
            subtree_roots: tuple[str, ...] = ()
            if selected_ids is not None:
                selected_paths, subtree_roots = self._resolve_location_ids(
                    location_id,
                    selected_ids,
                    recursive=True,
                )
            request_id = uuid4().hex
            request = InventoryRequest(
                request_id=request_id,
                root_path=root_path,
                location_id=location_id,
                selected_paths=selected_paths,
                selected_mount=selected_mount,
                subtree_roots=subtree_roots,
            )
            result = self._start_location(
                INVENTORY_KIND,
                request_id,
                request,
                command_id=command_id,
                signature=signature,
            )
            return result

    def start_baseline(
        self,
        *,
        root_path: str | None = None,
        location_id: int | None = None,
        selected_paths: tuple[str, ...] = (),
        selected_mount: str | None = None,
        selected_ids: tuple[str, ...] | None = None,
        command_id: str | None = None,
    ) -> LocationSession:
        return self._start_integrity(
            BASELINE_KIND,
            root_path=root_path,
            location_id=location_id,
            selected_paths=selected_paths,
            selected_mount=selected_mount,
            selected_ids=selected_ids,
            command_id=command_id,
        )

    def start_verify(
        self,
        *,
        root_path: str | None = None,
        location_id: int | None = None,
        selected_paths: tuple[str, ...] = (),
        selected_mount: str | None = None,
        selected_ids: tuple[str, ...] | None = None,
        command_id: str | None = None,
        ledger_instance: str | None = None,
    ) -> LocationSession:
        """``ledger_instance`` is the ledger the caller read ``location_id`` from, if it did."""

        return self._start_integrity(
            VERIFY_KIND,
            root_path=root_path,
            location_id=location_id,
            selected_paths=selected_paths,
            selected_mount=selected_mount,
            selected_ids=selected_ids,
            command_id=command_id,
            ledger_instance=ledger_instance,
        )

    def start_rebaseline(
        self,
        *,
        root_path: str | None = None,
        location_id: int | None = None,
        selected_paths: tuple[str, ...] = (),
        selected_mount: str | None = None,
        selected_ids: tuple[str, ...] | None = None,
        command_id: str | None = None,
        accept_current_evidence: bool = False,
    ) -> LocationSession:
        self._require_open()
        if selected_ids is None and not selected_paths:
            raise ValueError("rebaseline requires an explicit selected scope")
        if type(accept_current_evidence) is not bool:
            raise TypeError("accept_current_evidence must be a boolean")
        if not accept_current_evidence:
            raise ValueError("rebaseline requires explicit current-evidence acceptance")
        return self._start_integrity(
            REBASELINE_KIND,
            accept_current_evidence=accept_current_evidence,
            root_path=root_path,
            location_id=location_id,
            selected_paths=selected_paths,
            selected_mount=selected_mount,
            selected_ids=selected_ids,
            command_id=command_id,
        )

    def save_plan(self, artifact: object) -> None:
        self._require_open()
        self._runtime.save_plan(artifact)
        request_id = artifact.request.request_id
        plan_token = self._lifecycle.require_plan(request_id)
        with self._lock:
            prior = self._plan_selections.get(request_id)
            if prior is None:
                self._plan_selections[request_id] = _PlanSelectionState(
                    artifact,
                    plan_token,
                )
            elif prior.artifact is not artifact:
                self._plan_selections[request_id] = _PlanSelectionState(
                    artifact,
                    prior.plan_token,
                    revision=prior.revision + 1,
                )

    def get_plan(self, request_id: str) -> object:
        self._require_open()
        return self._runtime.get_plan(request_id)

    def drop_plan(self, request_id: str) -> None:
        self._require_open()
        try:
            plan_token = self._lifecycle.require_plan(request_id)
        except LifecycleAssociationError:
            plan_token = None
        stale_selection = None
        if plan_token is None:
            with self._lock:
                stale_selection = self._plan_selections.get(request_id)
        retirement = (
            None
            if plan_token is None
            else self._lifecycle.begin_plan_retirement(plan_token)
        )
        if plan_token is not None and retirement is None:
            return
        try:
            self._runtime.drop_plan(request_id)
        except BaseException:
            if retirement is not None:
                self._lifecycle.abandon_plan_retirement(retirement)
            raise
        if retirement is not None:
            self._drop_exact_plan_selection(retirement.token)
            self._lifecycle.complete_plan_retirement(retirement)
        elif stale_selection is not None:
            with self._lock:
                if self._plan_selections.get(request_id) is stale_selection:
                    self._plan_selections.pop(request_id, None)

    def get_session(self, session_id: str) -> SessionRecordView:
        return session_record_view(self._dispatcher.get(session_id))

    def run_when_idle(self, operation: Callable[[], None], *, collection: bool = False) -> bool:
        """Run host maintenance after all sessions release, excluding new admission."""

        with self._prune_gate if collection else nullcontext():
            if collection and self._pruning:
                self._pending_collection = operation
                return False
            if not self._lifecycle.begin_idle_maintenance():
                return False
        try:
            operation()
        finally:
            self._lifecycle.end_idle_maintenance()
        return True

    def observe(self, session_id: str, sink: SessionSink) -> SessionRecordView:
        self._require_open()
        claim = self._lifecycle.begin_observation(session_id)
        return self._complete_observation_call(
            claim,
            lambda: self._observer.observe(session_id, sink),
        )

    def reobserve(
        self,
        session_id: str,
        sink: SessionSink,
        from_sequence: int,
    ) -> SessionRecordView:
        self._require_open()
        return self._reobserve_session(session_id, sink, from_sequence)

    def reobserve_task(
        self,
        task_id: str,
        session_id: str,
        sink: TaskDeliverySink,
        from_sequence: int,
    ) -> SessionRecordView:
        try:
            return self._reobserve_session(
                session_id,
                sink,
                from_sequence,
                task_id=task_id,
            )
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None

    def unsubscribe(self, session_id: str) -> None:
        try:
            claim = self._lifecycle.begin_observation(session_id)
        except LifecycleAssociationError:
            return
        try:
            self._observer.release(session_id)
        finally:
            self._lifecycle.end_observation(claim)

    def wait(self, session_id: str) -> SessionRecordView:
        return self._observer.wait(session_id)

    def cancel(self, session_id: str) -> ControlView:
        if not self._has_live_association(session_id):
            return self._missing_control_view(session_id)
        return _control_view(self._dispatcher.cancel(session_id))

    def pause(self, session_id: str) -> ControlView:
        if not self._has_live_association(session_id):
            return self._missing_control_view(session_id)
        return _control_view(self._dispatcher.pause(session_id))

    def resume(self, session_id: str) -> ControlView:
        if not self._has_live_association(session_id):
            return self._missing_control_view(session_id)
        return _control_view(self._dispatcher.resume(session_id))

    def close_session(self, session_id: str) -> None:
        try:
            self._settle_session(
                session_id,
                task_id=None,
                retire_plan=False,
            )
        except LifecycleAssociationError:
            raise SessionNotFound(session_id) from None

    def release_task_session(
        self,
        task_id: str,
        session_id: str,
        delivery: TaskTerminalDelivery,
    ) -> TaskSessionReleaseView:
        if type(delivery) is not TaskTerminalDelivery:
            raise TypeError("task terminal delivery is invalid")
        try:
            self._settle_session(
                session_id,
                task_id=task_id,
                retire_plan=False,
                delivery=delivery,
            )
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None
        return TaskSessionReleaseView(task_id, session_id)

    def cancel_task_session(self, task_id: str, session_id: str) -> ControlView:
        try:
            self._lifecycle.require_session(session_id, task_id=task_id)
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None
        return _control_view(self._dispatcher.cancel(session_id))

    def pause_task_session(self, task_id: str, session_id: str) -> ControlView:
        try:
            self._lifecycle.require_session(session_id, task_id=task_id)
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None
        return _control_view(self._dispatcher.pause(session_id))

    def resume_generation(self) -> int:
        return self._dispatcher.resume_generation()

    def resume_task_session(
        self, task_id: str, session_id: str, *, generation: int | None = None,
    ) -> ControlView:
        try:
            self._lifecycle.require_session(session_id, task_id=task_id)
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None
        return _control_view(self._dispatcher.resume(session_id, generation=generation))

    def pause_all_task_sessions(self) -> BulkControlView:
        """Pause or hold every live session at once (every desktop session is a task's).

        May block behind a wedged audit writer; callers run it off responsive threads.
        """

        self._require_bulk_control_open()
        return _bulk_control_view(self._dispatcher.pause_all())

    def resume_all_task_sessions(self, *, generation: int | None = None) -> BulkControlView:
        """Release every paused session in admission order; see ``pause_all_task_sessions``."""

        self._require_bulk_control_open()
        return _bulk_control_view(self._dispatcher.resume_all(generation=generation))

    def cancel_all_task_sessions(self, *, skipped=None) -> BulkControlView:
        """Request cancellation of every live session at once; see ``pause_all_task_sessions``.

        Database maintenance is no session, so a running restore is left alone.
        """

        self._require_bulk_control_open()
        if skipped is None:
            return _bulk_control_view(self._dispatcher.cancel_all())
        return _bulk_control_view(self._dispatcher.cancel_all(skipped=skipped))

    def local_blocker(self, session_id: str) -> str | None:
        return self._dispatcher.local_blocker(session_id)

    def wait_task_settlement(self, session_id: str) -> None:
        self._dispatcher.wait_settlement(session_id)

    def _require_bulk_control_open(self) -> None:
        with self._lock:
            if self._closed:
                raise TaskUnavailableError("task is unavailable")

    def close_restored_task(
        self, task_id: str, prior_session_id: str, detach: TaskDetach,
    ) -> TaskShellView:
        def retire() -> None:
            # A previous process has no live session or review left to clean up.
            assert self._recovery is not None
            self._recovery.retire(task_id, prior_session_id, cleaned=True)

        try:
            self._lifecycle.close_restored_task(task_id, prior_session_id, retire)
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None
        self._drop_task(task_id, detach)
        return TaskShellView(task_id)

    def close_task_shell(self, task_id: str, detach: TaskDetach) -> TaskShellView:
        if not callable(detach):
            raise TypeError("task detach must be callable")
        try:
            self._lifecycle.close_task_shell(task_id)
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None
        self._drop_task(task_id, detach)
        return TaskShellView(task_id)

    def close_task(
        self,
        task_id: str,
        session_id: str,
        delivery: TaskTerminalDelivery,
        detach: TaskDetach,
    ) -> TaskCloseView:
        if type(delivery) is not TaskTerminalDelivery:
            raise TypeError("task terminal delivery is invalid")
        try:
            self._settle_session(
                session_id,
                task_id=task_id,
                retire_plan=True,
                delivery=delivery,
                detach=detach,
            )
        except LifecycleAssociationError:
            raise TaskUnavailableError("task is unavailable") from None
        return TaskCloseView(task_id, session_id)

    def _drop_task(self, task_id: str, detach: TaskDetach) -> None:
        """Detach the adapter, free the slot, then retire per-task service state."""

        detach()
        self._lifecycle.release_task_slot(task_id)
        self._runtime.retire_inventory_integrity(task_id)
        self._runtime.retire_captured_execution_review(task_id)
        with self._lock:
            self._task_execution_bindings.pop(task_id, None)
            self._task_inventory_details.pop(task_id, None)
            self._task_integrity_locations.pop(task_id, None)
            for command_id, receipt in tuple(self._visibility_receipts.items()):
                if type(receipt) is _TaskInventoryVisibilityReceipt and receipt.task_id == task_id:
                    self._visibility_receipts.pop(command_id, None)

    def get_execution_details(self, run_id: str):
        self._require_open()
        return self._runtime.get_execution_details(run_id)

    def read_execution_evidence(
        self,
        run_token: str,
        subjects: tuple[ExecutionEvidenceSubject, ...],
    ) -> ExecutionEvidenceWindow:
        self._require_open()
        return self._runtime.read_execution_evidence(run_token, subjects)

    def read_live_execution_evidence(
        self, request_id: str, session_id: str, operation_ids: tuple[str, ...],
    ) -> ExecutionEvidenceWindow:
        """Read copy receipts for this Plan's one committed execution."""
        self._require_open()
        with self._lock:
            state = self._plan_selections.get(request_id)
            if (state is None or state.phase != "committed"
                    or state.execution_session is None
                    or state.execution_session.session_id != session_id):
                raise TaskUnavailableError("live execution evidence is unavailable")
            run_id = state.execution_session.run_id
            artifact = state.artifact
            decision = require_derived_execution_selection(
                state.selection_decision, plan=artifact.plan, user_deselected=state.user_deselected,
            )
        return self._runtime.read_live_execution_evidence(
            run_id, operation_ids, plan=artifact.plan, selection=decision.selection,
            ledger_instance=artifact.request.ledger_instance_id,
        )

    def read_task_execution_summary(self, task_id: str) -> RetainedExecutionSummary:
        self._require_open()
        return self._runtime.read_task_execution_summary(task_id)

    def read_task_execution_items(
        self, task_id: str, operation_ids: tuple[str, ...]
    ) -> RetainedExecutionItemWindow:
        self._require_open()
        return self._runtime.read_task_execution_items(task_id, operation_ids)

    def read_task_integrity_items(
        self, task_id: str, operation_ids: tuple[str, ...]
    ) -> RetainedIntegrityItemWindow:
        self._require_open()
        return self._runtime.read_task_integrity_items(task_id, operation_ids)

    def read_task_execution_evidence(
        self, task_id: str, operation_ids: tuple[str, ...]
    ) -> ExecutionEvidenceWindow:
        self._require_open()
        return self._runtime.read_task_execution_evidence(task_id, operation_ids)

    def get_inventory_details(self, request_id: str) -> InventoryDetailsView:
        return self.get_inventory_details_with_instance(request_id)[0]

    def get_inventory_details_with_instance(self, request_id: str) -> tuple[InventoryDetailsView, str | None]:
        """Keep the scan's ledger alongside its details for subsequent reads by id."""

        self._require_open()
        details = self._runtime.get_inventory_details(request_id)
        return _inventory_details_view(details), details.ledger_instance

    def get_task_inventory_projection(
        self, task_id: str, request_id: str,
    ) -> tuple[InventoryProjection, InventoryDetails]:
        self._require_open()
        with self._lock:
            captured = self._task_inventory_details.get(task_id)
        if captured is None or captured[1] is None:
            raise TaskUnavailableError("inventory details are unavailable")
        details = captured[1]
        if details.location_id is None:
            raise TaskUnavailableError("inventory location is unavailable")
        if captured[0] != request_id:
            # The last run published nothing; if that is because the ledger was
            # replaced, asking again never helps.
            self._runtime.require_ledger_instance(details.ledger_instance)
            raise TaskUnavailableError("inventory details are unavailable")
        rows = self._runtime.list_inventory(details.location_id)
        self._runtime.require_ledger_instance(details.ledger_instance)
        resolved = details.resolution
        root = ShellPath(resolved.root_path or resolved.binding.volume_relative_path,
                         resolved.binding.volume_id, resolved.selected_mount)
        return build_inventory_projection(details.location_id, rows, details.warnings, root=root), details

    def get_held_inventory(self, task_id: str, ledger_instance: str) -> InventoryPublication:
        with self._lock:
            location = self._task_integrity_locations[task_id]
        self._runtime.require_ledger_instance(ledger_instance)
        rows = self._runtime.list_inventory(location)
        self._runtime.require_ledger_instance(ledger_instance)
        folder = self._task_setup(task_id)[0].folders[-1]
        root = ShellPath(folder.relative_path, folder.volume_id)
        return InventoryPublication(build_inventory_projection(location, rows, root=root), None, None, ledger_instance)

    def get_task_execution_inventory(
        self, task_id: str, request_id: str, session_id: str,
        *, ledger_instance: str | None = None,
    ) -> InventoryPublication:
        """The execution target's current rows, looked up by path.

        ``ledger_instance`` is the ledger the caller's earlier view was read
        from: if another replaced it and holds no such target, the refusal is
        ``RememberedLocationReplaced``.
        """

        self._require_open()
        with self._lock:
            state = self._plan_selections.get(request_id)
            if (state is None or state.phase != "committed"
                    or state.execution_session is None
                    or state.execution_session.session_id != session_id):
                raise TaskUnavailableError("execution inventory is unavailable")
            token = state.plan_token
            binding = RetainedExecutionBinding(task_id, request_id, token.identity,
                session_id, state.execution_session.run_id)
            plan = state.artifact.plan
        try:
            publication = self._runtime.read_execution_inventory(binding, plan)
        except KeyError as error:
            if ledger_instance is not None:
                self._runtime.require_ledger_instance(ledger_instance)
            raise TaskUnavailableError("execution target inventory is unavailable") from error
        with self._lock:
            captured = self._task_inventory_details.get(task_id)
        details = None if captured is None else captured[1]
        if (details is not None and details.ledger_instance == publication.ledger_instance
                and details.location_id == publication.projection.location_id):
            return replace(publication, scan_details=details)
        return publication

    def read_task_copied_paths(self, task_id: str) -> tuple[str, ...]:
        self._require_open()
        with self._lock:
            binding = self._task_execution_bindings.get(task_id)
        if binding is None:
            raise TaskUnavailableError("original execution is unavailable")
        return self._runtime.read_copied_paths(binding)

    def read_inventory_checksums(
        self, location_id: int, row_ids: tuple[str, ...], *, ledger_instance: str,
    ) -> InventoryChecksums:
        self._require_open()
        return self._runtime.read_inventory_checksums(location_id, row_ids, ledger_instance=ledger_instance)

    def read_inventory_detail(
        self, location_id: int, row_id: str, *, ledger_instance: str,
    ) -> dict[str, object] | None:
        """One row by ids read from ``ledger_instance``; any other refuses them
        with ``RememberedLocationReplaced``."""

        self._require_open()
        row = self._runtime.read_inventory_row(location_id, row_id)
        self._runtime.require_ledger_instance(ledger_instance)
        return None if row is None else inventory_current_detail(row)

    def _capture_task_inventory_details(self, work, task_id: str | None) -> None:
        if task_id is None or work.detail_owner is None:
            return
        kind = self._lifecycle.settlement_binding(work).kind
        if kind not in {"task-inventory", "task-integrity"}:
            return
        request_id = work.detail_owner[1]
        with self._lock:
            if self._task_inventory_details.get(task_id, (None,))[0] == request_id:
                return
        try:
            details = self._runtime.get_inventory_details(request_id)
        except KeyError:
            details = None
        with self._lock:
            previous = self._task_inventory_details.get(task_id)
            if ((details is None or details.location_id is None) and previous is not None
                    and previous[1] is not None and previous[1].location_id is not None):
                # Retain the last location/mount hint for fresh retry.
                # The original request id prevents publishing a refused scan as
                # current. A check that recorded no scan leaves the earlier one
                # published, so that it can run again: the details still name it.
                if kind == "task-integrity":
                    self._task_inventory_details[task_id] = (request_id, previous[1])
                return
            self._task_inventory_details[task_id] = (request_id, details)

    def list_inventory(
        self,
        location_id: int,
        selected_paths: tuple[str, ...] = (),
    ) -> tuple[InventoryRowView, ...]:
        self._require_open()
        return tuple(
            inventory_row_view(row)
            for row in self._runtime.list_inventory(
                location_id,
                selected_paths,
            )
        )

    def mapping_ids_for_location(self, location_id: int) -> tuple[str, ...]:
        self._require_open()
        return tuple(
            str(mapping_id)
            for mapping_id in self._runtime.mapping_ids_for_location(
                location_id
            )
        )

    def list_unacknowledged_missing(
        self,
        location_id: int,
    ) -> tuple[InventoryRowView, ...]:
        self._require_open()
        return tuple(
            inventory_row_view(row)
            for row in self._runtime.list_unacknowledged_missing(location_id)
        )

    def list_inventory_page(
        self,
        location_id: int,
        *,
        limit: int,
        after_row_id: str | None = None,
        missing: bool = False,
        acknowledged: bool = False,
    ) -> InventoryRowPageView:
        """One page of a location's ledger rows by path; reads no root and writes nothing."""

        self._require_open()
        return self._runtime.list_inventory_page(
            location_id, limit=limit, after_row_id=after_row_id,
            missing=missing, acknowledged=acknowledged,
        )

    def read_ledger_instance(self) -> str:
        """The open ledger's instance; read it before the ids it is to vouch for."""

        self._require_open()
        return self._runtime.read_ledger_instance()

    def require_ledger_instance(self, expected: str) -> None:
        """After reading by id, check the ledger before publishing the results."""

        self._require_open()
        self._runtime.require_ledger_instance(expected)

    def missing_row_scope(
        self,
        location_id: int,
        paths: tuple[str, ...] = (),
        *,
        whole_location: bool = False,
    ) -> MissingRowScope:
        """Check the scope of a visibility change by path-key ranges; writes nothing."""

        self._require_open()
        return self._runtime.missing_row_scope(
            location_id, paths, whole_location=whole_location,
        )

    def change_missing_visibility(
        self,
        action: str,
        location_id: int,
        paths: tuple[str, ...] = (),
        *,
        whole_location: bool = False,
        changed_at: datetime,
        ledger_instance: str | None = None,
    ) -> MissingVisibilityCounts:
        """Acknowledge or restore missing rows at or under ``paths``, in pages.

        Unlike ``acknowledge_inventory``, it names rows by path, reads no
        whole location and takes no caller command id: each call is a new
        change under a fresh id. A failure can leave earlier rows changed.
        ``ledger_instance`` is the ledger the caller checked the scope in; one
        that replaces it ends the change with ``RememberedLocationReplaced``.
        """

        self._require_open()
        return self._runtime.change_missing_visibility(
            action, location_id, paths, whole_location=whole_location,
            command_id=uuid4().hex, changed_at=changed_at, ledger_instance=ledger_instance,
        )

    def list_stale_inventory(
        self,
        location_id: int,
        verified_before: datetime,
    ) -> tuple[InventoryRowView, ...]:
        self._require_open()
        return tuple(
            inventory_row_view(row)
            for row in self._runtime.list_stale_inventory(
                location_id,
                verified_before,
            )
        )

    def acknowledge_inventory(
        self,
        command_id: str,
        location_id: int,
        row_ids: tuple[str, ...],
        *,
        changed_at: datetime,
    ) -> tuple[InventoryDispositionView, ...]:
        self._require_open()
        return self._change_inventory_visibility(
            "acknowledge",
            command_id,
            location_id,
            row_ids,
            changed_at,
        )

    def restore_inventory(
        self,
        command_id: str,
        location_id: int,
        row_ids: tuple[str, ...],
        *,
        changed_at: datetime,
    ) -> tuple[InventoryDispositionView, ...]:
        self._require_open()
        return self._change_inventory_visibility(
            "restore",
            command_id,
            location_id,
            row_ids,
            changed_at,
        )

    def list_history(
        self, limit: int = 50, *, read_ledger: bool = True,
    ) -> tuple[HistoryRunSummaryView, ...]:
        self._require_open()
        return self._runtime.list_history(limit, read_ledger=read_ledger)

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
        """Run summaries newest first, by kind and start time, continued by cursor."""

        self._require_open()
        return self._runtime.list_history_page(
            limit, activity_kind=activity_kind, since=since, until=until, after=after,
            read_ledger=read_ledger,
        )

    def get_history_summary(
        self, run_token: str, *, read_ledger: bool = True,
    ) -> HistoryRunSummaryView:
        self._require_open()
        return self._runtime.get_history_summary(run_token, read_ledger=read_ledger)

    def save_history_note(
        self, run_token: str, expected: str | None, note: str | None,
    ) -> HistoryNoteSaveView:
        """Save or remove a run's note unless it is no longer ``expected``.

        Outside ``_claims``: a save is refused beside maintenance, not queued behind it.
        """

        self._require_open()
        return self._runtime.save_history_note(run_token, expected, note)

    def start_run_verify(
        self,
        run_token: str,
        *,
        selected_mount: str | None = None,
        command_id: str | None = None,
    ) -> RunVerifyStart:
        """Verify exactly the files one sync run copied, in the location it wrote.

        The workflow's run scope decides the files and the ledger location;
        verification binds that location by id, never by History's path text.
        A refused scope, or a run that copied nothing, starts no session. A
        ledger replaced meanwhile refuses with ``RememberedLocationReplaced``.
        """

        self._require_open()
        read_from: list[str] = []
        scope = self._runtime.resolve_run_scope(
            run_token, ledger_instance_sink=read_from.append,
        )
        if scope.refusal is not None or not scope.copied_paths:
            return RunVerifyStart(scope, None)
        session = self.start_verify(
            location_id=scope.location_id,
            selected_paths=scope.copied_paths,
            selected_mount=selected_mount,
            command_id=command_id,
            ledger_instance=read_from[0],
        )
        return RunVerifyStart(scope, session)

    def get_history_items(
        self,
        run_token: str,
        *,
        after_order: int = 0,
        through_order: int | None = None,
        removed_item_count: int | None = None,
        limit: int = 256,
    ) -> HistoryItemPageView:
        self._require_open()
        return self._runtime.get_history_items(
            run_token,
            after_order=after_order,
            through_order=through_order,
            removed_item_count=removed_item_count,
            limit=limit,
        )

    def get_history_events(
        self,
        run_token: str,
        *,
        after_seq: int = 0,
        through_seq: int | None = None,
        limit: int = 256,
    ) -> HistoryEventPageView:
        self._require_open()
        return self._runtime.get_history_events(
            run_token,
            after_seq=after_seq,
            through_seq=through_seq,
            limit=limit,
        )

    def close(self, timeout: float = SERVICE_CLOSE_TIMEOUT_SECONDS) -> ShutdownView:
        close_lock = getattr(self, "_close_lock", None)
        with (nullcontext() if close_lock is None else close_lock):
            return self._close_once(timeout)

    def _close_once(self, timeout: float) -> ShutdownView:
        if self._recovery is not None:
            self._dispatcher.quiesce_queue()
        close_lifecycle = False
        with self._lock:
            if self._closed:
                if (
                    self._shutdown is not None
                    and self._shutdown.complete
                    and getattr(self, "_runtime_closed", False)
                    and getattr(self, "_observer_closed", False)
                ):
                    return self._shutdown
            else:
                self._closed = True
                self._plan_selections.clear()
                self._visibility_receipts.clear()
                close_lifecycle = True
        if close_lifecycle:
            self._lifecycle.close()
        observer_failure_interrupted: bool | None = None
        if not getattr(self, "_observer_closed", False):
            try:
                self._observer.close()
            except BaseException as error:
                observer_failure_interrupted = not isinstance(error, Exception)
                retire_exception_graph(error)
            else:
                with self._lock:
                    self._observer_closed = True
        with self._lock:
            view = self._shutdown
        if view is None or not view.complete:
            result = self._dispatcher.shutdown(timeout=timeout)
            view = ShutdownView(
                complete=result.complete,
                unfinished=tuple(str(item) for item in result.unfinished),
                custody_released=result.custody_released,
            )
            with self._lock:
                self._shutdown = view
        if view.complete:
            if not getattr(self, "_runtime_closed", False):
                self._runtime.close()
                with self._lock:
                    self._runtime_closed = True
                self._lifecycle.retire_all()
                with self._lock:
                    self._task_inventory_details.clear()
        if observer_failure_interrupted is not None:
            _raise_service_observer_failure(
                interrupted=observer_failure_interrupted,
            )
        return view

    def __enter__(self) -> NamiSyncService:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def _start_integrity(
        self,
        kind: str,
        *,
        root_path: str | None,
        location_id: int | None,
        selected_paths: tuple[str, ...],
        selected_mount: str | None,
        selected_ids: tuple[str, ...] | None,
        command_id: str | None,
        accept_current_evidence: bool = False,
        ledger_instance: str | None = None,
    ) -> LocationSession:
        signature = (
            root_path,
            location_id,
            tuple(selected_paths),
            selected_mount,
            _canonical_id_gesture(selected_ids),
        )
        with self._lifecycle.command_guard(command_id):
            replay = self._replay_start(command_id, kind, signature)
            if replay is not None:
                return LocationSession(replay.request_id, replay.session_id)
            if selected_ids is not None:
                selected_paths, _subtree_roots = self._resolve_location_ids(
                    location_id,
                    selected_ids,
                    recursive=False,
                )
            request_id = uuid4().hex
            request = integrity_request(
                kind,
                request_id,
                root_path=root_path,
                location_id=location_id,
                selected_paths=selected_paths,
                selected_mount=selected_mount,
                accept_current_evidence=accept_current_evidence,
                ledger_instance=ledger_instance,
            )
            result = self._start_location(
                kind,
                request_id,
                request,
                command_id=command_id,
                signature=signature,
            )
            return result

    def _start_location(
        self,
        kind: str,
        request_id: str,
        request: object,
        *,
        command_id: str | None,
        signature: tuple[object, ...],
    ) -> LocationSession:
        try:
            session_id, _receipt = self._submit_session(
                kind,
                request,
                effect_kind=kind,
                command_id=command_id,
                signature=signature,
                request_id=request_id,
                detail_owner=("inventory", request_id),
            )
        except VolumeResolutionRequired as error:
            raise LocationResolutionError(
                _location_resolution_view(error.resolution)
            ) from error
        result = LocationSession(request_id, str(session_id))
        return result

    def _submit_session(
        self,
        kind: str,
        request: object,
        *,
        effect_kind: str,
        command_id: str | None,
        signature: tuple[object, ...],
        request_id: str,
        detail_owner: tuple[str, str] | None = None,
        observation_sink: SessionSink | None = None,
        task_id: str | None = None,
        execution: _ExecutionAdmission | None = None,
        ledger_epoch: int | None = None,
        setup: _TaskSetup | None = None,
        replacement: tuple[str, str, bool] | None = None,
    ) -> tuple[SessionId, StartReceipt]:
        """Attach first, durably accept desktop tasks, then publish one session."""

        self._require_open()
        try:
            admission = self._lifecycle.begin_admission(
                effect_kind,
                command_id,
                signature,
                task_id=task_id,
                detail_owner=detail_owner,
            )
        except LifecycleMaintenanceTimeoutError:
            raise TaskMaintenancePendingError("idle maintenance is pending") from None

        def rollback() -> None:
            claim = self._lifecycle.begin_admission_rollback(admission)
            if claim is None:
                return
            try:
                if claim.session_id is not None:
                    self._observer.release(claim.session_id)
                self._drop_runtime_details(claim.detail_owner)
            except BaseException:
                self._lifecycle.abandon_admission_rollback(claim)
                raise
            self._lifecycle.complete_admission_rollback(claim)

        recovery = self._recovery if task_id is not None else None
        accepted: tuple[SessionId, StartReceipt] | None = None

        def retire() -> None:
            if replacement is not None and replacement[2]:
                _, plan_request_id = self._task_setup(replacement[0])
                if plan_request_id is not None:
                    self.drop_plan(plan_request_id)

        def commit(record) -> bool:
            nonlocal accepted
            session_id = record.session_id
            assert recovery is not None and task_id is not None and family_id is not None
            if not self._recovery_ready:
                raise RecoveryRefused("The desktop databases have not been adopted.")
            prior = self._lifecycle.stage_start(admission, str(session_id), request_id)
            decision = None
            if execution is not None:
                state = execution.selection
                admitted, plan_id = self._task_setup(task_id)
                assert state is not None and plan_id == state.plan_token.request_id
                decision = self._runtime.recovery_execution(request, plan_id, state.revision, admitted.options)
            saved = False
            try:
                with nullcontext() if kind in BROWSE_KINDS else self._runtime.recovery_admission(kind, request) as stamp:
                    queue, body = self._runtime.queue_input(record, decision)
                    recovery.admit(
                        task_id, str(session_id), kind, request_id, prior,
                        None if setup is None else setup.folders,
                        None if setup is None else self._runtime.recovery_options(setup.options),
                        replacement, family_id, stamp, decision, queue, body,
                        browse=None if setup is None else setup.browse,
                    )
                    saved = True
            except BaseException as error:
                if not saved:
                    if execution is not None and isinstance(error, RecoveryUncertain):
                        execution.save_uncertain = True
                    raise
                # The claims were being released after acceptance.
                retire_exception_graph(error)
            if execution is not None:
                execution.session = ExecutionSession(request_id, str(session_id))
            try:
                _, receipt = self._lifecycle.publish_start(
                    admission, str(session_id), request_id, setup=setup, committed=True,
                )
            except BaseException as error:
                # Publication is idempotent by admission token, even if the
                # first call lost its return after installing the receipt.
                retire_exception_graph(error)
                receipt = self._lifecycle.recover_committed_start(
                    admission, str(session_id), request_id, setup,
                )
            accepted = session_id, receipt
            try:
                retire()
            except BaseException as error:
                # The old task is already Close-only. Its ordinary Close
                # retries the cleanup, without withdrawing this admission.
                retire_exception_graph(error)
            return queue is not None

        def attach(
            session_id: SessionId,
            stream: EventStream,
        ) -> Callable[[], None]:
            stream_needs_close = True
            try:
                self._lifecycle.attach_session(
                    admission,
                    str(session_id),
                )
                if observation_sink is None:
                    stream.close()
                    stream_needs_close = False
                else:
                    # SessionObserver.adopt closes a rejected stream itself.
                    stream_needs_close = False
                    self._observer.adopt(
                        str(session_id),
                        observation_sink,
                        stream,
                    )
                if recovery is None:
                    retire()
            except BaseException:
                if stream_needs_close:
                    try:
                        stream.close()
                    except BaseException as error:
                        retire_exception_graph(error)
                raise

            return rollback

        try:
            family_id = None
            if kind in BROWSE_KINDS:
                family_id = setup.comparison_family
            elif recovery is not None:
                family_id = recovery.history_family(task_id if replacement is None else replacement[0])
            with self._runtime.desktop_submission(family_id) if family_id is not None else nullcontext():
                session_id = self._submit(
                    kind, request, AdmissionAttachment(
                        attach, rollback, commit=commit if recovery is not None else None,
                    ), ledger_epoch,
                )
        except BaseException as error:
            if accepted is not None:
                retire_exception_graph(error)
                return accepted
            try:
                rollback()
            except BaseException as cleanup_error:
                retire_exception_graph(cleanup_error)
            if task_id is not None and isinstance(error, (AdmissionClosed, SessionCleanupPending)):
                raise TaskAdmissionBusyError("session admission is busy") from None
            raise
        if accepted is not None:
            return accepted
        if execution is not None:
            execution.session = ExecutionSession(request_id, str(session_id))
        try:
            _association, receipt = self._lifecycle.publish_start(
                admission,
                str(session_id),
                request_id,
                setup=setup,
            )
        except LifecycleReceiptConflictError as error:
            raise CommandIdConflictError(str(error)) from None
        return session_id, receipt

    def _reobserve_session(
        self,
        session_id: str,
        sink: SessionSink,
        from_sequence: int,
        *,
        task_id: str | None | object = ...,
    ) -> SessionRecordView:
        if task_id is ...:
            claim = self._lifecycle.begin_observation(session_id)
        else:
            claim = self._lifecycle.begin_observation(
                session_id,
                task_id=task_id,
            )
        return self._complete_observation_call(
            claim,
            lambda: self._observer.reobserve(
                session_id,
                sink,
                from_sequence,
            ),
        )

    def _complete_observation_call(
        self,
        claim,
        operation: Callable[[], SessionRecordView],
    ) -> SessionRecordView:
        try:
            return operation()
        finally:
            self._lifecycle.end_observation(claim)

    def _has_live_association(self, session_id: str) -> bool:
        try:
            self._lifecycle.require_session(session_id)
        except LifecycleAssociationError:
            return False
        return True

    @staticmethod
    def _missing_control_view(session_id: str) -> ControlView:
        return ControlView(
            code="not-found",
            session_id=session_id,
            before=None,
            after=None,
            detail="session does not exist",
            accepted=False,
        )

    def _settle_session(
        self,
        session_id: str,
        *,
        task_id: str | None,
        retire_plan: bool,
        delivery: TaskTerminalDelivery | None = None,
        detach: TaskDetach | None = None,
    ) -> None:
        if retire_plan and not callable(detach):
            raise TypeError("task detach must be callable")
        claim = self._lifecycle.begin_settlement(
            session_id,
            task_id=task_id,
            close_task=retire_plan,
        )
        retirement = None
        try:
            terminal_digest: bytes | None = None
            dispatcher_truth_observed = False
            terminal_result: object | None = None
            if delivery is not None:
                (
                    terminal_digest,
                    dispatcher_truth_observed,
                    terminal_result,
                ) = self._reconcile_terminal_delivery(session_id, delivery)
            work = self._lifecycle.confirm_settlement(
                claim,
                terminal_digest=terminal_digest,
                dispatcher_truth_observed=dispatcher_truth_observed,
            )
            retired = True
            effect = self._lifecycle.settlement_binding(work).kind
            if retire_plan and task_id is not None and self._recovery is not None:
                try:
                    retired = self._recovery.retire(task_id, session_id)
                except RecoveryRefused as error:
                    raise TaskCloseSaveRefused(str(error)) from error
            if retire_plan and effect == "task-storage":
                self._runtime.drop_storage(self._task_setup(task_id)[0].browse_id)
            elif retire_plan and effect == "task-comparison":
                self._runtime.drop_comparison(self._task_setup(task_id)[0].browse_id)
            self._capture_task_execution_review(
                work,
                task_id,
                terminal_result,
            )
            if not retire_plan:
                if (task_id is not None and delivery is not None
                        and self._lifecycle.settlement_binding(work).kind == "task-integrity"):
                    # Never looked up again: the ledger open now can be another.
                    with self._lock:
                        location_id = self._task_integrity_locations.get(task_id)
                    if location_id is None:
                        raise TaskUnavailableError("inventory location is unavailable")
                    self._runtime.capture_inventory_integrity(task_id, work.detail_owner[1],
                        session_id, delivery.record.kind, location_id, terminal_result)
                self._capture_task_inventory_details(work, task_id)
            if not work.replay:
                self._observer.release(work.session_id)
                try:
                    self._dispatcher.close(work.session_id)
                except SessionNotFound:
                    # Only a confirmed exact application settlement may
                    # interpret absent Dispatcher custody as already closed.
                    pass
                self._drop_runtime_details(work.detail_owner)
                if work.plan_token is not None:
                    retirement = self._lifecycle.begin_plan_retirement(
                        work.plan_token
                    )
                    if retirement is not None:
                        request_id = work.plan_token.request_id
                        self._runtime.drop_plan(request_id)
                        self._drop_exact_plan_selection(work.plan_token)
                        self._lifecycle.complete_plan_retirement(retirement)
                        retirement = None
            if not retired:
                self._recovery.retire(task_id, session_id, cleaned=True)
            self._lifecycle.complete_settlement(work)
            if retire_plan and task_id is not None:
                self._drop_task(task_id, detach)
        except BaseException as error:
            if retirement is not None:
                self._lifecycle.abandon_plan_retirement(retirement)
            self._lifecycle.abandon_settlement(claim, save_refused=isinstance(error, TaskCloseSaveRefused))
            raise

    def _reconcile_terminal_delivery(
        self,
        session_id: str,
        delivery: TaskTerminalDelivery,
    ) -> tuple[bytes, bool, object | None]:
        delivered = delivery.record
        if delivered.session_id != session_id or delivered.result is None:
            raise RuntimeError(
                "delivered terminal truth disagrees with dispatcher truth"
            )
        terminal_digest = sha256(
            b"NamiSync/task-terminal/v1\0"
            + dumps(
                asdict(delivery),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
        ).digest()
        try:
            record = self._dispatcher.get(session_id)
        except SessionNotFound:
            return terminal_digest, False, None
        expected = session_record_view(record)
        if delivered != expected or record.result is None:
            raise RuntimeError(
                "delivered terminal truth disagrees with dispatcher truth"
            )
        terminal = delivery.terminal_event
        if terminal is not None and (
            terminal.session_id != session_id
            or terminal.body_type != "Terminal"
            or terminal.body.get("result")
            != terminal_result_event_data(record.result)
        ):
            raise RuntimeError(
                "delivered terminal truth disagrees with dispatcher truth"
            )
        return terminal_digest, True, record.result

    def _capture_task_execution_review(
        self,
        work,
        task_id: str | None,
        result: object | None,
    ) -> RetainedExecutionBinding | None:
        if task_id is None or work.detail_owner is None:
            return None
        detail_kind, run_id = work.detail_owner
        if detail_kind != "execution":
            return None
        association = self._lifecycle.settlement_binding(work)
        if association.kind != "task-execution":
            return None
        if association.task_id != task_id:
            raise RuntimeError("execution review task binding changed")
        token = association.plan_token
        if token is None:
            raise RuntimeError("execution review binding is unavailable")
        binding = RetainedExecutionBinding(
            task_id,
            token.request_id,
            token.identity,
            work.session_id,
            run_id,
        )
        with self._lock:
            state = self._plan_selections.get(token.request_id)
            if state is None:
                if (result is not None and result.disposition.value == "unrun"
                        or result is None and task_id not in self._task_execution_bindings):
                    return None
                plan = selection = None
            else:
                if state.plan_token != token or state.phase != "committed":
                    raise RuntimeError("execution review Plan binding changed")
                session = state.execution_session
                if (
                    session is None
                    or session.session_id != work.session_id
                    or session.run_id != run_id
                ):
                    raise RuntimeError("execution review session binding changed")
                artifact = state.artifact
                decision = state.selection_decision
                if decision is None:
                    raise RuntimeError("committed execution selection is unavailable")
                decision = require_derived_execution_selection(
                    decision,
                    plan=artifact.plan,
                    user_deselected=state.user_deselected,
                )
                plan = artifact.plan
                selection = frozenset(str(value) for value in decision.selection)
        self._runtime.capture_execution_review(
            binding,
            result,
            plan=plan,
            selection=selection,
        )
        with self._lock:
            self._task_execution_bindings[task_id] = binding
        return binding

    def _drop_runtime_details(self, owner: tuple[str, str] | None) -> None:
        if owner is None:
            return
        detail_kind, detail_id = owner
        if detail_kind == "execution":
            self._runtime.drop_execution_details(detail_id)
            return
        if detail_kind == "inventory":
            self._runtime.drop_inventory_details(detail_id)
            return
        raise RuntimeError(f"unknown runtime detail owner kind: {detail_kind}")

    def _drop_exact_plan_selection(self, token: PlanToken) -> None:
        with self._lock:
            selection = self._plan_selections.get(token.request_id)
            if selection is not None and selection.plan_token == token:
                self._plan_selections.pop(token.request_id, None)

    def _selection_state(
        self,
        request_id: str,
    ) -> tuple[_PlanSelectionState, object]:
        self._require_open()
        artifact = self._runtime.get_plan(request_id)
        try:
            plan_token = self._lifecycle.require_plan(request_id)
        except LifecycleAssociationError:
            # Preserve the runtime's public retirement result when a drop lands
            # between the first successful read and lifecycle token lookup.
            self._runtime.get_plan(request_id)
            raise
        with self._lock:
            state = self._plan_selections.get(request_id)
            if state is None:
                if isinstance(artifact, CommittedPlan):
                    raise TaskUnavailableError("The committed selection is unavailable.")
                state = _PlanSelectionState(
                    artifact,
                    plan_token,
                )
                self._plan_selections[request_id] = state
            else:
                artifact = state.artifact

        while True:
            try:
                live_artifact = self._runtime.get_plan(request_id)
            except KeyError:
                removed = False
                with self._lock:
                    if self._plan_selections.get(request_id) is state:
                        self._plan_selections.pop(request_id)
                        removed = True
                if removed:
                    retirement = self._lifecycle.begin_plan_retirement(
                        state.plan_token
                    )
                    if retirement is not None:
                        self._lifecycle.complete_plan_retirement(retirement)
                raise
            with self._lock:
                current = self._plan_selections.get(request_id)
                if current is not state:
                    if current is None:
                        # A concurrent retirement or replacement owns the next
                        # token lookup; restart without nesting lifecycle state
                        # under the service cache lock.
                        pass
                    else:
                        state = current
                        artifact = current.artifact
                        continue
                else:
                    if live_artifact is artifact:
                        return state, artifact
                    state = _PlanSelectionState(
                        live_artifact,
                        state.plan_token,
                        revision=state.revision + 1,
                    )
                    self._plan_selections[request_id] = state
                    artifact = live_artifact
                    continue
            artifact = self._runtime.get_plan(request_id)
            plan_token = self._lifecycle.require_plan(request_id)
            with self._lock:
                current = self._plan_selections.get(request_id)
                if current is None:
                    state = _PlanSelectionState(artifact, plan_token)
                    self._plan_selections[request_id] = state
                else:
                    state = current
                    artifact = current.artifact

    def _selection_preview_locked(
        self,
        request_id: str,
        state: _PlanSelectionState,
        artifact: object,
    ) -> SelectionPreviewView:
        decision = self._selection_decision_locked(state, artifact)
        exclusions = {
            str(exclusion.op_id): exclusion
            for exclusion in decision.exclusions
        }
        selected_ids = tuple(
            str(operation.op_id)
            for operation in artifact.plan.operations
            if operation.op_id in decision.selection
        )
        return SelectionPreviewView(
            request_id=request_id,
            revision=state.revision,
            state=state.phase,
            selection_digest=execution_selection_digest_hex(decision),
            selected_operation_ids=selected_ids,
            user_deselected=tuple(sorted(state.user_deselected)),
            requires_destructive_confirmation=(
                decision.requires_destructive_confirmation
            ),
            irreversible_update_count=decision.irreversible_update_count,
            destructive_operation_count=decision.destructive_operation_count,
            irreversible_operation_count=decision.irreversible_operation_count,
            destructive_operation_counts=MappingProxyType(
                {
                    "update": decision.destructive_operation_counts.update,
                    "move_update": (
                        decision.destructive_operation_counts.move_update
                    ),
                    "trash": decision.destructive_operation_counts.trash,
                    "delete": decision.destructive_operation_counts.delete,
                }
            ),
            required_bytes=decision.required_bytes,
            operations=tuple(
                SelectionOperationView(
                    operation_id=str(operation.op_id),
                    selected=operation.op_id in decision.selection,
                    outcome=(
                        None
                        if str(operation.op_id) not in exclusions
                        else exclusions[str(operation.op_id)].outcome.value
                    ),
                    reason=(
                        None
                        if str(operation.op_id) not in exclusions
                        else exclusions[str(operation.op_id)].reason
                    ),
                )
                for operation in artifact.plan.operations
            ),
        )

    @staticmethod
    def _selection_decision_locked(
        state: _PlanSelectionState,
        artifact: object,
    ) -> ExecutionSelection:
        if state.artifact is not artifact:
            raise ValueError("selection state belongs to a different plan artifact")
        decision = state.selection_decision
        if decision is None:
            decision = derive_execution_selection(
                artifact.plan,
                user_deselected=state.user_deselected,
            )
            state.selection_decision = decision
        return require_derived_execution_selection(
            decision,
            plan=artifact.plan,
            user_deselected=state.user_deselected,
        )

    @staticmethod
    def _plan_tree(request_id: str, plan) -> NodeTree:
        return build_plan_node_tree(request_id, plan)

    def _resolve_plan_selection_ids(
        self,
        request_id: str,
        plan,
        identifiers: tuple[str, ...],
    ) -> tuple[str, ...]:
        known = {str(operation.op_id) for operation in plan.operations}
        toggleable: set[str] | None = None
        tree: NodeTree | None = None
        resolved: set[str] = set()
        for identifier in identifiers:
            if identifier in known:
                resolved.add(identifier)
                continue
            if toggleable is None:
                toggleable = {
                    str(operation_id)
                    for operation_id in derive_execution_selection(plan).selection
                }
            if tree is None:
                tree = self._plan_tree(request_id, plan)
            try:
                members = tuple(
                    member_id
                    for member_id in tree.subtree_member_ids(identifier)
                    if member_id in toggleable
                )
            except KeyError as error:
                raise ValueError(
                    f"selection id does not belong to plan: {identifier}"
                ) from error
            if not members:
                raise ValueError(
                    f"selection node contains no selectable operations: {identifier}"
                )
            resolved.update(members)
        return tuple(sorted(resolved))

    def _replay_start(
        self,
        command_id: str | None,
        kind: str,
        signature: tuple[object, ...],
    ):
        try:
            return self._lifecycle.replay_start(
                command_id,
                kind,
                signature,
            )
        except LifecycleReceiptConflictError as error:
            raise CommandIdConflictError(str(error)) from None

    def _admit_plan_locations(
        self,
        source: str,
        target: str,
    ) -> tuple[str, str]:
        failure_detail = None
        try:
            admitted = self._runtime.admit_plan_locations(source, target)
        except (OSError, ValueError) as error:
            try:
                failure_detail = str(error)
            finally:
                retire_exception_graph(error)
        if failure_detail is not None:
            raise SyncPathInputError(failure_detail) from None
        if (
            type(admitted) is not tuple
            or len(admitted) != 2
            or any(type(item) is not LocationCandidateResult for item in admitted)
        ):
            raise TypeError("plan location admission returned invalid results")
        source_result, target_result = admitted
        for result in admitted:
            if result.state is not LocationCandidateState.RESOLVED:
                raise SyncPathInputError(
                    result.detail or result.state.value,
                    result,
                ) from None
            if result.root_path is None:
                raise RuntimeError("resolved plan location lacks its root path")
        assert source_result.root_path is not None
        assert target_result.root_path is not None
        return source_result.root_path, target_result.root_path

    def _require_open(self) -> None:
        lock = getattr(self, "_lock", None)
        if lock is None:
            return
        with lock:
            if getattr(self, "_closed", False):
                raise RuntimeError("service is closed")

    def _resolve_location_ids(
        self,
        location_id: int | None,
        selected_ids: tuple[str, ...],
        *,
        recursive: bool,
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        if location_id is None:
            raise ValueError("id-based location commands require location_id")
        if not selected_ids:
            raise ValueError("id-based location commands require selected ids")
        rows = self._runtime.list_inventory(location_id)
        rows_by_id = {row.row_id: row for row in rows}
        tree = build_node_tree(
            tree_kind=NodeTreeKind.INVENTORY,
            scope_identity=str(location_id),
            members=(
                NodeTreeMember(
                    row.row_id,
                    row.rel_path,
                    row.rel_path_key,
                    row.entry_kind is not None
                    and row.entry_kind.value == "directory",
                )
                for row in rows
            ),
        )
        exact_paths: set[str] = set()
        subtree_roots: set[str] = set()
        for identifier in selected_ids:
            row = rows_by_id.get(identifier)
            if row is not None:
                exact_paths.add(row.rel_path)
                continue
            try:
                node = tree.node_for_id(identifier)
            except KeyError as error:
                raise ValueError(
                    "inventory id does not belong to location "
                    f"{location_id}: {identifier}"
                ) from error
            if recursive and node.is_container:
                subtree_roots.add(node.rel_path)
                continue
            member_ids = tree.subtree_member_ids(identifier)
            if not member_ids:
                raise ValueError(
                    f"inventory node contains no subjects: {identifier}"
                )
            exact_paths.update(rows_by_id[row_id].rel_path for row_id in member_ids)
        return tuple(sorted(exact_paths)), tuple(sorted(subtree_roots))

    def _change_inventory_visibility(
        self,
        action: str,
        command_id: str,
        location_id: int,
        row_ids: tuple[str, ...],
        changed_at: datetime,
    ) -> tuple[InventoryDispositionView, ...]:
        self._require_open()
        if not command_id:
            raise ValueError("command_id must be nonempty")
        if (
            changed_at.tzinfo is None
            or changed_at.utcoffset() != timezone.utc.utcoffset(changed_at)
        ):
            raise ValueError("changed_at must be timezone-aware UTC")
        canonical_rows = tuple(sorted(set(row_ids)))
        if not canonical_rows:
            raise ValueError("inventory visibility gesture requires row ids")
        known_rows = {
            row.row_id
            for row in self._runtime.list_inventory(location_id)
        }
        unknown = set(canonical_rows) - known_rows
        if unknown:
            raise ValueError(
                f"inventory rows do not belong to location: {sorted(unknown)!r}"
            )
        signature = (
            action,
            location_id,
            canonical_rows,
            changed_at.isoformat(),
        )
        with self._lock:
            if self._closed:
                raise RuntimeError("service is closed")
            existing = self._visibility_receipts.get(command_id)
            if existing is not None and existing != signature:
                raise CommandIdConflictError(
                    "command_id was reused for a different gesture"
                )
            self._visibility_receipts[command_id] = signature
        change = (
            self._runtime.acknowledge_inventory
            if action == "acknowledge"
            else self._runtime.restore_inventory
        )
        return tuple(
            InventoryDispositionView(
                row_id,
                change(
                    _row_command_id(command_id, row_id),
                    location_id,
                    row_id,
                    changed_at=changed_at,
                ).value,
            )
            for row_id in canonical_rows
        )


def _inventory_details_view(details: InventoryDetails) -> InventoryDetailsView:
    resolution = _location_resolution_view(details.resolution)
    return InventoryDetailsView(
        request_id=details.request_id, state=resolution.state, root_path=resolution.root_path,
        location_id=resolution.location_id if details.location_id is None else details.location_id,
        selected_mount=resolution.selected_mount, candidates=resolution.candidates,
        detail=resolution.detail, selected_paths=details.selected_paths,
        observed_count=details.observed_count, missing_count=details.missing_count,
        recall=None if details.recall is None else {
            "file_count": details.recall.file_count,
            "size": None if details.recall.size is None else str(details.recall.size),
            "size_overflow": details.recall.size_overflow,
            "size_partial": details.recall.size_partial,
        },
        complete=details.complete,
        warnings=tuple(ScanWarningView(w.code.value, w.rel_path, w.detail) for w in details.warnings),
    )


def _dispatcher(runtime: LocalWorkflowRuntime) -> Dispatcher:
    return Dispatcher(
        _workflow_registry(runtime),
        clock=runtime.clock,
        audit_observer_factory=runtime.audit_observer,
        audit_timeout=AUDIT_FINALIZATION_TIMEOUT_SECONDS,
        audit_offer_timeout=AUDIT_OFFER_TIMEOUT_SECONDS,
        audit_flush_interval=runtime.history_window_policy.max_age_seconds,
    )


def _workflow_registry(
    runtime: LocalWorkflowRuntime,
) -> dict[str, WorkflowRegistration]:
    def registration(
        prepare,
        open_invocation,
        *,
        supports_pause: bool = False,
        settle_canceled=None,
        settle_failed=None,
    ) -> WorkflowRegistration:
        def prepare_session(request: object) -> PreparedSession:
            prepared = prepare(request)
            return PreparedSession.from_resource_keys(
                prepared.checkpoint, prepared.resources
            )

        optional = {
            name: value
            for name, value in (
                ("settle_canceled", settle_canceled),
                ("settle_failed", settle_failed),
            )
            if value is not None
        }
        return WorkflowRegistration(
            prepare_session,
            open_invocation,
            supports_pause=supports_pause,
            open_scheduling_reader=DiskSchedulingReader,
            **optional,
        )

    return {
        STORAGE_KIND: registration(runtime.prepare_storage, runtime.open_storage),
        COMPARISON_KIND: registration(runtime.prepare_comparison, runtime.open_comparison),
        PLAN_KIND: registration(runtime.prepare_plan, runtime.open_plan),
        EXECUTION_KIND: registration(
            runtime.prepare_execution,
            runtime.open_execution,
            supports_pause=True,
            settle_canceled=runtime.settle_canceled_execution,
            settle_failed=runtime.settle_failed_execution,
        ),
        INVENTORY_KIND: registration(
            runtime.prepare_inventory,
            runtime.open_inventory,
        ),
        BASELINE_KIND: registration(
            runtime.prepare_baseline,
            runtime.open_baseline,
            supports_pause=True,
            settle_canceled=runtime.settle_canceled_baseline,
            settle_failed=runtime.settle_failed_integrity,
        ),
        VERIFY_KIND: registration(
            runtime.prepare_verify,
            runtime.open_verify,
            supports_pause=True,
            settle_canceled=runtime.settle_canceled_verify,
            settle_failed=runtime.settle_failed_integrity,
        ),
        REBASELINE_KIND: registration(
            runtime.prepare_rebaseline,
            runtime.open_rebaseline,
            supports_pause=True,
            settle_canceled=runtime.settle_canceled_rebaseline,
            settle_failed=runtime.settle_failed_integrity,
        ),
    }


def _row_command_id(command_id: str, row_id: str) -> str:
    if not command_id:
        raise ValueError("command_id must be nonempty")
    digest = sha256()
    digest.update(command_id.encode("utf-8"))
    digest.update(b"\0")
    digest.update(row_id.encode("utf-8"))
    return digest.hexdigest()


def _canonical_id_gesture(
    identifiers: tuple[str, ...] | None,
) -> tuple[str, ...] | None:
    if identifiers is None:
        return None
    return tuple(sorted(set(identifiers)))


def _control_view(result) -> ControlView:
    return ControlView(
        code=result.code.value,
        session_id=str(result.session_id),
        before=None if result.before is None else result.before.value,
        after=None if result.after is None else result.after.value,
        detail=result.detail,
        accepted=result.accepted,
    )


def _bulk_control_view(result) -> BulkControlView:
    return BulkControlView(
        paused=result.paused,
        held=result.held,
        already_pausing=result.already_pausing,
        still_running=result.still_running,
        resumed=result.resumed,
        canceling=result.canceling,
    )


def _database_contract_view(
    contract: DatabasePairContract,
) -> DatabaseContractView:
    return DatabaseContractView(
        state=contract.state.value,
        reason=contract.reason,
        facts=contract.facts,
        guidance=contract.guidance,
    )


def classify_result(result: OperationResultView) -> ResultClassificationView:
    """Expose the workflow-owned headline with every independent result axis."""

    return ResultClassificationView(
        headline=result.headline,
        filesystem=result.filesystem,
        integrity=result.integrity,
        recording=result.recording,
        audit=result.audit,
        disposition=result.disposition,
        canceled=result.canceled,
    )


def _location_resolution_view(resolution) -> LocationResolutionView:
    binding = resolution.binding
    selected_mount = (
        getattr(resolution, "selected_mount", None) or binding.selected_mount
    )
    if selected_mount == "<unmounted>" or (
        resolution.state.value == "ambiguous"
        and not binding.explicit_ambiguity_choice
    ):
        selected_mount = None
    return LocationResolutionView(
        state=resolution.state.value,
        root_path=resolution.root_path,
        location_id=binding.location_id,
        selected_mount=selected_mount,
        candidates=tuple(resolution.candidates),
        detail=resolution.detail,
    )


def _setup_sync_options(value: SetupOptionsView) -> SyncOptions:
    value.__post_init__()
    return SyncOptions(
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


def _plan_again_state(value: VolumeResolutionState) -> str:
    return {
        VolumeResolutionState.RESOLVED: "resolved",
        VolumeResolutionState.OFFLINE: "offline",
        VolumeResolutionState.AMBIGUOUS: "ambiguous",
        VolumeResolutionState.ROOT_MISSING: "missing",
        VolumeResolutionState.ROOT_UNAVAILABLE: "unavailable",
    }[value]


def _admitted_folder(binding: LocationBinding) -> _AdmittedFolder:
    return _AdmittedFolder(binding.volume_id, binding.volume_relative_path)


__all__ = [
    "BulkControlView",
    "CommandIdConflictError",
    "CommitMismatch",
    "CommitTokenError",
    "CommitTokenMismatch",
    "ControlView",
    "DatabaseAdmissionError",
    "ExecutionAdmissionView",
    "ExecutionSession",
    "ForgetRefusal",
    "ForgetRefused",
    "InventoryDispositionView",
    "InventoryDetailsView",
    "InventoryRowView",
    "HISTORY_ACTIVITY_KINDS",
    "LocationResolutionError",
    "LocationResolutionView",
    "LocationSession",
    "NamiSyncService",
    "PathValidationError",
    "PlanReadiness",
    "PlanSession",
    "PreservationSettingsView",
    "PurgeRefused",
    "ResultClassificationView",
    "RunScopeRefusal",
    "ScanWarningView",
    "SemanticSettingsPatchView",
    "SemanticSettingsView",
    "SetupOptionsView",
    "SessionAdmissionRefused",
    "SessionEventView",
    "SessionObserver",
    "SessionRecordView",
    "SessionSink",
    "SessionUpdate",
    "SelectionMutationView",
    "SelectionOperationView",
    "SelectionPreviewView",
    "SELECTION_KINDS",
    "SelectionRequestError",
    "ShutdownView",
    "SyncPathInputError",
    "PlanningRefusedError",
    "classify_result",
    "default_database_paths",
    "validate_database_spelling",
    "is_operation_id",
    "parse_commit_token",
]
