"""Bounded adapter-owned task identity and snapshot custody."""

from __future__ import annotations

import re
import logging
from collections import OrderedDict
from copy import deepcopy
from collections.abc import Callable, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from threading import Condition, Lock
from time import monotonic
from types import MappingProxyType
from typing import Literal, Never

from namisync.interfaces.ui_state import MAX_JAVASCRIPT_SAFE_INTEGER
from namisync.interfaces.task_port import (
    RestoredTask,
    released_run_facts,
    _TASK_RECORD_PAUSE_SUPPORT,
    _validate_task_observation,
    BulkTaskCloseItemView,
    BulkTaskCloseView,
    TaskCloseRequestView,
    TaskCloseSaveRefused,
    TaskCloseView,
    TaskDeliveryFactory,
    TaskDeliveryUpdate,
    TaskObservationSink,
    TaskIntentConflictError,
    TaskLifecyclePort,
    TaskListView,
    TaskPredecessorView,
    TaskSessionReleaseView,
    TaskShellView,
    TaskStartView,
    BROWSE_KINDS, TaskStartOutcome,
    TaskSetupDraftView,
    TaskSetupLocationView,
    TaskSetupSnapshotView,
    TaskSummaryView,
    TaskTerminalDelivery,
    TaskUnavailableError,
    TaskAdmissionBusyError,
    TaskDatabaseMaintenanceError,
    TaskMaintenancePendingError,
    LedgerRestoredError,
    LedgerRestoringError,
)
from namisync.workflows.views import (
    SemanticSettingsPatchView,
    IntegrityOutcomeView,
    OperationItemView,
    SessionEventView,
    SessionRecordView,
    checked_path_key,
    outcome_settled,
    result_item_view,
    SetupOptionsView,
    unanswered_after_check,
    unanswered_in_inventory,
    UnansweredFiles,
    validate_session_record_view,
    verify_clears_mismatch,
)
from namisync.workflows.execution_review import RETAINED_EXECUTION_READ_LIMIT
from namisync.workflows.inventory import LocationCandidate, RememberedLocations
from namisync.workflows import (
    ComparisonLocationUnavailable,
    DatabaseLocationError,
    StorageLocationUnavailable,
    RecoveryRefused,
    RecoveryUncertain,
    CopiedSubjectScope,
    ExecutionEvidenceResult,
    ExecutionEvidenceWindow,
    PlanSortColumn,
    RememberedLocationReplaced,
    RetainedExecutionItemWindow,
    RetainedExecutionSummary,
    RetainedIntegrityItemWindow,
    SessionAdmissionRefused,
    SortDirection,
)

from ._exception_graph import retire_exception_graph as _retire_exception_graph
from .plan_review import PlanReviewState
from .review_view import next_revision
from .comparison_review import ComparisonReview
from .storage_review import StorageReview
from .inventory_review import InventoryReviewState, inventory_scan_scope
from .task_snapshot import TaskPresentationState


# Task-owned inventory commands only. Sync start and execution entries are
# bounded by the application task cap at one start and one execution per task.
_INVENTORY_COMMAND_CAPACITY = 48
_CLOSE_RECEIPT_CAPACITY = 48
# One fixed hold per waiting read, so small-file runs do not cost a read per file.
_UPDATE_BATCH_SECONDS = 0.025
_OPAQUE_ID = re.compile(r"[0-9a-f]{32}")
_TASK_ID = re.compile(r"task-[0-9a-f]{32}")
_LOG = logging.getLogger(__name__)


class ObservationConflictError(RuntimeError):
    """A task observation is already changing generation."""


class InventoryCommandCapacityError(RuntimeError):
    """Inventory Refresh has no retained original-result capacity."""


class TaskDatabaseOverlapError(RuntimeError):
    """A task start was refused because a folder contains a live database."""


_START_FAILURE_OBSERVATION_CONFLICT = "observation_conflict"
_START_FAILURE_TASK_UNAVAILABLE = "task_unavailable"
_START_FAILURE_ADMISSION_BUSY = "admission_busy"
_START_FAILURE_MAINTENANCE_PENDING = "maintenance_pending"
_START_FAILURE_DATABASE_MAINTENANCE = "database_maintenance"
_START_FAILURE_LEDGER_RESTORING = "ledger_restoring"
_START_FAILURE_LEDGER_RESTORED = "ledger_restored"
_START_FAILURE_INTERRUPTED = "interrupted"
_START_FAILURE_GENERIC = "start_failed"
_START_FAILURES = MappingProxyType(
    {
        "database_overlap": (TaskDatabaseOverlapError, "Folder contains a NamiSync database"),
        "comparison_unavailable": (ComparisonLocationUnavailable, "Comparison folder unavailable"),
        "storage_unavailable": (StorageLocationUnavailable, "Storage location unavailable"),
        "save_refused": (RecoveryRefused, "task change was not saved"),
        "save_uncertain": (RecoveryUncertain, "task change could not be confirmed"),
        _START_FAILURE_OBSERVATION_CONFLICT: (
            ObservationConflictError,
            "task start observation conflicted",
        ),
        _START_FAILURE_TASK_UNAVAILABLE: (
            TaskUnavailableError,
            "task became unavailable during start",
        ),
        _START_FAILURE_MAINTENANCE_PENDING: (
            TaskMaintenancePendingError,
            "idle maintenance is pending",
        ),
        _START_FAILURE_ADMISSION_BUSY: (
            TaskAdmissionBusyError,
            "session admission is busy",
        ),
        _START_FAILURE_DATABASE_MAINTENANCE: (
            TaskDatabaseMaintenanceError,
            "database maintenance is in progress",
        ),
        _START_FAILURE_LEDGER_RESTORING: (
            LedgerRestoringError,
            "the ledger is being restored",
        ),
        _START_FAILURE_LEDGER_RESTORED: (
            LedgerRestoredError,
            "the ledger was restored after the folder was chosen",
        ),
        _START_FAILURE_INTERRUPTED: (
            KeyboardInterrupt,
            "task start was interrupted",
        ),
        _START_FAILURE_GENERIC: (RuntimeError, "task start failed"),
    }
)

def _classify_start_failure(error: BaseException) -> str:
    if isinstance(error, DatabaseLocationError):
        return "database_overlap"
    if isinstance(error, ComparisonLocationUnavailable):
        return "comparison_unavailable"
    if isinstance(error, StorageLocationUnavailable):
        return "storage_unavailable"
    if isinstance(error, RecoveryRefused):
        return "save_refused"
    if isinstance(error, RecoveryUncertain):
        return "save_uncertain"
    if isinstance(error, TaskAdmissionBusyError):
        return _START_FAILURE_ADMISSION_BUSY
    if isinstance(error, TaskMaintenancePendingError):
        return _START_FAILURE_MAINTENANCE_PENDING
    # The service names its own ledger restore; every other admission refusal
    # is database maintenance: a claim another operation holds, or this
    # window's forget or purge. Their messages (some with a path) stay private.
    if isinstance(error, LedgerRestoringError):
        return _START_FAILURE_LEDGER_RESTORING
    # Its own restore, or another process's replacement of the ledger that the
    # start's location id was read from.
    if isinstance(error, (LedgerRestoredError, RememberedLocationReplaced)):
        return _START_FAILURE_LEDGER_RESTORED
    if isinstance(error, SessionAdmissionRefused):
        return _START_FAILURE_DATABASE_MAINTENANCE
    if isinstance(error, ObservationConflictError):
        return _START_FAILURE_OBSERVATION_CONFLICT
    if isinstance(error, TaskUnavailableError):
        return _START_FAILURE_TASK_UNAVAILABLE
    if not isinstance(error, Exception):
        return _START_FAILURE_INTERRUPTED
    return _START_FAILURE_GENERIC


def _raise_start_failure(failure_code: str) -> Never:
    try:
        failure_type, message = _START_FAILURES[failure_code]
    except KeyError:
        raise RuntimeError("task start failure code is invalid") from None
    raise failure_type(message) from None


@dataclass(slots=True)
class _InventoryIntegrityState:
    """One ordinary integrity run's own account, named by its request and session.

    What the run observed is dated by that run: never current evidence, and
    never an input to the ledger view, selection, admission or counts. After
    release it is the workflows layer's retained run, kept until a new
    integrity run starts on the task or the task closes; a later scan does
    not retire it.
    """

    mode: str
    location_id: int
    membership: frozenset[str]
    request_id: str | None = None
    session_id: str | None = None
    revision: int = 0
    complete: bool = False
    gap: bool = False
    items: dict[str, dict[str, object]] = field(default_factory=dict)
    copied_scope: CopiedSubjectScope | None = None
    # The path keys the run was to judge, and the ledger it ran on; read as it
    # is released.
    asked: frozenset[str] = frozenset()
    ledger_instance: str | None = None
    # row_paths: the path key the result describes, initially the selected
    # path until the run reports the actual name after a move in scope;
    # A copied path has one row until a pause allows an in-scope move.
    path_rows: dict[str, str] | None = field(default_factory=dict)
    row_paths: dict[str, str] = field(default_factory=dict)
    # The released session's terminal state; None while the run is live.
    outcome: str | None = None
    # The released run's terminal result, in the snapshot's terminal_result
    # shape; None exactly while outcome is.
    result: dict[str, object] | None = None
    # When the released run ended (its terminal record's ended_at): the date
    # of what the run observed. None exactly while outcome is.
    ended_at: str | None = None

    def offer(self, update: TaskDeliveryUpdate) -> None:
        if self.complete or type(update) is not SessionEventView:
            return
        if update.body_type == "Gap":
            self.note_gap()
        elif update.body_type == "StateChanged" and update.body["state"] == "paused":
            self.path_rows = None
        elif update.body_type == "IntegrityOutcome":
            self.add(update.body)

    def note_gap(self) -> None:
        # A gap can hide a pause. Keep each row's own result path, but
        # never require different rows to keep that path across scans.
        self.path_rows = None
        self.gap = True
        self.revision += 1

    def add(self, body: Mapping[str, object]) -> None:
        row_id = str(body["row_id"])
        if (str(body["location_id"]) != str(self.location_id)
                or body["phase"] != self.mode):
            raise ObservationConflictError("ordinary integrity result changed its selected subject")
        if self.copied_scope is None:
            if row_id not in self.membership:
                raise ObservationConflictError("ordinary integrity result changed its selected subject")
            path = checked_path_key(body["path"])
        else:
            path = self.copied_scope.admit(body["path"], row_id, self.path_rows or {}, self.row_paths)
            if path is None or (row_id not in self.items and len(self.items) >= len(self.copied_scope.path_keys)):
                raise ObservationConflictError("ordinary integrity result changed its copied subject")
        fact = {key: body[key] for key in ("result", "reason", "recording", "record_disposition", "detail_omitted_count")}
        previous = self.items.get(row_id)
        if previous is not None and (previous != fact or self.row_paths[row_id] != path):
            raise ObservationConflictError("ordinary integrity result changed its outcome")
        if previous is None:
            if self.copied_scope is not None and self.path_rows is not None:
                self.path_rows[path] = row_id
            self.row_paths[row_id] = path
            self.items[row_id] = fact
            self.revision += 1

    def wire(self, rows: Iterable[tuple[str, str]] = ()) -> dict[str, object]:
        """rows: each returned row's ID and current path key. A row that now
        names another path than its result gets none of the run's items."""
        return {"request_id": self.request_id, "session_id": self.session_id,
                "mode": self.mode, "location_id": str(self.location_id),
                "revision": self.revision, "complete": self.complete, "gap": self.gap,
                "outcome": self.outcome, "result": deepcopy(self.result), "ended_at": self.ended_at,
                "items": [{"row_id": row_id, **self.items[row_id]}
                          for row_id, path_key in rows
                          if row_id in self.items and self.row_paths.get(row_id, path_key) == path_key]}


@dataclass(frozen=True, slots=True)
class _Predecessor:
    """The task a replacement started from, kept by the replacement alone.

    ``run_token`` is the History run of what it ran, or, if it ran nothing,
    of its own predecessor. ``reason`` is why it was not closed.
    """

    task_id: str
    session_id: str
    run_token: str | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class _TaskDeliverySnapshot:
    terminal_record: SessionRecordView | None
    terminal_event: SessionEventView | None
    session_released: bool
    closing: bool
    execution_revision: int
    execution_session_id: str | None
    execution_summary: RetainedExecutionSummary | None
    execution_operation_results: dict[str, dict[str, object]]
    execution_integrity_results: dict[str, dict[str, object]]
    execution_gap_minimum: int | None
    execution_gap_maximum: int | None
    execution_membership: Mapping[str, str] | None
    presentation_state: TaskPresentationState | None
    session_kind: str | None


@dataclass(slots=True)
class _TaskState:
    task_id: str
    command_id: str | None
    clock: Callable[[], float]
    condition: Condition = field(default_factory=Condition)
    session_id: str | None = None
    generation: int = 0
    terminal_record: SessionRecordView | None = None
    terminal_event: SessionEventView | None = None
    observer_failed: bool = False
    session_released: bool = False
    transition: bool = False
    # The replacement command that holds the transition, so a repeat of it
    # waits for its answer.
    replacement_command_id: str | None = None
    predecessor: _Predecessor | None = None
    # What a replacement reads: the History run of what the task last ran (its
    # execution, once one ran), and whether any run lost its audit. Written
    # only as a session is released; what each run did is told elsewhere.
    last_run_token: str | None = None
    restored_execution_run: str | None = None
    run_degraded: bool = False
    unsaved: bool = False
    closing: bool = False
    retiring: bool = False
    start_command_id: str | None = None
    task_kind: str | None = None
    request_id: str | None = None
    plan_request_id: str | None = None
    session_kind: str | None = None
    # The folders the first session started on, as Setup shows them. The
    # service keeps what they are and the options (read_task_setup).
    setup_folders: tuple[TaskSetupLocationView, ...] = ()
    restored: RestoredTask | None = None
    unopened: bool = False
    opening: bool = False
    opening_failed: bool = False
    restored_check: bool = False
    delivery_retiring: bool = False
    start_response_ids: set[str] = field(default_factory=set)
    prior_session_id: str | None = None
    prior_delivery: _TaskDeliverySnapshot | None = None
    execution_revision: int = 0
    execution_session_id: str | None = None
    execution_terminal_record: SessionRecordView | None = None
    execution_summary: RetainedExecutionSummary | None = None
    execution_operation_results: dict[str, dict[str, object]] = field(
        default_factory=dict
    )
    execution_integrity_results: dict[str, dict[str, object]] = field(
        default_factory=dict
    )
    execution_gap_minimum: int | None = None
    execution_gap_maximum: int | None = None
    execution_membership: Mapping[str, str] | None = None
    presentation_state: TaskPresentationState | None = None
    ordinary_integrity: _InventoryIntegrityState | None = None
    # What a bulk close still has to judge once a later session ended: whether a
    # Verify has since cleared the execution's mismatch, which files the
    # standalone checks left unanswered, and whether a completed scan could not
    # read something since the last one that read the whole location. The page is
    # told the first and last, and whether there are any of the second.
    execution_mismatch_cleared: bool = False
    unanswered: UnansweredFiles = UnansweredFiles()
    scan_unread: bool = False
    # Only bulk close reads this. An answer to a check also answers a scan.
    lost_inventory_audit: Literal["scan", "check"] | None = None
    comparison: ComparisonReview | None = None
    storage: StorageReview | None = None
    recorded_comparison: bool = False
    inventory_view_loading: bool = False
    inventory_visibility_pending: bool = False
    inventory_view_dirty: bool = False

    def sink(self, generation: int) -> TaskObservationSink:
        def recover(record: SessionRecordView) -> None:
            with self.condition:
                if self.closing or generation != self.generation:
                    return
                validate_session_record_view(record, expected_session_id=self.session_id)
                state = self._presentation(record.session_id)
                self.presentation_state = state.recover_lifecycle(
                    record.state, record.started_at is not None, record.resume_notice,
                )
                self.condition.notify_all()

        def fail(session_id: str) -> None:
            with self.condition:
                if self.closing or generation != self.generation or self.terminal_record is not None:
                    return
                state = self._presentation(session_id)
                missed = state.last_reduced_sequence + 1
                self.presentation_state = state.lose_history(missed)
                self.observer_failed = True
                if self.session_kind == "sync-execution":
                    self._note_execution_gap(missed)
                if self.ordinary_integrity is not None:
                    self.ordinary_integrity.note_gap()
                self.condition.notify_all()

        def audit_degraded(session_id: str) -> None:
            # A restored hold can already have this one-way latch set.
            # Don't block its observer behind a concurrent invalid-input close.
            state = self.presentation_state
            if state is not None and state.session_id == session_id and state.live_audit_degraded:
                return
            with self.condition:
                if self.closing or generation != self.generation or self.terminal_record is not None:
                    return
                state = self._presentation(session_id)
                latched = state.note_audit_degraded()
                self.presentation_state = latched
                if latched.revision != state.revision:
                    self.condition.notify_all()

        def external_wait(session_id: str, waiting: bool) -> None:
            with self.condition:
                if self.closing or generation != self.generation or self.terminal_record is not None:
                    return
                state = self._presentation(session_id)
                self.presentation_state = state.note_external_wait(waiting)
                if self.presentation_state is not state:
                    self.condition.notify_all()

        return TaskObservationSink(
            lambda update: self._offer(generation, update), recover, fail, audit_degraded,
            external_wait=external_wait,
        )

    def _presentation(self, session_id: str) -> TaskPresentationState:
        # Setup and Plan again can emit before publication. Neither supports pause.
        if self.presentation_state is None:
            return TaskPresentationState(self.task_id, session_id,
                                         supports_pause=_TASK_RECORD_PAUSE_SUPPORT.get(self.session_kind, False))
        if self.presentation_state.session_id != session_id:
            raise ObservationConflictError("task observation names another session")
        return self.presentation_state

    def _offer(self, generation: int, update: TaskDeliveryUpdate) -> None:
        with self.condition:
            if self.closing or generation != self.generation:
                return
            _validate_task_observation(update, expected_session_id=self.session_id)
            state = self._presentation(update.session_id)
            candidate = state.advance(update, self.clock())
            if self.terminal_record is not None:
                return
            if self.session_kind == "sync-execution":
                self._offer_execution_fact(update)
            if self.ordinary_integrity is not None and self.ordinary_integrity.session_id in (None, update.session_id):
                self.ordinary_integrity.offer(update)
            if type(update) is SessionRecordView:
                self.terminal_record = update
            elif update.body_type == "Terminal":
                self.terminal_event = deepcopy(update)
            self.presentation_state = candidate
            self.condition.notify_all()
        if candidate.progress_inconsistent and not state.progress_inconsistent:
            _LOG.error("task progress presentation became inconsistent")

    def _note_execution_gap(self, first_missed: int) -> None:
        minimum = self.execution_gap_minimum
        maximum = self.execution_gap_maximum
        if minimum is None or first_missed < minimum or first_missed > maximum:
            self.execution_revision = _next_execution_revision(self.execution_revision)
            self.execution_gap_minimum = first_missed if minimum is None else min(minimum, first_missed)
            self.execution_gap_maximum = first_missed if maximum is None else max(maximum, first_missed)

    def _offer_execution_fact(self, update: TaskDeliveryUpdate) -> None:
        if type(update) is not SessionEventView or self.execution_membership is None:
            return
        self._reduce_execution_fact(update.body_type, update.body)

    def _reduce_execution_fact(self, body_type: str, body: Mapping[str, object]) -> None:
        membership = self.execution_membership
        if body_type == "Gap":
            self._note_execution_gap(body["first_missed_seq"])
            return
        if body_type == "ItemOutcome":
            if body["phase"] != "execute":
                raise ObservationConflictError(
                    "execution operation result changed its phase"
                )
            target = self.execution_operation_results
            fact = {
                "result": body["result"],
                "reason": body["reason"],
                "recording": body["recording"],
                "recording_reason": body["recording_reason"],
                "detail_omitted_count": body["detail_omitted_count"],
            }
        elif body_type == "IntegrityOutcome":
            if body["phase"] != "verify":
                raise ObservationConflictError(
                    "automatic execution verification changed its phase"
                )
            target = self.execution_integrity_results
            fact = {
                "result": body["result"],
                "reason": body["reason"],
                "recording": body["recording"],
                "record_disposition": body["record_disposition"],
                "detail_omitted_count": body["detail_omitted_count"],
            }
        else:
            return
        operation_id = body["item_id"]
        if operation_id not in membership:
            raise ObservationConflictError(
                "execution result is outside the retained Plan"
            )
        previous = target.get(operation_id)
        if previous is not None:
            if previous != fact:
                raise ObservationConflictError(
                    "execution result replay changed its compact fact"
                )
            return
        next_revision = _next_execution_revision(self.execution_revision)
        target[operation_id] = fact
        self.execution_revision = next_revision


@dataclass(frozen=True, slots=True)
class _ExecutionRecovery:
    task_id: str
    request_id: str
    revision: int
    acknowledged: bool


@dataclass(slots=True)
class _StartResponse:
    command_id: str
    wire_intent: tuple[object, ...]
    participants: int = 0
    complete: bool = False
    delivery_retiring: bool = False
    result: TaskStartView | dict[str, object] | None = None
    failure_code: str | None = None
    retain_failure: bool = False
    inventory_command: bool = False
    execution_recovery: _ExecutionRecovery | None = None


@dataclass(frozen=True, slots=True)
class _StartFlavour:
    """The five per-flavour hooks of one registry start.

    ``TaskRegistry._start`` owns replay, the response, the delivery factory,
    failure classification and completion. ``reserve`` checks eligibility; an
    ``eager`` flavour opens its response there, under the registry lock and
    atomically with replay. ``attach`` runs inside the delivery factory and a
    lazy flavour opens its response there. ``rollback(opened)`` undoes the
    flavour's state, told whether a response was opened, and may return a
    recovered result.
    """

    reserve: Callable[[Callable[..., _StartResponse]], object]
    invoke: Callable[[Callable[[str], object]], object]
    attach: Callable[[str, Callable[..., _StartResponse]], object] | None
    publish: Callable[[object], object]
    rollback: Callable[[bool], object | None]
    eager: bool = False


class TaskRegistry:
    """Own adapter delivery generations, response replay, and current snapshots."""

    def __init__(
        self,
        lifecycle: TaskLifecyclePort,
        *,
        clock: Callable[[], float] = monotonic,
        snapshot_wait: float = 25.0,
    ) -> None:
        if not callable(clock):
            raise TypeError("task clock must be callable")
        if type(snapshot_wait) not in (int, float) or not 0 < snapshot_wait <= 25:
            raise ValueError("task observation wait must be within 25 seconds")
        self._lifecycle = lifecycle
        self._clock = clock
        self._snapshot_wait = snapshot_wait
        self._condition = Condition(Lock())
        self._tasks: dict[str, _TaskState] = {}
        self._plan_views: dict[str, PlanReviewState] = {}
        self._inventory_views: dict[str, InventoryReviewState] = {}
        self._provisional: dict[str, _TaskState] = {}
        self._rail: list[str] = []
        self._start_responses: OrderedDict[str, _StartResponse] = OrderedDict()
        self._close_receipts: OrderedDict[
            tuple[str, str | None], TaskCloseView | TaskShellView
        ] = OrderedDict()
        # Detached closes whose port call has not returned: their tombstone
        # is withheld until the slot is released.
        self._closes_in_flight: set[tuple[str, str | None]] = set()
        self._closing = False
        self.save_release: Callable[[str, str, str | None, bool, str | None], None] | None = None

    def bind_recovery_order(self, saved: tuple[str, ...]) -> Callable[[], tuple[str, ...]]:
        """Reserve cold ids before accepting any new shells or starts."""
        with self._condition:
            if self._rail:
                raise RuntimeError("task order is already in use")
            self._rail.extend(saved)
        return self.recovery_order

    def restore_tasks(self) -> None:
        """Make the reserved rail visible after database adoption, before commands."""
        restored = self._lifecycle.restore_tasks()
        saved = {item.saved.task_id: item.saved for item in restored}
        with self._condition:
            if tuple(saved) != tuple(self._rail) or self._tasks or self._closing:
                raise TaskUnavailableError("saved tasks cannot be reopened")
            for item in restored:
                task = item.saved
                predecessor = None
                if task.predecessor_id is not None:
                    prior = saved.get(task.predecessor_id)
                    predecessor = _Predecessor(
                        task.predecessor_id, task.predecessor_session, task.predecessor_run,
                        None if prior is None else "close-failed" if prior.close_only else "audit-degraded",
                    )
                recorded = task.browse is not None and task.browse.record
                self._tasks[task.task_id] = state = _TaskState(
                    task.task_id, None, self._clock, task_kind=item.task_kind,
                    setup_folders=item.folders, restored=None if item.held else item, predecessor=predecessor,
                    recorded_comparison=recorded, last_run_token=task.last_run,
                    # Without a saved release, a recording's audit is unknown.
                    run_degraded=task.degraded or (recorded and task.last_run is None),
                    restored_execution_run=task.last_run if task.execution_ran else None,
                    lost_inventory_audit=task.lost_inventory_audit, retiring=task.close_only,
                )
                if item.held:
                    state.unopened = True
                    state.opening_failed = task.queue.opening
                    state.session_id, state.request_id, state.session_kind = task.session_id, task.request_id, task.kind
                    if task.execution:
                        state.execution_session_id = task.session_id
                        state.plan_request_id = task.execution.plan_request_id
                        state.execution_revision = 1
                    else:
                        state.restored_check = True
                        state.ordinary_integrity = _InventoryIntegrityState(
                            task.kind, task.queue.location_id, frozenset(),
                            task.request_id, task.session_id, ledger_instance=task.ledger_instance_id,
                        )
                    # A restored hub starts after the saved prefix. Its empty
                    # replay buffer does not mean the observer lost progress.
                    state.presentation_state = replace(
                        state._presentation(task.session_id), last_reduced_sequence=item.last_committed_seq,
                        audit_degraded=task.queue.audit_gap,
                    )
                    current = self._lifecycle.reobserve_task(
                        task.task_id, task.session_id, state.sink(state.generation), item.last_committed_seq + 1,
                    )
                    with state.condition:
                        state.presentation_state = state._presentation(task.session_id).recover_lifecycle(
                            current.state, current.started_at is not None, current.resume_notice,
                        )

    def open_saved_task(self, task_id: str, session_id: str) -> None:
        self._open_input(self._require_task(task_id, session_id), explicit=True)

    def _open_input(self, task: _TaskState, *, explicit=False, release=False, skip_busy=False):
        with task.condition:
            if not task.unopened:
                return
            session_id, generation = task.session_id, task.generation
            if skip_busy and task.opening:
                return
            task.condition.wait_for(lambda: not task.opening or task.closing)
            if task.closing or task.session_id != session_id or task.generation != generation:
                raise RecoveryRefused("Saved work is no longer available.")
            if not task.unopened or task.terminal_record is not None:
                return
            if task.opening_failed and not explicit:
                raise RecoveryRefused("This task did not finish opening. Select Open anyway.")
            revision = task.execution_revision
            staged = replace(task, execution_operation_results={}, execution_integrity_results={})
            if task.restored_check:
                original = task.ordinary_integrity
                revision = original.revision
                staged.ordinary_integrity = replace(
                    original, items={}, path_rows=None if original.path_rows is None else {}, row_paths={},
                )
            task.opening = True

        def check():
            if (self._closing or task.closing or task.generation != generation
                    or task.session_id != session_id or task.terminal_record is not None):
                raise RecoveryRefused("Saved work is no longer available.")

        @contextmanager
        def guard():
            with task.condition:
                check()
                current = task.ordinary_integrity.revision if staged.restored_check else task.execution_revision
                if current != revision or not task.unopened:
                    raise RecoveryRefused("Saved work changed while opening. Try again.")
                yield

        def prepare(scope, items, progress, frozen_rows, projection):
            view = None
            if staged.restored_check:
                original = staged.ordinary_integrity
                subjects = CopiedSubjectScope(scope)
                if frozen_rows is None:
                    original.copied_scope = subjects
                else:
                    original.membership = frozen_rows
                original.asked = subjects.path_keys
                for item in items:
                    check()
                    original.add(item)
                if not release:
                    publication = self._lifecycle.get_held_inventory(staged.task_id, original.ledger_instance)
                    projection = publication.projection
                    view = InventoryReviewState(
                        staged.task_id, staged.request_id, projection, staged.setup_folders[-1].display,
                        None, None, None, scan_scope=None, selected_row_ids=self._saved_rows(staged, projection),
                        ledger_instance=original.ledger_instance,
                    )
            else:
                staged.execution_membership = dict.fromkeys(scope)
                for item in items:
                    check()
                    kind = "ItemOutcome" if item["item_type"] == "operation" else "IntegrityOutcome"
                    staged._reduce_execution_fact(kind, item)
                if not release:
                    view = self._plan_view(staged.task_id, staged.plan_request_id, projection)

            def install():
                if staged.restored_check:
                    task.ordinary_integrity = staged.ordinary_integrity
                else:
                    task.execution_membership = staged.execution_membership
                    task.execution_operation_results = staged.execution_operation_results
                    task.execution_integrity_results = staged.execution_integrity_results
                    task.execution_revision = staged.execution_revision
                if progress is not None:
                    task.presentation_state = task.presentation_state.restore_progress(progress)
                if view is not None:
                    views = self._inventory_views if staged.restored_check else self._plan_views
                    views[task.task_id] = view
                task.unopened = task.opening_failed = False

            return install

        try:
            interrupted = self._lifecycle.open_held_task(
                task.task_id, session_id, prepare, check=check, guard=guard, review=not release,
            )
            if interrupted is not None:
                with guard():
                    task.generation += 1
                    task.restored = interrupted
                    task.unopened = task.opening_failed = task.restored_check = False
                    task.session_id = task.request_id = task.session_kind = None
                    task.execution_session_id = task.plan_request_id = None
                    task.ordinary_integrity = task.presentation_state = None
                raise RecoveryRefused("Saved progress is invalid. Retry from Setup.")
        except (StopIteration, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise RecoveryRefused("The saved input is invalid. Stop this task and retry from Setup.") from None
        finally:
            with task.condition:
                task.opening = False
                task.condition.notify_all()

    @staticmethod
    def _saved_rows(task, projection):
        check = task.ordinary_integrity
        return frozenset(
            node.row.row_id for node in projection.nodes
            if node.row is not None and node.row.entry_kind is not None
            and node.row.entry_kind.value == "file" and node.row.rel_path_key in check.asked
            and (check.copied_scope is not None or node.row.row_id in check.membership)
        )

    def recovery_order(self) -> tuple[str, ...]:
        with self._condition:
            return tuple(self._rail)

    def _reserve_locked(self, task: _TaskState) -> None:
        # Publication changes visibility only. Replies may arrive in any order.
        if task.predecessor is None:
            self._rail.append(task.task_id)
        else:
            self._rail.insert(self._rail.index(task.predecessor.task_id) + 1, task.task_id)
        self._provisional[task.task_id] = task

    def create_task_shell(self, command_id: str) -> TaskShellView:
        """Publish one lifecycle-owned task without a session or domain result."""

        _require_opaque_id(command_id, "task command id")
        registered: _TaskState | None = None

        def delivery_factory(task_id: str) -> None:
            nonlocal registered
            if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
                raise RuntimeError("application task id is invalid")
            with self._condition:
                if self._closing:
                    raise TaskUnavailableError("task registry is closing")
                while task_id in self._provisional and not self._closing:
                    self._condition.wait()
                if self._closing:
                    raise TaskUnavailableError("task registry is closing")
                existing = self._tasks.get(task_id)
                if existing is not None:
                    if existing.command_id != command_id or existing.session_id is not None:
                        raise RuntimeError("application reused an adapter task id")
                    return
                task = _TaskState(task_id, command_id, self._clock)
                self._reserve_locked(task)
                registered = task
                self._condition.notify_all()

        try:
            result = self._lifecycle.create_task_shell(command_id, delivery_factory)
            if type(result) is not TaskShellView:
                raise RuntimeError("task lifecycle returned invalid shell data")
            result.__post_init__()
            with self._condition:
                if registered is not None:
                    if self._provisional.get(result.task_id) is not registered:
                        raise RuntimeError("task shell publication is unavailable")
                    self._provisional.pop(result.task_id, None)
                    self._tasks[result.task_id] = registered
                    self._condition.notify_all()
                task = self._tasks.get(result.task_id)
                if (
                    task is None
                    or task.command_id != command_id
                    or task.session_id is not None
                ):
                    raise RuntimeError("task shell publication is unavailable")
            return result
        except BaseException:
            if registered is not None:
                self._discard_provisional(registered)
            raise

    def list_tasks(self) -> TaskListView:
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            pending = [
                (entry, entry.execution_recovery) for entry in self._start_responses.values()
                if entry.complete and entry.execution_recovery is not None
            ]
        for entry, recovery in pending:
            self._resolve_execution(entry, recovery)
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            tasks = tuple(self._task_summary(self._tasks[key]) for key in self._rail if key in self._tasks)
        return TaskListView(tasks)

    def _task_summary(self, task: _TaskState) -> TaskSummaryView:
        """One task as the list shows it; the caller holds the registry lock."""

        with task.condition:
            prior = task.predecessor
            session_id = (
                task.prior_session_id
                if task.transition and task.prior_session_id is not None
                else task.session_id
            )
            delivery = task.prior_delivery if task.transition and task.prior_delivery else task
            if session_id is None:
                session_state = None
            elif delivery.session_released and delivery.terminal_record is not None:
                session_state = delivery.terminal_record.state
            else:
                session_state = "active"
            return TaskSummaryView(
                task.task_id,
                session_id,
                session_state,
                delivery.session_released,
                task.task_kind,
                task.request_id,
                task.plan_request_id,
                delivery.session_kind,
                delivery.execution_session_id,
                None if prior is None else TaskPredecessorView(
                    prior.task_id, prior.run_token,
                    prior.reason if prior.task_id in self._tasks else None,
                ),
                task.scan_unread,
                bool(task.unanswered),
                self._mismatch_cleared_locked(task),
                None if task.restored is None else task.restored.saved.session_id,
                ("opening" if task.opening_failed else "check" if task.restored_check
                 else None if task.restored is None else "close-only" if task.retiring else task.restored.state),
                tuple(folder.rail_label for folder in task.setup_folders),
            )

    @staticmethod
    def _mismatch_cleared_locked(task: _TaskState) -> bool | None:
        return None if task.execution_summary is None else task.execution_mismatch_cleared

    @staticmethod
    def _execution_summary_locked(task: _TaskState) -> dict[str, object]:
        retained = task.execution_summary
        record = task.execution_terminal_record
        matching_record = (
            retained is not None
            and record is not None
            and record.kind == "sync-execution"
            and record.session_id == task.execution_session_id
        )
        gap = None
        if task.execution_gap_minimum is not None:
            gap = {
                "minimum_first_missed_seq": task.execution_gap_minimum,
                "maximum_first_missed_seq": task.execution_gap_maximum,
            }
        return {
            "execution_revision": task.execution_revision,
            "session_id": task.execution_session_id,
            "result": None if retained is None else retained.result,
            "mismatch_cleared": TaskRegistry._mismatch_cleared_locked(task),
            "started_at": record.started_at if matching_record else None,
            "ended_at": record.ended_at if matching_record else None,
            "failed_operation_count": (
                None if retained is None else retained.failed_operation_count
            ),
            "disk_capacity_failure_count": (
                None if retained is None else retained.disk_capacity_failure_count
            ),
            "has_successful_copied_files": (
                None if retained is None else retained.has_successful_copied_files
            ),
            "gap": gap,
            "trash_location": None if retained is None else retained.trash_location,
            "refusal": None if retained is None or retained.refusal is None else {
                "origin": retained.refusal.origin,
                "codes": list(retained.refusal.codes),
            },
        }

    def _decorate_plan_summary_locked(
        self,
        task: _TaskState,
        summary: dict[str, object],
    ) -> dict[str, object]:
        return {
            **summary,
            "selection_state": self._lifecycle.get_plan_selection_phase(
                summary["request_id"], summary["selection_revision"],
            ),
            "execution": self._execution_summary_locked(task),
        }

    def replay_start(
        self,
        command_id: str,
        wire_intent: tuple[object, ...],
    ) -> TaskStartView | None:
        """Return an exact retained wire replay before volatile slots resolve."""

        return self._start(command_id, wire_intent, None)

    def _start(
        self,
        command_id: str,
        wire_intent: tuple[object, ...],
        flavour: _StartFlavour | None,
    ) -> object:
        """Run one start: replay, reserve, attach, publish, cleanup, complete.

        With no flavour this only replays, returning None when nothing is
        retained. A failure before a response exists propagates raw.
        """

        _require_opaque_id(command_id, "task command id")
        response: _StartResponse | None = None

        def open_response(
            task: _TaskState | None = None,
            inventory: bool = False,
        ) -> _StartResponse:
            # The one response constructor; callers hold the registry lock.
            nonlocal response
            response = self._open_start_response_locked(
                command_id, wire_intent, task, inventory,
            )
            self._condition.notify_all()
            return response

        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            retained = self._start_responses.get(command_id)
            if retained is not None:
                if retained.wire_intent != wire_intent:
                    raise TaskIntentConflictError("task command intent conflicts")
                retained.participants += 1
                self._start_responses.move_to_end(command_id)
            elif flavour is not None and flavour.eager:
                flavour.reserve(open_response)
        if retained is not None:
            try:
                return self._await_start_response(retained)
            finally:
                self._leave_start_response(retained)
        if flavour is None:
            return None
        if not flavour.eager:
            flavour.reserve(open_response)

        def delivery_factory(delivered_task_id: str) -> object:
            assert flavour.attach is not None
            return flavour.attach(delivered_task_id, open_response)

        candidate: object | None = None
        result: object | None = None
        failure_code: str | None = None
        try:
            candidate = flavour.invoke(delivery_factory)
            result = flavour.publish(candidate)
        except BaseException as error:
            if response is None:
                flavour.rollback(False)
                raise
            failure_code = _classify_start_failure(error)
            _retire_exception_graph(error)
            candidate = None
            # A recovered result wins: every reader consults result first.
            try:
                result = flavour.rollback(True)
            except BaseException as cleanup_error:
                # Never strand a joined caller or report a definitive refusal
                # when the original effect could not be reconciled.
                failure_code = (_START_FAILURE_GENERIC if isinstance(cleanup_error, Exception)
                                else _START_FAILURE_INTERRUPTED)
                _retire_exception_graph(cleanup_error)
        if response is None:
            return result
        with self._condition:
            response.result = result
            response.failure_code = failure_code
            response.complete = True
            self._condition.notify_all()
        try:
            if result is not None:
                return result
            assert failure_code is not None
            _raise_start_failure(failure_code)
        finally:
            self._leave_start_response(response)

    def _open_start_response_locked(
        self,
        command_id: str,
        wire_intent: tuple[object, ...],
        task: _TaskState | None,
        inventory: bool,
    ) -> _StartResponse:
        prior = self._start_responses.get(command_id)
        # A failed, unretained original that its owner has not yet left is
        # replaced, as a retry of the same command may attach in that window.
        if prior is not None and not (
            prior.complete and prior.result is None and not prior.retain_failure
        ):
            raise RuntimeError("application repeated a task delivery factory")
        # The inventory command pool's only admission; callers hold both locks.
        if inventory and self._inventory_command_count_locked() >= _INVENTORY_COMMAND_CAPACITY:
            raise InventoryCommandCapacityError("Inventory command capacity is full")
        response = _StartResponse(
            command_id, wire_intent, participants=1,
            retain_failure=inventory, inventory_command=inventory,
        )
        self._start_responses[command_id] = response
        if task is not None:
            task.start_response_ids.add(command_id)
        return response

    def read_setup_options(self) -> SetupOptionsView:
        return self._lifecycle.read_setup_options()

    def commit_setup_defaults(self, patch: SemanticSettingsPatchView) -> SetupOptionsView:
        return self._lifecycle.commit_setup_defaults(patch)

    def prepare_setup_options(self, value: SetupOptionsView) -> SetupOptionsView:
        return self._lifecycle.prepare_setup_options(value)

    def remembered_locations(self) -> RememberedLocations:
        return self._lifecycle.remembered_locations()

    def admit_location_candidate(self, candidate: LocationCandidate):
        return self._lifecycle.admit_location_candidate(candidate)

    # Presets (M2-B13a) are not task-bound: plain passes to the lifecycle.

    def read_presets(self):
        return self._lifecycle.read_presets()

    def probe_presets(self):
        return self._lifecycle.probe_presets()

    def save_sync_preset(self, name, source, target, options):
        return self._lifecycle.save_sync_preset(name, source, target, options)

    def save_inventory_preset(self, name, root):
        return self._lifecycle.save_inventory_preset(name, root)

    def rename_preset(self, name, new_name):
        return self._lifecycle.rename_preset(name, new_name)

    def delete_preset(self, name):
        return self._lifecycle.delete_preset(name)

    def reorder_presets(self, kind, names, from_index, to_index):
        return self._lifecycle.reorder_presets(kind, names, from_index, to_index)

    def recover_presets(self):
        return self._lifecycle.recover_presets()

    def apply_preset(self, name):
        return self._lifecycle.apply_preset(name)

    # History reads (M2-B6) and a run's note (M2-B11) are not task-bound either: plain passes.

    def list_history_page(self, limit, *, activity_kind, since, until, after):
        return self._lifecycle.list_history_page(
            limit, activity_kind=activity_kind, since=since, until=until, after=after,
        )

    def get_history_summary(self, run_token):
        return self._lifecycle.get_history_summary(run_token)

    def get_history_items(
        self, run_token, *, after_order, through_order, removed_item_count, limit,
    ):
        return self._lifecycle.get_history_items(
            run_token, after_order=after_order, through_order=through_order,
            removed_item_count=removed_item_count, limit=limit,
        )

    def save_history_note(self, run_token, expected, note):
        return self._lifecycle.save_history_note(run_token, expected, note)

    # The Data page's reads and its forget and purge (M2-B3a) are not
    # task-bound: the service checks the window's tasks itself.

    def read_ledger_instance(self):
        return self._lifecycle.read_ledger_instance()

    def require_ledger_instance(self, expected):
        self._lifecycle.require_ledger_instance(expected)

    def list_locations(self, *, after, query=""):
        return self._lifecycle.list_locations(after=after, query=query)

    def read_location_counts(self, location_id):
        return self._lifecycle.read_location_counts(location_id)

    def review_forget(self, location_id):
        return self._lifecycle.review_forget(location_id)

    def commit_forget(self, location_id, token):
        return self._lifecycle.commit_forget(location_id, token)

    def read_settings(self):
        return self._lifecycle.read_settings()

    def save_changed_settings(self, patch, *, all_details_days=None, changes_days=None):
        return self._lifecycle.save_changed_settings(
            patch, all_details_days=all_details_days, changes_days=changes_days,
        )

    def review_prune(self, *, all_details_days, changes_days):
        return self._lifecycle.review_prune(all_details_days=all_details_days, changes_days=changes_days)

    def commit_prune(self, token, *, enable=None):
        return self._lifecycle.commit_prune(token, enable=enable)

    def disable_auto_prune(self):
        return self._lifecycle.disable_auto_prune()

    def prune_status(self):
        return self._lifecycle.prune_status()

    def review_purge(self, location_id):
        return self._lifecycle.review_purge(location_id)

    def commit_purge(self, location_id, token):
        return self._lifecycle.commit_purge(location_id, token)

    def list_database_leftovers(self):
        return self._lifecycle.list_database_leftovers()

    # Its databases (M2-B3b) are the service's own work, and no task's either.

    def check_databases(self):
        return self._lifecycle.check_databases()

    def backup_databases(self):
        return self._lifecycle.backup_databases()

    def delete_database_file(self, role, token):
        return self._lifecycle.delete_database_file(role, token)

    def review_restore(self, role, backup):
        return self._lifecycle.review_restore(role, backup)

    def restore_database(self, role, backup, *, listed):
        return self._lifecycle.restore_database(role, backup, listed=listed)

    def desktop_guidance(self):
        return self._lifecycle.desktop_guidance()

    def read_task_setup(self, task_id: str) -> TaskSetupSnapshotView:
        task = self._setup_task(task_id)
        with task.condition:
            folders = task.setup_folders
        if not folders:
            return TaskSetupSnapshotView(
                "default",
                None,
                None,
                None,
                None,
                self._lifecycle.read_setup_options(),
            )
        setup = self._lifecycle.read_task_setup(task_id)
        source, target, root = (
            (*folders, None) if setup.task_kind not in ("inventory", "storage") else (None, None, *folders)
        )
        # Read last, so the answer is about the task as it is now.
        with task.condition:
            can_edit = self._setup_editable_locked(task)
        return TaskSetupSnapshotView(
            "frozen", setup.task_kind, source, target, root,
            setup.options, setup.plan_again, can_edit, task.recorded_comparison,
        )

    def edit_task_setup(
        self, task_id: str,
    ) -> tuple[TaskSetupDraftView, tuple[TaskSetupLocationView, ...]]:
        """A started task's Setup with its folders admitted afresh, and the
        folders as it started on them. The task is only read."""

        task = self._setup_task(task_id)
        with task.condition:
            if not self._setup_editable_locked(task):
                raise TaskUnavailableError("task Setup cannot be edited now")
            folders = task.setup_folders
        return self._lifecycle.admit_task_setup(task_id), folders

    def _setup_task(self, task_id: str) -> _TaskState:
        if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
            raise TaskUnavailableError("task is unavailable")
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            task = self._tasks.get(task_id)
        if task is None:
            raise TaskUnavailableError("task is unavailable")
        return task

    @staticmethod
    def _setup_editable_locked(task: _TaskState) -> bool:
        """Whether Edit setup opens: a started task whose latest session ended.

        A running, paused or waiting session has not ended, and a retiring
        task is going. The terminal event counts, as it can reach the page
        before the record does.
        """

        if task.task_kind in BROWSE_KINDS:
            return False
        if task.restored is not None:
            return task.restored.can_restart and not (task.retiring or task.closing)
        ended = task.terminal_event is not None or task.terminal_record is not None
        return bool(task.setup_folders) and ended and not task.retiring

    def start_setup_plan(
        self,
        task_id: str,
        source: LocationCandidate,
        target: LocationCandidate,
        options: SetupOptionsView,
        *,
        command_id: str,
        wire_intent: tuple[object, ...],
    ) -> TaskStartView:
        return self._start_existing_task(
            task_id,
            command_id,
            wire_intent,
            lambda factory: self._lifecycle.start_task_setup_plan(
                task_id,
                source,
                target,
                options,
                command_id=command_id,
                signature=wire_intent,
                delivery_factory=factory,
            ),
        )

    def start_comparison(self, task_id, session_id, a, b, record, *, command_id, wire_intent):
        def start(factory, retire=False):
            return self._lifecycle.start_task_comparison(
                task_id, session_id, a, b, record, retire=retire, command_id=command_id,
                signature=wire_intent, delivery_factory=factory,
            )

        return self._start_browse(task_id, session_id, command_id, wire_intent, start)

    def start_storage(self, task_id, session_id, path, *, command_id, wire_intent):
        def start(factory, retire=False):
            return self._lifecycle.start_task_storage(
                task_id, session_id, path, retire=retire, command_id=command_id,
                signature=wire_intent, delivery_factory=factory,
            )

        return self._start_browse(task_id, session_id, command_id, wire_intent, start)

    def _start_browse(self, task_id, session_id, command_id, wire_intent, start):
        if session_id is None:
            return self._start_existing_task(task_id, command_id, wire_intent, start)
        return self.start_replacement(
            task_id, session_id, None, None, accept_loss=False, command_id=command_id,
            wire_intent=wire_intent, browse=start,
        )

    def start_setup_inventory(
        self,
        task_id: str,
        root: LocationCandidate,
        *,
        command_id: str,
        wire_intent: tuple[object, ...],
    ) -> TaskStartView:
        return self._start_existing_task(
            task_id,
            command_id,
            wire_intent,
            lambda factory: self._lifecycle.start_task_setup_inventory(
                task_id,
                root,
                command_id=command_id,
                signature=wire_intent,
                delivery_factory=factory,
            ),
        )

    def start_plan_again(
        self,
        old_task_id: str,
        *,
        source_mount: str | None,
        target_mount: str | None,
        command_id: str,
        wire_intent: tuple[object, ...],
    ) -> TaskStartView:
        replay = self.replay_start(command_id, wire_intent)
        if replay is not None:
            return replay
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            old = self._tasks.get(old_task_id)
        if old is None:
            raise TaskUnavailableError("task is unavailable")
        with old.condition:
            if (
                old.task_kind != "sync-plan"
                or old.plan_request_id is None
                or old.retiring
                or old.transition
            ):
                raise TaskUnavailableError("task is unavailable")
            request_id = old.plan_request_id
            old.transition = True
            old.condition.notify_all()
        try:
            return self._start_new_task(
                command_id,
                wire_intent,
                lambda factory: self._lifecycle.start_task_plan_again(
                    old_task_id,
                    request_id,
                    source_mount=source_mount,
                    target_mount=target_mount,
                    command_id=command_id,
                    signature=wire_intent,
                    delivery_factory=factory,
                ),
            )
        finally:
            with old.condition:
                old.transition = False
                old.condition.notify_all()

    def start_replacement(
        self,
        old_task_id: str,
        session_id: str,
        folders: tuple[LocationCandidate, ...] | None,
        options: SetupOptionsView | None,
        *,
        accept_loss: bool,
        command_id: str,
        wire_intent: tuple[object, ...],
        browse: Callable[[TaskDeliveryFactory, bool], object] | None = None,
    ) -> object:
        """Start a new task in place of a finished one, then close that one.

        Without ``folders`` the task's own Setup starts again. The answer is
        the new task's start, or the confirmation its lost selection needs.
        A run whose audit is degraded stays listed beside its replacement.
        """

        self._require_task_identity(old_task_id, session_id)
        while True:
            replay = self.replay_start(command_id, wire_intent)
            if replay is not None:
                return replay
            with self._condition:
                if self._closing:
                    raise TaskUnavailableError("task registry is closing")
                if command_id in self._start_responses:
                    continue
                old = self._tasks.get(old_task_id)
                if old is None:
                    raise TaskUnavailableError("task is unavailable")
                with old.condition:
                    if (old.task_kind in BROWSE_KINDS) != (browse is not None):
                        raise TaskUnavailableError("replacement kind changed")
                    if old.replacement_command_id != command_id:
                        predecessor = self._replaceable_locked(old, session_id, folders)
                        old.transition = True
                        old.replacement_command_id = command_id
                        old.condition.notify_all()
                        break
            with old.condition:
                old.condition.wait_for(
                    lambda: old.replacement_command_id != command_id
                )
        keep = predecessor.reason is not None

        def end_transition() -> None:
            old.transition = False
            old.replacement_command_id = None
            old.condition.notify_all()

        def close_replaced(child: _TaskState) -> None:
            # The child is started: nothing here may undo that.
            try:
                if old.restored is not None:
                    with old.condition:
                        old.retiring = True
                        self._claim_shell_locked(old)
                    self._close_claimed_shell(old)
                    return
                with old.condition:
                    delivery = self._retire_task_locked(old)
                    end_transition()
                self._close_retired_task(old, session_id, delivery)
            except BaseException as error:
                _retire_exception_graph(error)
                _LOG.error("a replaced task could not be closed")
                with child.condition:
                    child.predecessor = replace(predecessor, reason="close-failed")

        try:
            return self._start_new_task(
                command_id,
                wire_intent,
                lambda factory: browse(factory, not keep) if browse else self._lifecycle.start_task_replacement(
                    old_task_id,
                    session_id,
                    old.task_kind,
                    folders,
                    options,
                    accept_loss=accept_loss,
                    retire_plan=not keep,
                    command_id=command_id,
                    signature=wire_intent,
                    delivery_factory=factory,
                ),
                predecessor=predecessor,
                published=None if keep else close_replaced,
            )
        finally:
            with old.condition:
                if old.replacement_command_id == command_id:
                    end_transition()

    def _replaceable_locked(
        self, task: _TaskState, session_id: str, folders: tuple[LocationCandidate, ...] | None,
    ) -> _Predecessor:
        """Require a finished task no replacement has taken, and fix its route.

        The route reads only what the task noted of its own runs, never
        History: a task with a run whose audit is degraded is kept.
        """

        if task.restored is not None:
            ready = task.restored.can_restart and not task.closing and task.restored.saved.session_id == session_id
        else:
            ready = task.session_id == session_id and task.terminal_record is not None and task.session_released
        if (
            not task.setup_folders
            or (folders is not None and len(folders) != len(task.setup_folders))
            or not ready
            or task.transition
            or task.retiring
            or any(
                other.predecessor is not None
                and other.predecessor.task_id == task.task_id
                for other in self._tasks.values()
            )
        ):
            raise TaskUnavailableError("task is unavailable")
        run_token, prior = task.last_run_token, task.predecessor
        if run_token is None and prior is not None:
            run_token = prior.run_token
        return _Predecessor(
            task.task_id, session_id, run_token,
            "audit-degraded" if task.run_degraded else None,
        )

    @staticmethod
    def _note_run_locked(task: _TaskState, record: SessionRecordView) -> None:
        """Note a released session's run for a later replacement or bulk close.

        Recorded comparisons keep their run even on cancellation.
        """

        execution = task.execution_summary
        task.last_run_token, task.run_degraded, task.lost_inventory_audit = released_run_facts(
            record.kind, record.state, record.result.disposition, record.result.audit, task.request_id,
            execution.run_id if execution is not None and execution.result.disposition == "ran"
            else task.restored_execution_run,
            task.last_run_token, task.run_degraded, task.lost_inventory_audit,
            checked_files=record.result.integrity != "not-run",
            recorded_comparison=task.recorded_comparison,
        )

    def comparison_blocker(self, task_id: str, session_id: str) -> str | None:
        task = self._require_task(task_id, session_id)
        if task.task_kind not in BROWSE_KINDS:
            raise TaskUnavailableError("comparison unavailable")
        blocker = self._lifecycle.local_blocker(session_id)
        if blocker is None:
            return None
        with self._condition:
            return next((item.task_id for item in self._tasks.values() if item.session_id == blocker), None)

    @staticmethod
    def _require_browse_locked(task: _TaskState, kind: str) -> None:
        if (task.task_kind != kind or task.transition or task.retiring or not task.session_released
                or task.terminal_record is None or task.terminal_record.state != "completed"):
            raise TaskUnavailableError("comparison is unavailable")

    def _require_recorded_comparison(self, task_id: str, request_id: str) -> None:
        task = self._setup_task(task_id)
        with task.condition:
            self._require_browse_locked(task, "comparison")
            if not task.recorded_comparison or task.request_id != request_id:
                raise TaskUnavailableError("recorded comparison is unavailable")

    def review_adoption(self, task_id: str, request_id: str, node_id: str | None, review_id: str) -> dict[str, object]:
        self._require_recorded_comparison(task_id, request_id)
        return asdict(self._lifecycle.review_task_adoption(task_id, request_id, node_id, review_id))

    def dismiss_adoption(self, task_id: str, request_id: str, review_id: str) -> dict[str, object]:
        self._require_recorded_comparison(task_id, request_id)
        return {"dismissed": self._lifecycle.dismiss_task_adoption(task_id, request_id, review_id)}

    def commit_adoption(self, task_id: str, request_id: str, token: str, direction: str) -> dict[str, object]:
        self._require_recorded_comparison(task_id, request_id)
        return asdict(self._lifecycle.commit_task_adoption(task_id, request_id, token, direction))

    def shell_paths(self, view, task_id, request_id, expected_revision, node_id):
        """Capture the addressed row. No filesystem probes under a task lock."""
        task = self._setup_task(task_id)
        with task.condition:
            if task.retiring or task.transition or (task.closing and not task.session_released):
                return {}
            if view in ("plan", "inventory"):
                owner = self._plan_views if view == "plan" else self._inventory_views
                review = owner.get(task_id)
                if not review or review.request_id != request_id or review.view_revision != expected_revision:
                    return {}
                return review.shell_paths(node_id)
            self._require_browse_locked(task, view)
            if task.request_id != request_id:
                return {}
            if view == "comparison":
                comparison = task.comparison
                if not comparison or comparison.revision != expected_revision:
                    return {}
                node = comparison.snapshot.tree.node_for_id(node_id)
                index = comparison.visible.visible_index_by_source_position[node.position]
                if not comparison.focus.depth < index < len(comparison.visible.visible_positions):
                    return {}
                row = comparison.snapshot.rows[node.position]
                return {side: root.child(value.path if value else node.rel_path)
                        for side, root, value in zip(("a", "b"), comparison.snapshot.roots, (row.a, row.b))}
            storage = task.storage
            # A listing in progress can be waiting on a disk.
            if not storage or not storage.lock.acquire(blocking=False):
                return {}
            try:
                if storage.revision != expected_revision or storage.focus is None:
                    return {}
                return storage.shell_paths(node_id)
            finally:
                storage.lock.release()

    def read_storage(self, task_id: str, action: str, **gesture) -> dict[str, object]:
        task = self._setup_task(task_id)
        with task.condition:
            self._require_browse_locked(task, "storage")
            if task.storage is None:
                task.storage = StorageReview(self._lifecycle.get_task_storage(task_id, task.request_id))
            view = task.storage
        # Never wait for a live directory read under the task lock.
        with view.lock:
            with task.condition:
                self._require_browse_locked(task, "storage")
            if action == "summary":
                return view.summary()
            if action == "update":
                return view.update(**gesture)
            if action == "window":
                return view.window(**gesture)
            raise ValueError("unknown Storage action")

    def read_comparison(self, task_id: str, action: str, **gesture) -> dict[str, object]:
        task = self._setup_task(task_id)
        with task.condition:
            self._require_browse_locked(task, "comparison")
            if task.comparison is None:
                task.comparison = ComparisonReview(self._lifecycle.get_task_comparison(task_id, task.request_id))
            view = task.comparison
            if action == "summary":
                return view.summary()
            if action == "update":
                return view.update(**gesture)
            if action == "window":
                return view.window(**gesture)
            if action == "detail":
                return view.detail(**gesture)
            raise ValueError("unknown comparison action")

    def _require_inventory_task_locked(self, task: _TaskState) -> None:
        if (self._closing or task.task_kind not in {"inventory", "sync-plan"} or task.request_id is None
                or task.session_id is None or (task.transition and not task.inventory_visibility_pending)
                or task.retiring or task.restored_check
                or (task.task_kind == "sync-plan" and task.execution_session_id is None)):
            raise TaskUnavailableError("inventory task is unavailable")

    def _require_inventory_read_task_locked(self, task: _TaskState) -> None:
        if task.restored_check and not (self._closing or task.retiring or task.transition):
            return
        if task.task_kind == "inventory":
            self._require_inventory_task_locked(task)
            return
        if (self._closing or task.task_kind != "sync-plan" or task.plan_request_id is None
                or task.session_id is None or task.execution_session_id is None
                or task.execution_terminal_record is None
                or task.transition or task.retiring):
            raise TaskUnavailableError("execution inventory is unavailable")

    def open_inventory_view(self, task_id: str) -> dict[str, object]:
        with self._condition:
            task = self._tasks.get(task_id)
            if task is None:
                raise TaskUnavailableError("inventory task is unavailable")
        if task.restored_check:
            self._open_input(task)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if task.inventory_visibility_pending:
                return self._inventory_views[task_id].summary()
            while task.inventory_view_loading:
                task.condition.wait()
                self._require_inventory_read_task_locked(task)
            existing = self._inventory_views.get(task_id)
            if existing is not None and existing.request_id == task.request_id and not task.inventory_view_dirty:
                return existing.summary()
            if not task.restored_check and (not task.session_released or task.terminal_record is None):
                if existing is not None:
                    return existing.summary()
                raise TaskUnavailableError("inventory terminal session is not released")
            identity = (task.session_id, task.request_id, task.generation)
            scan_activity = task.session_kind == "inventory"
            unanswered = task.unanswered
            prior_revision = None if existing is None else existing.view_revision
            task.inventory_view_loading = True
        try:
            if task.restored_check:
                ledger_instance = task.ordinary_integrity.ledger_instance
                publication = self._lifecycle.get_held_inventory(task_id, ledger_instance)
                projection, root_path, details = publication.projection, task.setup_folders[-1].display, None
            elif task.task_kind == "sync-plan":
                publication = self._lifecycle.get_task_execution_inventory(
                    task_id, task.plan_request_id, task.execution_session_id,
                    ledger_instance=None if existing is None else existing.ledger_instance)
                projection, root_path, details = publication.projection, publication.root_path, publication.scan_details
                ledger_instance = publication.ledger_instance
            else:
                projection, details = self._lifecycle.get_task_inventory_projection(task_id, identity[1])
                root_path, ledger_instance = details.resolution.root_path, details.ledger_instance
            make_view = InventoryReviewState if existing is None else existing.replacement
            args = (task_id, identity[1]) if existing is None else (identity[1],)
            selection = {}
            if existing is None and task.restored_check:
                selection["selected_row_ids"] = self._saved_rows(task, projection)
            if (existing is None and scan_activity and details is not None
                    and details.request_id == identity[1]):
                selection["selected_row_ids"] = frozenset(
                    node.row.row_id for node in projection.nodes
                    if node.row is not None and node.row.entry_kind is not None
                    and node.row.entry_kind.value == "file")
            view = make_view(*args,
                projection, root_path,
                None if details is None else details.complete,
                None if details is None else details.observed_count,
                None if details is None else details.missing_count,
                scan_scope=None if details is None else inventory_scan_scope(details),
                scan_request_id=None if details is None else details.request_id,
                recall=None if details is None else details.recall,
                ledger_instance=ledger_instance,
                **selection,
            )
            if unanswered and existing is not None:
                unanswered = unanswered_in_inventory(
                    unanswered, existing.projection, projection, ledger_instance)
        except BaseException:
            with task.condition:
                task.inventory_view_loading = False
                task.condition.notify_all()
            raise
        with self._condition:
            with task.condition:
                task.inventory_view_loading = False
                task.condition.notify_all()
                if self._closing or self._tasks.get(task_id) is not task:
                    raise TaskUnavailableError("inventory task is unavailable")
                self._require_inventory_read_task_locked(task)
                if identity != (task.session_id, task.request_id, task.generation):
                    raise TaskUnavailableError("inventory task changed")
                if existing is not None and existing.view_revision != prior_revision:
                    return existing.summary(disposition="conflict")
                if existing is not None and existing.ledger_instance != view.ledger_instance:
                    # Its item ids name the replaced ledger's rows.
                    task.ordinary_integrity = None
                self._inventory_views[task_id] = view
                task.inventory_view_dirty = False
                task.unanswered = unanswered
                return view.summary(disposition="opened")

    def _require_inventory_view(self, task_id: str) -> tuple[_TaskState, InventoryReviewState]:
        with self._condition:
            task = self._tasks.get(task_id)
            if task is None:
                raise TaskUnavailableError("inventory task is unavailable")
        with task.condition:
            self._require_inventory_read_task_locked(task)
            view = self._inventory_views.get(task_id)
            if view is None:
                raise TaskUnavailableError("inventory view is unavailable")
        return task, view

    def get_inventory_anchor(self, task_id: str, *, session_id: str,
                             expected_revision: int, item_id: str) -> dict[str, object]:
        task, view = self._require_inventory_view(task_id)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if self._inventory_views.get(task_id) is not view:
                raise TaskUnavailableError("inventory view is unavailable")
            ordinary = task.ordinary_integrity
            if (task.session_id != session_id or expected_revision != view.view_revision
                    or ordinary is None or ordinary.session_id != session_id
                    or ordinary.request_id != task.request_id
                    or task.session_kind != ordinary.mode
                    or ordinary.location_id != view.projection.location_id):
                return {"disposition": "conflict", "view_revision": view.view_revision,
                        "node_id": None, "index": None}
            prefix = f"{ordinary.location_id}:"
            if not item_id.startswith(prefix) or not (row_id := item_id[len(prefix):]):
                raise ValueError("inventory anchor item is outside the ordinary location")
            if ordinary.copied_scope is None:
                if row_id not in ordinary.membership:
                    raise ValueError("inventory anchor item is outside the selected scope")
            elif row_id in view.projection.node_id_by_row_id:
                row = view.projection.row_for_id(row_id)
                if ordinary.copied_scope.admit(row.rel_path, row_id, ordinary.path_rows or {}, ordinary.row_paths) is None:
                    raise ValueError("inventory anchor item is outside the copied scope")
            return view.row_anchor(expected_revision=expected_revision, row_id=row_id)

    def update_inventory_view(self, task_id: str, **gesture) -> dict[str, object]:
        task, view = self._require_inventory_view(task_id)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if self._inventory_views.get(task_id) is not view:
                raise TaskUnavailableError("inventory view is unavailable")
            return view.update(**gesture)

    def set_inventory_selection(self, task_id: str, request_id: str, *,
                                expected_revision: int, node_id: str | None,
                                selected: bool, expected_highlight_revision: int | None = None) -> dict[str, object]:
        task, view = self._require_inventory_view(task_id)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if (self._inventory_views.get(task_id) is not view or task.transition
                    or task.inventory_view_dirty or task.inventory_view_loading
                    or not task.session_released or task.terminal_record is None
                    or task.request_id != view.request_id):
                raise TaskUnavailableError("inventory selection requires the current released view")
            if expected_highlight_revision is not None:
                return view.set_highlighted_selection(request_id=request_id, expected_revision=expected_revision,
                    expected_highlight_revision=expected_highlight_revision, selected=selected)
            return view.set_selection(request_id=request_id, expected_revision=expected_revision,
                                      node_id=node_id, selected=selected)

    def mutate_inventory_highlight(self, task_id: str, *, expected_view_revision: int,
                                   expected_highlight_revision: int, gesture: str,
                                   node_id: str | None) -> dict[str, object]:
        task, view = self._require_inventory_view(task_id)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if self._inventory_views.get(task_id) is not view:
                raise TaskUnavailableError("inventory view is unavailable")
            return view.mutate_highlight(expected_view_revision=expected_view_revision,
                expected_highlight_revision=expected_highlight_revision, gesture=gesture, node_id=node_id)

    def set_inventory_highlighted_selection(self, task_id: str, request_id: str, *,
                                            expected_revision: int, expected_highlight_revision: int,
                                            selected: bool) -> dict[str, object]:
        return self.set_inventory_selection(task_id, request_id, expected_revision=expected_revision,
            expected_highlight_revision=expected_highlight_revision, node_id=None, selected=selected)

    def refresh_inventory(
        self, task_id: str, request_id: str, *, expected_revision: int,
        node_id: str | None, command_id: str, wire_intent: tuple[object, ...],
    ) -> TaskStartView:
        return self._start_inventory_activity(task_id, request_id, expected_revision=expected_revision,
            node_id=node_id, command_id=command_id, wire_intent=wire_intent)

    def start_inventory_integrity(
        self, task_id: str, request_id: str, *, expected_revision: int,
        mode: str, accept_current_evidence: bool, command_id: str, wire_intent: tuple[object, ...],
        scope: str = "selected",
    ) -> TaskStartView:
        if mode not in {"baseline", "verify", "rebaseline"}:
            raise ValueError("ordinary integrity mode is invalid")
        if scope not in {"selected", "copied"} or (scope == "copied" and mode != "verify"):
            raise ValueError("ordinary integrity scope is invalid")
        if type(accept_current_evidence) is not bool or (mode == "rebaseline" and not accept_current_evidence):
            raise ValueError("rebaseline requires explicit acceptance of current evidence")
        return self._start_inventory_activity(task_id, request_id, expected_revision=expected_revision,
            node_id=None, command_id=command_id, wire_intent=wire_intent,
            mode=mode, accept_current_evidence=accept_current_evidence, scope=scope)

    def _start_inventory_activity(
        self, task_id: str, request_id: str, *, expected_revision: int,
        node_id: str | None, command_id: str, wire_intent: tuple[object, ...],
        mode: str | None = None, accept_current_evidence: bool = False, scope: str = "selected",
    ) -> TaskStartView:
        task = view = membership = copied_scope = None
        selected_paths: tuple[str, ...] = ()
        subtree_roots: tuple[str, ...] = ()
        prior_request = prior_start = prior_integrity = None

        def reserve(open_response) -> None:
            # Runs under the registry lock, atomically with replay.
            nonlocal task, view, membership, copied_scope, selected_paths, subtree_roots
            nonlocal prior_request, prior_start, prior_integrity
            task = self._tasks.get(task_id)
            view = self._inventory_views.get(task_id)
            if task is None or view is None:
                raise TaskUnavailableError("inventory view is unavailable")
            with task.condition:
                self._require_inventory_task_locked(task)
                if (request_id != task.request_id
                        or expected_revision != view.view_revision or not task.session_released
                        or task.terminal_record is None or task.inventory_view_loading
                        or task.transition or (mode is not None and (
                            task.inventory_view_dirty or view.request_id != request_id))):
                    raise TaskUnavailableError("inventory activity requires the current released view")
                node = view.projection.nodes[0] if node_id is None else view.projection.node_for_id(node_id)
                if node.warning is not None:
                    raise ValueError("inventory warnings cannot refresh")
                selected_paths = () if node.is_container else (node.rel_path,)
                subtree_roots = (node.rel_path,) if node.is_container and node.position != 0 else ()
                if mode is not None:
                    if scope == "copied":
                        if task.task_kind != "sync-plan" or task.execution_terminal_record is None:
                            raise TaskUnavailableError("copied-file scope requires a released execution")
                        selected_paths = self._lifecycle.read_task_copied_paths(task_id)
                        membership = {}
                        copied_scope = CopiedSubjectScope(selected_paths)
                    else:
                        membership = {row_id: view.projection.row_for_id(row_id).rel_path
                                      for row_id in sorted(view.selected_row_ids)}
                        selected_paths = tuple(membership.values())
                    if not selected_paths:
                        raise ValueError("ordinary integrity requires selected files")
                # Reserve retained original-result capacity before lifecycle claim or effect.
                open_response(task, inventory=True)
                prior_request, prior_start = task.request_id, task.start_command_id
                prior_integrity = task.ordinary_integrity
                task.transition = True
                task.condition.notify_all()

        def attach(delivered_task_id: str, _open_response):
            if delivered_task_id != task_id:
                raise ObservationConflictError("inventory lifecycle changed its task")
            with task.condition:
                if self._closing or task.retiring or not task.transition:
                    raise TaskUnavailableError("inventory task is unavailable")
                task.prior_session_id = task.session_id
                task.prior_delivery = self._capture_delivery(
                    task,
                    execution_operation_results=dict(task.execution_operation_results),
                    execution_integrity_results=dict(task.execution_integrity_results),
                )
                task.generation += 1
                task.session_id = None
                task.terminal_record = None
                task.terminal_event = None
                task.session_released = task.closing = False
                task.presentation_state = None
                task.observer_failed = False
                task.session_kind = "inventory" if mode is None else mode
                if mode is not None:
                    task.ordinary_integrity = _InventoryIntegrityState(mode, view.projection.location_id,
                        frozenset(membership), copied_scope=copied_scope,
                        # A Baseline leaves out what has one.
                        asked=copied_scope.path_keys if copied_scope is not None else frozenset(
                            row.rel_path_key for row in map(view.projection.row_for_id, membership)
                            if mode != "baseline" or row.attestation is None),
                        ledger_instance=view.ledger_instance,
                        row_paths={} if copied_scope is not None else {
                            row_id: view.projection.row_for_id(row_id).rel_path_key for row_id in membership})
                return task.sink(task.generation)

        def invoke(delivery_factory):
            start = (self._lifecycle.start_task_inventory_refresh if mode is None
                     else self._lifecycle.start_task_inventory_integrity)
            options = ({"subtree_roots": subtree_roots} if mode is None
                       else {"mode": mode, "accept_current_evidence": accept_current_evidence})
            return start(task_id, request_id, location_id=view.projection.location_id,
                ledger_instance=view.ledger_instance, selected_paths=selected_paths, command_id=command_id, signature=wire_intent,
                delivery_factory=delivery_factory, **options)

        def publish(candidate: object) -> TaskStartView:
            if type(candidate) is not TaskStartView or candidate.task_id != task_id:
                raise RuntimeError("inventory lifecycle returned invalid start data")
            candidate.__post_init__()
            with task.condition:
                task._presentation(candidate.session_id)
                task.session_id, task.request_id = candidate.session_id, candidate.request_id
                task.session_kind = "inventory" if mode is None else mode
                if mode is not None:
                    task.ordinary_integrity.request_id = candidate.request_id
                    task.ordinary_integrity.session_id = candidate.session_id
                task.start_command_id = command_id
                task.prior_session_id = task.prior_delivery = None
                task.transition = False
                task.condition.notify_all()
            return candidate

        def rollback(_opened: bool) -> None:
            self._restore_plan_delivery(task)
            with task.condition:
                task.request_id, task.start_command_id = prior_request, prior_start
                task.ordinary_integrity = prior_integrity
                task.transition = False
                task.condition.notify_all()
            return None

        return self._start(command_id, wire_intent, _StartFlavour(
            reserve, invoke, attach, publish, rollback, eager=True,
        ))

    def change_inventory_visibility(
        self, task_id: str, request_id: str, *, action: str, expected_revision: int,
        node_id: str | None, command_id: str, wire_intent: tuple[object, ...],
    ) -> dict[str, object]:
        task = view = response = None
        row_ids: tuple[str, ...] = ()

        def reserve(open_response) -> None:
            # Runs under the registry lock, atomically with replay.
            nonlocal task, view, response, row_ids
            task = self._tasks.get(task_id)
            view = self._inventory_views.get(task_id)
            if task is None or view is None:
                raise TaskUnavailableError("inventory view is unavailable")
            with task.condition:
                self._require_inventory_task_locked(task)
                if (task.transition or request_id != task.request_id or view.request_id != request_id
                        or expected_revision != view.view_revision or not task.session_released
                        or task.terminal_record is None or task.inventory_view_loading
                        or task.inventory_view_dirty):
                    raise TaskUnavailableError("inventory visibility requires the current released publication")
                node = view.projection.nodes[0] if node_id is None else view.projection.node_for_id(node_id)
                if node.warning is not None:
                    raise ValueError("inventory warnings cannot change visibility")
                row_ids = tuple(row_id for row_id in view.projection.domain_row_ids(node.node_id)
                    if view.projection.node_for_id(view.projection.node_id_by_row_id[row_id]).row.presence.value == "missing")
                response = open_response(task, inventory=True)
                task.transition = task.inventory_visibility_pending = True

        def publish(result: object) -> dict[str, object]:
            with self._condition:
                # Retain the original outcome before any rebuild or delivery can fail.
                response.result = dict(result)
            with task.condition:
                task.inventory_view_dirty = True
            clear_transition()
            try:
                self.open_inventory_view(task_id)
            except BaseException as error:
                # A failed complete replacement preserves the prior readable publication.
                _retire_exception_graph(error)
            with self._condition:
                response.result["check_unanswered"] = bool(task.unanswered)
            return response.result

        def clear_transition() -> None:
            with task.condition:
                task.transition = task.inventory_visibility_pending = False
                task.condition.notify_all()

        def rollback(_opened: bool) -> None:
            clear_transition()
            return None

        result = self._start(command_id, wire_intent, _StartFlavour(
            reserve,
            lambda _factory: self._lifecycle.change_task_inventory_visibility(
                task_id, request_id, action=action, location_id=view.projection.location_id,
                ledger_instance=view.ledger_instance, row_ids=row_ids, expected_revision=expected_revision, command_id=command_id,
                signature=wire_intent,
            ),
            None,
            publish,
            rollback,
            eager=True,
        ))
        if type(result) is not dict:
            raise RuntimeError("inventory visibility returned an invalid result")
        return dict(result)

    def get_inventory_window(self, task_id: str, *, expected_revision: int, offset: int, limit: int,
                             anchor_node_id: str | None = None) -> dict[str, object]:
        task, view = self._require_inventory_view(task_id)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if self._inventory_views.get(task_id) is not view:
                raise TaskUnavailableError("inventory view is unavailable")
            result = view.window(expected_revision=expected_revision, offset=offset, limit=limit,
                                 anchor_node_id=anchor_node_id)
            if task.ordinary_integrity is None:
                return result
            subjects = {
                row["row_id"]: view.projection.row_for_id(row["row_id"]).rel_path_key
                for row in result["rows"] if row["row_id"] is not None
            }
            result["integrity"] = task.ordinary_integrity.wire(subjects.items())
            if task.session_kind == "inventory" or task.session_released or not subjects:
                return result
            identity = task.session_id, task.generation, view.view_revision
        try:
            checksums = self._lifecycle.read_inventory_checksums(
                view.projection.location_id, tuple(subjects), ledger_instance=view.ledger_instance,
            )
        except RememberedLocationReplaced:
            checksums = None
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if (self._inventory_views.get(task_id) is not view
                    or identity != (task.session_id, task.generation, view.view_revision)):
                return view.window(expected_revision=-1, offset=offset, limit=limit, anchor_node_id=anchor_node_id)
            if checksums is not None:
                latest = {}
                for row_id, path in subjects.items():
                    content = checksums.get((row_id, path))
                    latest[row_id] = None if content is None else (content.digest.hex(), content.provenance.value)
                view.last_checksums = latest
            for row in result["rows"]:
                if row["row_id"] in view.last_checksums:
                    stored = view.last_checksums[row["row_id"]]
                    row["has_baseline"] = stored is not None
                    row["recorded_checksum"], row["checksum_provenance"] = stored or (None, None)
            return result

    def get_inventory_detail(self, task_id: str, *, expected_revision: int, node_id: str) -> dict[str, object]:
        task, view = self._require_inventory_view(task_id)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if self._inventory_views.get(task_id) is not view:
                raise TaskUnavailableError("inventory view is unavailable")
            if expected_revision != view.view_revision:
                return {"disposition": "conflict", "view_revision": view.view_revision, "node_id": node_id, "snapshot": None, "detail": None}
            node = view.projection.node_for_id(node_id)
            if node.position == 0:
                raise ValueError("synthetic inventory root has no public detail")
            snapshot = {"path": node.warning.rel_path if node.warning is not None else node.rel_path,
                        "warning": None if node.warning is None else {
                            "code": node.warning.code.value, "detail": node.warning.detail}}
            if node.warning is not None or node.row is None:
                return {"disposition": "current", "view_revision": view.view_revision,
                        "node_id": node_id, "snapshot": snapshot, "detail": None}
            identity = (task.session_id, task.request_id, task.generation, view.view_revision)
            location_id, row_id, path_key = view.projection.location_id, node.row.row_id, node.row.rel_path_key
        detail = self._lifecycle.read_inventory_detail(
            location_id, row_id, ledger_instance=view.ledger_instance)
        with task.condition:
            self._require_inventory_read_task_locked(task)
            if (self._inventory_views.get(task_id) is not view
                    or identity != (task.session_id, task.request_id, task.generation, view.view_revision)):
                return {"disposition": "conflict", "view_revision": view.view_revision, "node_id": node_id, "snapshot": None, "detail": None}
            # A renamed/replaced row cannot attest the path in the earlier view.
            if detail is None or detail["row"]["path_key"] != path_key:
                return {"disposition": "unavailable", "view_revision": view.view_revision, "node_id": node_id, "snapshot": None, "detail": None}
            result = {"disposition": "current", "view_revision": view.view_revision, "node_id": node_id, "snapshot": snapshot, "detail": detail}
            if task.ordinary_integrity is not None:
                result["integrity"] = task.ordinary_integrity.wire(((row_id, path_key),))
            return result

    def open_plan_view(self, task_id: str) -> dict[str, object]:
        with self._condition:
            existing = self._plan_views.get(task_id)
            retained_task = self._tasks.get(task_id)
            if existing is not None and retained_task is not None:
                with retained_task.condition:
                    if (
                        retained_task.plan_request_id == existing.request_id
                        and retained_task.session_id is not None
                        and not retained_task.transition
                        and not retained_task.retiring
                        and self._plan_review_ready(retained_task)
                    ):
                        return self._decorate_plan_summary_locked(
                            retained_task,
                            existing.summary(),
                        )
        task, request_id = self._require_plan_review_task(task_id)
        self._open_input(task)
        with task.condition:
            if task_id in self._plan_views:
                return self._decorate_plan_summary_locked(task, self._plan_views[task_id].summary())
            generation = task.generation
            session_id = task.session_id
        view = self._new_plan_view(task_id, request_id)
        with self._condition:
            if self._closing or self._tasks.get(task_id) is not task:
                raise TaskUnavailableError("task is unavailable")
            with task.condition:
                if (
                    task.generation != generation
                    or task.session_id != session_id
                    or task.plan_request_id != request_id
                    or task.transition
                    or task.retiring
                    or not self._plan_review_ready(task)
                ):
                    raise TaskUnavailableError("task is unavailable")
                existing = self._plan_views.get(task_id)
                if existing is not None:
                    return self._decorate_plan_summary_locked(
                        task,
                        existing.summary(),
                    )
                self._plan_views[task_id] = view
                return self._decorate_plan_summary_locked(
                    task,
                    view.summary(disposition="opened"),
                )

    def _new_plan_view(self, task_id: str, request_id: str) -> PlanReviewState:
        return self._plan_view(task_id, request_id, self._lifecycle.get_plan_projection(request_id))

    @staticmethod
    def _plan_view(task_id, request_id, data):
        projection, selection, source_path, target_path = data
        return PlanReviewState(
            task_id=task_id,
            request_id=request_id,
            projection=projection,
            selection_revision=selection.revision,
            source_path=source_path,
            target_path=target_path,
            requires_destructive_confirmation=(
                selection.requires_destructive_confirmation
            ),
            irreversible_update_count=selection.irreversible_update_count,
            destructive_operation_count=selection.destructive_operation_count,
            irreversible_operation_count=selection.irreversible_operation_count,
            destructive_operation_counts=selection.destructive_operation_counts,
            required_bytes=selection.required_bytes,
            collapsed_node_ids=frozenset(
                node.node_id for node in projection.nodes
                if node.row_kind == "prior-group"
            ),
        )

    def update_plan_view(
        self,
        task_id: str,
        *,
        expected_revision: int,
        search_query: str,
        filters: frozenset[str],
        sort_column: PlanSortColumn,
        sort_direction: SortDirection,
        collapse_node_id: str | None,
        collapsed: bool | None,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            return self._decorate_plan_summary_locked(
                task,
                view.update(
                    expected_revision=expected_revision,
                    search_query=search_query,
                    filters=filters,
                    sort_column=sort_column,
                    sort_direction=sort_direction,
                    collapse_node_id=collapse_node_id,
                    collapsed=collapsed,
                ),
            )

    def get_plan_window(
        self,
        task_id: str,
        *,
        expected_revision: int,
        offset: int,
        limit: int,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            window = view.window(
                expected_revision=expected_revision,
                offset=offset,
                limit=limit,
            )
            execution_revision = task.execution_revision
            if window["disposition"] == "conflict":
                return {
                    **window,
                    "execution": self._execution_summary_locked(task),
                }
            operation_ids = tuple(
                dict.fromkeys(
                    row["operation_id"]
                    for row in window["rows"]
                    if row["operation_id"] is not None
                )
            )
            live = task.execution_summary is None and task.execution_session_id is not None
            if task.execution_summary is None and not live:
                return _decorate_execution_window(
                    window,
                    self._execution_summary_locked(task),
                    task.execution_operation_results,
                    task.execution_integrity_results,
                    {},
                )
            session_id = task.execution_session_id
            expected_run_id = None if live else task.execution_summary.run_id
            snapshot = (
                task.session_id,
                task.generation,
                task.request_id,
                view.view_revision,
                execution_revision,
            )

        if live:
            evidence_window = self._lifecycle.read_live_execution_evidence(
                view.request_id, session_id, operation_ids,
            )
            evidence = _execution_evidence_map(evidence_window, set(operation_ids))
            with task.condition:
                self._require_plan_view_locked(task, view)
                # Item events can advance the overlay during the read. A new
                # session, changed view or terminal publication invalidates it.
                if (snapshot[:4] != (task.session_id, task.generation, task.request_id, view.view_revision)
                        or task.execution_session_id != session_id or task.execution_summary is not None):
                    return {
                        **view.window(expected_revision=-1, offset=offset, limit=limit),
                        "execution": self._execution_summary_locked(task),
                    }
                return _decorate_execution_window(
                    window, self._execution_summary_locked(task), task.execution_operation_results,
                    task.execution_integrity_results, evidence,
                )

        operation_window = self._lifecycle.read_task_execution_items(
            task_id,
            operation_ids,
        )
        integrity_window = self._lifecycle.read_task_integrity_items(
            task_id,
            operation_ids,
        )
        evidence_window = self._lifecycle.read_task_execution_evidence(
            task_id,
            operation_ids,
        )
        operations, integrity, evidence = _retained_execution_maps(
            task_id,
            expected_run_id,
            operation_ids,
            operation_window,
            integrity_window,
            evidence_window,
        )
        with task.condition:
            self._require_plan_view_locked(task, view)
            if (
                snapshot
                != (
                    task.session_id,
                    task.generation,
                    task.request_id,
                    view.view_revision,
                    task.execution_revision,
                )
                or task.execution_summary is None
            ):
                conflict = view.window(
                    expected_revision=-1,
                    offset=offset,
                    limit=limit,
                )
                return {
                    **conflict,
                    "execution": self._execution_summary_locked(task),
                }
            return _decorate_execution_window(
                window,
                self._execution_summary_locked(task),
                operations,
                integrity,
                evidence,
            )

    def get_plan_detail(
        self, task_id: str, *, expected_revision: int, node_id: str,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            return view.detail(expected_revision=expected_revision, node_id=node_id)

    def get_execution_detail(
        self,
        task_id: str,
        operation_id: str,
        *,
        expected_execution_revision: int,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            if operation_id not in view.projection.operation_node_id_by_id:
                raise ValueError("execution detail operation is outside the Plan")
            if expected_execution_revision != task.execution_revision:
                return _execution_detail_empty(
                    "conflict",
                    task.execution_revision,
                    operation_id,
                )
            if task.execution_summary is None:
                return _execution_detail_empty(
                    "not-retained",
                    task.execution_revision,
                    operation_id,
                )
            expected_run_id = task.execution_summary.run_id
            snapshot = (
                task.session_id,
                task.generation,
                task.request_id,
                view.view_revision,
                task.execution_revision,
            )

        operation_window = self._lifecycle.read_task_execution_items(
            task_id,
            (operation_id,),
        )
        integrity_window = self._lifecycle.read_task_integrity_items(
            task_id,
            (operation_id,),
        )
        evidence_window = self._lifecycle.read_task_execution_evidence(
            task_id,
            (operation_id,),
        )
        operations, integrity, evidence = _retained_execution_maps(
            task_id,
            expected_run_id,
            (operation_id,),
            operation_window,
            integrity_window,
            evidence_window,
            compact=False,
        )
        with task.condition:
            self._require_plan_view_locked(task, view)
            if (
                snapshot
                != (
                    task.session_id,
                    task.generation,
                    task.request_id,
                    view.view_revision,
                    task.execution_revision,
                )
                or task.execution_summary is None
            ):
                return _execution_detail_empty(
                    "conflict",
                    task.execution_revision,
                    operation_id,
                )
            return {
                "disposition": "current",
                "execution_revision": task.execution_revision,
                "operation_id": operation_id,
                "operation": operations.get(operation_id),
                "automatic_verification": integrity.get(operation_id),
                "evidence": evidence.get(operation_id),
            }

    def reveal_plan_move(
        self, task_id: str, *, expected_revision: int, node_id: str,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            result = view.reveal_move(expected_revision=expected_revision, node_id=node_id)
            result["summary"] = self._decorate_plan_summary_locked(task, result["summary"])
            return result

    def get_plan_anchor(
        self,
        task_id: str,
        *,
        expected_revision: int,
        node_id: str,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            return view.anchor(
                expected_revision=expected_revision,
                node_id=node_id,
            )

    def get_plan_operation_anchor(
        self,
        task_id: str,
        *,
        session_id: str,
        expected_revision: int,
        operation_id: str,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            if task.execution_session_id != session_id:
                return {
                    "disposition": "conflict", "view_revision": view.view_revision,
                    "node_id": None, "index": None,
                }
            return view.operation_anchor(
                expected_revision=expected_revision, operation_id=operation_id,
            )

    def mutate_plan_selection(
        self,
        task_id: str,
        *,
        expected_revision: int,
        expected_view_revision: int,
        node_id: str,
        selected: bool,
        command_id: str,
    ) -> dict[str, object]:
        return self._mutate_plan_scope(
            task_id,
            expected_revision=expected_revision,
            expected_view_revision=expected_view_revision,
            node_id=node_id,
            selected=selected,
            command_id=command_id,
        )

    def mutate_plan_highlight(
        self,
        task_id: str,
        *,
        expected_view_revision: int,
        expected_highlight_revision: int,
        gesture: str,
        node_id: str | None,
    ) -> dict[str, object]:
        task, view = self._require_plan_view(task_id)
        with task.condition:
            self._require_plan_view_locked(task, view)
            return self._decorate_plan_summary_locked(
                task,
                view.mutate_highlight(
                    expected_view_revision=expected_view_revision,
                    expected_highlight_revision=expected_highlight_revision,
                    gesture=gesture,
                    node_id=node_id,
                ),
            )

    def mutate_plan_highlighted_selection(
        self,
        task_id: str,
        *,
        expected_view_revision: int,
        expected_highlight_revision: int,
        expected_selection_revision: int,
        selected: bool,
        command_id: str,
    ) -> dict[str, object]:
        task, request_id = self._require_released_plan_task(task_id)
        view_task, view = self._require_plan_view(task_id)
        if view_task is not task:
            raise TaskUnavailableError("task is unavailable")
        with task.condition:
            if (
                task.plan_request_id != request_id
                or task.session_id is None
                or not task.session_released
                or task.transition
                or task.retiring
            ):
                raise TaskUnavailableError("task is unavailable")
            selection_ids = view.highlighted_selection_scope(
                expected_view_revision=expected_view_revision,
                expected_highlight_revision=expected_highlight_revision,
                expected_selection_revision=expected_selection_revision,
            )
            if selection_ids is None:
                return self._decorate_plan_summary_locked(
                    task,
                    view.summary(disposition="conflict"),
                )
            if not selection_ids:
                return self._decorate_plan_summary_locked(
                    task,
                    view.summary(disposition="noop"),
                )
            mutation = self._lifecycle.mutate_selection(
                request_id,
                expected_selection_revision,
                deselect=() if selected else selection_ids,
                reselect=selection_ids if selected else (),
                command_id=command_id,
                intent_scope_revision=expected_view_revision,
                intent_highlight_revision=expected_highlight_revision,
            )
            preview = mutation.preview
            selected_operation_ids = self._lifecycle.get_plan_selection_membership(
                request_id, preview.revision
            )
            view.replace_selection(
                selected_operation_ids=selected_operation_ids,
                exclusion_reasons={
                    operation.operation_id: operation.reason
                    for operation in preview.operations
                },
                selection_revision=preview.revision,
                requires_destructive_confirmation=(
                    preview.requires_destructive_confirmation
                ),
                irreversible_update_count=preview.irreversible_update_count,
                destructive_operation_count=preview.destructive_operation_count,
                irreversible_operation_count=preview.irreversible_operation_count,
                destructive_operation_counts=preview.destructive_operation_counts,
                required_bytes=preview.required_bytes,
            )
            return self._decorate_plan_summary_locked(
                task,
                view.summary(disposition=mutation.disposition),
            )

    def mutate_plan_scope(
        self,
        task_id: str,
        *,
        expected_selection_revision: int,
        expected_view_revision: int,
        selected: bool,
        command_id: str,
    ) -> dict[str, object]:
        return self._mutate_plan_scope(
            task_id,
            expected_revision=expected_selection_revision,
            expected_view_revision=expected_view_revision,
            node_id=None,
            selected=selected,
            command_id=command_id,
        )

    def _mutate_plan_scope(
        self,
        task_id: str,
        *,
        expected_revision: int,
        expected_view_revision: int,
        node_id: str | None,
        selected: bool,
        command_id: str,
    ) -> dict[str, object]:
        task, request_id = self._require_released_plan_task(task_id)
        view_task, view = self._require_plan_view(task_id)
        if view_task is not task:
            raise TaskUnavailableError("task is unavailable")
        with task.condition:
            if (
                task.plan_request_id != request_id
                or task.session_id is None
                or not task.session_released
                or task.transition
                or task.retiring
            ):
                raise TaskUnavailableError("task is unavailable")
            selection_ids = view.selection_scope(
                expected_view_revision=expected_view_revision,
                expected_selection_revision=expected_revision,
                node_id=node_id,
            )
            if selection_ids is None:
                return self._decorate_plan_summary_locked(
                    task,
                    view.summary(disposition="conflict"),
                )
            if not selection_ids:
                return self._decorate_plan_summary_locked(
                    task,
                    view.summary(disposition="noop"),
                )
            mutation = self._lifecycle.mutate_selection(
                request_id,
                expected_revision,
                deselect=() if selected else selection_ids,
                reselect=selection_ids if selected else (),
                command_id=command_id,
                intent_scope_revision=expected_view_revision,
            )
            preview = mutation.preview
            selected_operation_ids = (
                self._lifecycle.get_plan_selection_membership(
                    request_id,
                    preview.revision,
                )
            )
            view.replace_selection(
                selected_operation_ids=selected_operation_ids,
                exclusion_reasons={
                    operation.operation_id: operation.reason
                    for operation in preview.operations
                },
                selection_revision=preview.revision,
                requires_destructive_confirmation=(
                    preview.requires_destructive_confirmation
                ),
                irreversible_update_count=preview.irreversible_update_count,
                destructive_operation_count=preview.destructive_operation_count,
                irreversible_operation_count=preview.irreversible_operation_count,
                destructive_operation_counts=preview.destructive_operation_counts,
                required_bytes=preview.required_bytes,
            )
            return self._decorate_plan_summary_locked(
                task,
                view.summary(disposition=mutation.disposition),
            )

    def _require_released_plan_task(
        self,
        task_id: str,
    ) -> tuple[_TaskState, str]:
        if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
            raise TaskUnavailableError("task is unavailable")
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            task = self._tasks.get(task_id)
        if task is None:
            raise TaskUnavailableError("task is unavailable")
        with task.condition:
            if (
                task.task_kind != "sync-plan"
                or task.plan_request_id is None
                or task.session_id is None
                or task.terminal_record is None
                or not task.session_released
                or task.transition
            ):
                raise TaskUnavailableError("task is unavailable")
            return task, task.plan_request_id

    def _require_plan_review_task(
        self,
        task_id: str,
    ) -> tuple[_TaskState, str]:
        if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
            raise TaskUnavailableError("task is unavailable")
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            task = self._tasks.get(task_id)
        if task is None:
            raise TaskUnavailableError("task is unavailable")
        with task.condition:
            if (
                task.task_kind != "sync-plan"
                or task.plan_request_id is None
                or task.session_id is None
                or task.transition
                or task.retiring
                or not self._plan_review_ready(task)
            ):
                raise TaskUnavailableError("task is unavailable")
            return task, task.plan_request_id

    @staticmethod
    def _plan_review_ready(task: _TaskState) -> bool:
        return (
            (task.session_kind == "sync-plan" and task.terminal_record is not None
             and task.terminal_record.state == "completed" and task.session_released)
            or task.execution_session_id is not None
        )

    def _require_plan_view(
        self,
        task_id: str,
    ) -> tuple[_TaskState, PlanReviewState]:
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
            view = self._plan_views.get(task_id)
            task = self._tasks.get(task_id)
        if view is None or task is None or task.plan_request_id != view.request_id:
            raise TaskUnavailableError("plan view is unavailable")
        with task.condition:
            self._require_plan_view_locked(task, view)
        return task, view

    @staticmethod
    def _require_plan_view_locked(
        task: _TaskState,
        view: PlanReviewState,
    ) -> None:
        if (
            task.retiring
            or task.transition
            or task.plan_request_id != view.request_id
        ):
            raise TaskUnavailableError("plan view is unavailable")

    def start_execution(
        self,
        task_id: str,
        *,
        request_id: str,
        expected_revision: int,
        destructive_acknowledged: bool,
        command_id: str,
        wire_intent: tuple[object, ...],
    ) -> object:
        """Attach the one M1 execution follow-up to its reviewed plan task."""

        _require_opaque_id(request_id, "plan request id")
        _require_opaque_id(command_id, "task command id")
        task: _TaskState | None = None
        execution_membership = None
        response = None

        def reserve(_open_response) -> None:
            nonlocal task, execution_membership
            with self._condition:
                task = self._tasks.get(task_id)
            if task is None:
                raise TaskUnavailableError("task is unavailable")
            with task.condition:
                plan_view_missing = self._plan_views.get(task_id) is None
            if plan_view_missing:
                self.open_plan_view(task_id)
            with task.condition:
                plan_view = self._plan_views.get(task_id)
                if (
                    task.task_kind != "sync-plan"
                    or task.plan_request_id != request_id
                    or task.session_kind != "sync-plan"
                    or task.execution_session_id is not None
                    or task.session_id is None
                    or task.terminal_record is None
                    or not task.session_released
                    or task.transition
                    or task.retiring
                    or plan_view is None
                    or plan_view.request_id != request_id
                ):
                    raise TaskUnavailableError("task is unavailable")
                execution_membership = plan_view.projection.operation_node_id_by_id
                task.transition = True
                task.condition.notify_all()

        def attach(delivered_task_id: str, open_response):
            nonlocal response
            if delivered_task_id != task_id:
                raise ObservationConflictError("task lifecycle changed its task")
            with self._condition:
                if self._closing or self._tasks.get(task_id) is not task:
                    raise TaskUnavailableError("task is unavailable")
                response = open_response()
            with task.condition:
                if (
                    task.task_kind != "sync-plan"
                    or task.plan_request_id != request_id
                    or task.session_kind != "sync-plan"
                    or task.execution_session_id is not None
                    or task.session_id is None
                    or task.terminal_record is None
                    or not task.session_released
                    or not task.transition
                    or task.retiring
                ):
                    raise TaskUnavailableError("task is unavailable")
                next_execution_revision = _next_execution_revision(
                    task.execution_revision
                )
                # The reservation excludes view changes through publication.
                next_revision(self._plan_views[task_id].view_revision)
                task.prior_delivery = self._capture_delivery(
                    task,
                    execution_operation_results={
                        key: dict(value)
                        for key, value in task.execution_operation_results.items()
                    },
                    execution_integrity_results={
                        key: dict(value)
                        for key, value in task.execution_integrity_results.items()
                    },
                )
                task.prior_session_id = task.session_id
                task.generation += 1
                task.session_id = None
                task.terminal_record = None
                task.terminal_event = None
                task.session_released = False
                task.closing = False
                task.execution_revision = next_execution_revision
                task.execution_session_id = None
                task.execution_summary = None
                task.execution_operation_results.clear()
                task.execution_integrity_results.clear()
                task.execution_gap_minimum = None
                task.execution_gap_maximum = None
                task.execution_membership = execution_membership
                task.presentation_state = None
                task.observer_failed = False
                task.session_kind = "sync-execution"
                return task.sink(task.generation)

        def publish(candidate: object) -> object:
            if type(candidate) is not TaskStartView:
                # A declined start never attached; release its reservation.
                self._abandon_execution_transition(task)
                return candidate
            with self._condition:
                self._publish_execution_start(task, task_id, command_id, candidate)
            return candidate

        def rollback(opened: bool) -> object | None:
            with task.condition:
                attached = task.prior_delivery is not None or task.start_command_id == command_id
            if not opened or not attached:
                self._abandon_execution_transition(task)
                return None
            assert response is not None
            recovery = _ExecutionRecovery(task_id, request_id, expected_revision, destructive_acknowledged)
            try:
                return self._resolve_execution(response, recovery)
            except BaseException:
                with self._condition:
                    response.execution_recovery = recovery
                    response.retain_failure = True
                with task.condition:
                    task.condition.notify_all()
                raise

        return self._start(command_id, wire_intent, _StartFlavour(
            reserve,
            lambda factory: self._lifecycle.start_task_execution(
                task_id,
                request_id,
                expected_revision=expected_revision,
                destructive_acknowledged=destructive_acknowledged,
                command_id=command_id,
                delivery_factory=factory,
            ),
            attach,
            publish,
            rollback,
        ))

    def _resolve_execution(self, entry: _StartResponse, recovery: _ExecutionRecovery) -> TaskStartView | None:
        # Read only the original receipt outside the registry and delivery locks.
        recovered = self._lifecycle.recover_task_execution(
            recovery.task_id, recovery.request_id, expected_revision=recovery.revision,
            destructive_acknowledged=recovery.acknowledged, command_id=entry.command_id,
        )
        with self._condition:
            if self._start_responses.get(entry.command_id) is not entry:
                return None
            task = self._tasks[recovery.task_id]
            if recovered is None:
                self._restore_plan_delivery(task)
            else:
                self._publish_execution_start(task, recovery.task_id, entry.command_id, recovered)
            if entry.complete:
                # Original participants keep their completed failure. Later
                # replays and Close need the reconciled delivery identity.
                if recovered is None:
                    del self._start_responses[entry.command_id]
                else:
                    self._start_responses[entry.command_id] = _StartResponse(
                        entry.command_id, entry.wire_intent, complete=True, result=recovered,
                    )
            return recovered

    def control_integrity(self, task_id: str, session_id: str, action: str) -> object | None:
        """None means the task is closed, as a late control finds it."""

        if action == "resume":
            generation = self._lifecycle.resume_generation()
        task = self._controlled_task(task_id, session_id)
        if task is None:
            return None
        with task.condition:
            if (task.task_kind not in {"inventory", "sync-plan"} or task.ordinary_integrity is None
                    or task.ordinary_integrity.session_id != session_id):
                raise TaskUnavailableError("ordinary integrity session is unavailable")
        if action not in {"pause", "resume", "cancel"}:
            raise ValueError("integrity control action is invalid")
        if action == "resume":
            self._open_input(task, release=True)
            return self._lifecycle.resume_task_session(task_id, session_id, generation=generation)
        if action == "cancel" and task.unopened and task.presentation_state.started:
            self._open_input(task, release=True)
        return {"pause": self._lifecycle.pause_task_session,
                "cancel": self._lifecycle.cancel_task_session}[action](task_id, session_id)

    def control_execution(
        self,
        task_id: str,
        session_id: str,
        action: str,
    ) -> object | None:
        """None means the task is closed, as a late control finds it."""

        if action == "resume":
            generation = self._lifecycle.resume_generation()
        task = self._controlled_task(task_id, session_id)
        if task is None:
            return None
        with task.condition:
            if (task.task_kind != "sync-plan" or task.session_kind != "sync-execution"
                    or task.execution_session_id != session_id):
                raise TaskUnavailableError("task is unavailable")
        if action == "pause":
            result = self._lifecycle.pause_task_session(task_id, session_id)
        elif action == "resume":
            self._open_input(task, release=True)
            result = self._lifecycle.resume_task_session(task_id, session_id, generation=generation)
        elif action == "cancel":
            if task.unopened and task.presentation_state.started:
                self._open_input(task, release=True)
            result = self._lifecycle.cancel_task_session(task_id, session_id)
        else:
            raise ValueError("execution control action is invalid")
        return result

    def cancel_task_session(self, task_id: str, session_id: str) -> object | None:
        """Stop a scan or planning session; its task and Setup stay.

        None means the session is gone, released or left with its task: a stop
        that late finds the work finished and changes nothing.
        """

        self._require_task_identity(task_id, session_id)
        with self._condition:
            task = self._tasks.get(task_id)
        if task is None:
            return None
        with task.condition:
            if task.session_id != session_id or task.session_released:
                return None
            if task.session_kind not in {"sync-plan", "inventory", *BROWSE_KINDS}:
                raise TaskUnavailableError("task is unavailable")
        try:
            return self._lifecycle.cancel_task_session(task_id, session_id)
        except TaskUnavailableError:
            # Only a finished session is released or closed under this call.
            with task.condition:
                if task.session_id == session_id and task.terminal_record is None:
                    raise
            return None

    def control_all_tasks(self, action: str) -> object:
        """Pause all, Resume all or Cancel all; blocking, so only a command worker calls it."""

        if action == "resume":
            generation = self._lifecycle.resume_generation()
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry is closing")
        if action == "pause":
            return self._lifecycle.pause_all_task_sessions()
        if action == "resume":
            with self._condition:
                tasks = tuple(self._tasks.values())
            for task in tasks:
                if task.unopened and not task.opening_failed:
                    try:
                        self._open_input(task, release=True, skip_busy=True)
                    except RecoveryRefused:
                        # A still-unopened task cannot be released by the dispatcher.
                        continue
            result = self._lifecycle.resume_all_task_sessions(generation=generation)
            opening = 0
            for task in tasks:
                with task.condition:
                    # A loaded input clears unopened before its loader clears opening.
                    opening += task.opening and task.unopened
            return replace(result, opening=opening)
        if action == "cancel":
            skipped = []
            result = self._lifecycle.cancel_all_task_sessions(skipped=skipped)
            if not skipped:
                return result
            with self._condition:
                saved = {task.session_id: task for task in self._tasks.values()}
            count = result.canceling
            for session_id in skipped:
                task = saved.get(session_id)
                if task is None or task.opening_failed:
                    continue
                try:
                    self._open_input(task, release=True)
                    control = self._lifecycle.cancel_task_session(task.task_id, session_id)
                except (RecoveryRefused, TaskUnavailableError):
                    continue
                if control.accepted:
                    count += 1
                    self._lifecycle.wait_task_settlement(session_id)
            return replace(result, canceling=count)
        raise ValueError("bulk control action is invalid")

    @staticmethod
    def _abandon_execution_transition(task: _TaskState) -> None:
        with task.condition:
            if task.transition and task.prior_delivery is None:
                task.transition = False
                task.condition.notify_all()

    @staticmethod
    def _capture_delivery(
        task: _TaskState, *,
        execution_operation_results: dict[str, dict[str, object]],
        execution_integrity_results: dict[str, dict[str, object]],
    ) -> _TaskDeliverySnapshot:
        return _TaskDeliverySnapshot(
            terminal_record=task.terminal_record,
            terminal_event=task.terminal_event,
            session_released=task.session_released,
            closing=task.closing,
            execution_revision=task.execution_revision,
            execution_session_id=task.execution_session_id,
            execution_summary=task.execution_summary,
            execution_operation_results=execution_operation_results,
            execution_integrity_results=execution_integrity_results,
            execution_gap_minimum=task.execution_gap_minimum,
            execution_gap_maximum=task.execution_gap_maximum,
            execution_membership=task.execution_membership,
            presentation_state=task.presentation_state,
            session_kind=task.session_kind,
        )

    @staticmethod
    def _restore_plan_delivery(task: _TaskState) -> None:
        with task.condition:
            prior = task.prior_delivery
            if not task.transition or prior is None:
                return
            task.generation += 1
            task.session_id = task.prior_session_id
            task.terminal_record = prior.terminal_record
            task.terminal_event = prior.terminal_event
            task.session_released = prior.session_released
            task.closing = prior.closing
            task.execution_revision = prior.execution_revision
            task.execution_session_id = prior.execution_session_id
            task.execution_summary = prior.execution_summary
            task.execution_operation_results = {
                key: dict(value) for key, value in prior.execution_operation_results.items()
            }
            task.execution_integrity_results = {
                key: dict(value) for key, value in prior.execution_integrity_results.items()
            }
            task.execution_gap_minimum = prior.execution_gap_minimum
            task.execution_gap_maximum = prior.execution_gap_maximum
            task.execution_membership = prior.execution_membership
            task.presentation_state = prior.presentation_state
            task.observer_failed = False
            task.session_kind = prior.session_kind
            task.prior_session_id = None
            task.prior_delivery = None
            task.transition = False
            task.condition.notify_all()

    def _publish_execution_start(
        self,
        task: _TaskState,
        task_id: str,
        command_id: str,
        candidate: TaskStartView,
    ) -> None:
        candidate.__post_init__()
        with task.condition:
            if not task.transition:
                return
            if candidate.task_id != task_id:
                raise ObservationConflictError("task lifecycle changed its task")
            task._presentation(candidate.session_id)
            view = self._plan_views.get(task_id)
            if view is not None:
                view.view_revision = next_revision(view.view_revision)
            task.session_id = candidate.session_id
            task.request_id = candidate.request_id
            task.execution_session_id = candidate.session_id
            task.session_kind = "sync-execution"
            task.start_command_id = command_id
            task.start_response_ids.add(command_id)
            task.prior_session_id = None
            task.prior_delivery = None
            task.transition = False
            task.condition.notify_all()

    def _start_existing_task(
        self,
        task_id: str,
        command_id: str,
        wire_intent: tuple[object, ...],
        starter: Callable[[TaskDeliveryFactory], object],
    ) -> TaskStartView:
        task: _TaskState | None = None

        def reserve(_open_response) -> None:
            nonlocal task
            with self._condition:
                task = self._tasks.get(task_id)
            if task is None or task.restored is not None:
                raise TaskUnavailableError("task is unavailable")

        def attach(delivered_task_id: str, open_response):
            if delivered_task_id != task_id:
                raise ObservationConflictError("task lifecycle changed its task")
            with self._condition:
                if self._closing or self._tasks.get(task_id) is not task:
                    raise TaskUnavailableError("task is unavailable")
                open_response()
            with task.condition:
                if task.session_id is not None or task.closing:
                    raise TaskUnavailableError("task is unavailable")
                task.transition = True
                task.start_command_id = command_id
                return task.sink(task.generation)

        def rollback(opened: bool) -> None:
            if not opened:
                return None
            with task.condition:
                # Its attach was refused: a later start may hold the task now.
                if task.start_command_id != command_id:
                    return None
                task.generation += 1
                task.presentation_state = None
                task.terminal_record = task.terminal_event = None
                task.observer_failed = False
                task.transition = False
                task.start_command_id = None
                task.condition.notify_all()
            return None

        return self._start(command_id, wire_intent, _StartFlavour(
            reserve,
            starter,
            attach,
            lambda candidate: self._publish_setup_start(command_id, candidate, task),
            rollback,
        ))

    def _start_new_task(
        self,
        command_id: str,
        wire_intent: tuple[object, ...],
        starter: Callable[[TaskDeliveryFactory], object],
        *,
        predecessor: _Predecessor | None = None,
        published: Callable[[_TaskState], None] | None = None,
    ) -> object:
        """Start a new task. ``published`` runs once it is listed, before its
        start is answered, and must not raise: the task is started."""

        provisional: _TaskState | None = None

        def attach(task_id: str, open_response):
            nonlocal provisional
            with self._condition:
                if self._closing:
                    raise TaskUnavailableError("task registry is closing")
                open_response()
                provisional = _TaskState(task_id, command_id, self._clock)
                provisional.start_command_id = command_id
                provisional.predecessor = predecessor
                self._reserve_locked(provisional)
                self._condition.notify_all()
                return provisional.sink(provisional.generation)

        def publish(candidate: object) -> object:
            if predecessor is not None and type(candidate) not in (TaskStartOutcome, TaskStartView):
                return candidate  # Declined before anything was claimed.
            if type(candidate) is TaskStartOutcome:
                assert provisional is not None
                provisional.setup_folders = candidate.folders
                provisional.recorded_comparison = candidate.record
                provisional.unsaved = candidate.unsaved
                provisional.task_kind = candidate.task_kind
                provisional.request_id = candidate.start.request_id
                candidate = candidate.start
            start = self._validate_and_publish_start(
                command_id,
                candidate,
                provisional,
            )
            if published is not None and provisional is not None:
                published(provisional)
            return start

        def rollback(_opened: bool) -> None:
            if provisional is not None:
                self._discard_provisional(provisional)
            return None

        return self._start(command_id, wire_intent, _StartFlavour(
            lambda _open_response: None,
            starter,
            attach,
            publish,
            rollback,
        ))

    def _publish_setup_start(
        self,
        command_id: str,
        candidate: object,
        task: _TaskState,
    ) -> TaskStartView:
        if type(candidate) is not TaskStartOutcome:
            if type(candidate) is TaskStartView:
                return self._validate_and_publish_start(command_id, candidate, None)
            raise RuntimeError("task lifecycle returned invalid Setup data")
        candidate.__post_init__()
        result = candidate.start
        if result.task_id != task.task_id:
            raise ObservationConflictError("task lifecycle changed its task")
        with task.condition:
            if task.closing:
                raise TaskUnavailableError("task is unavailable")
            task._presentation(result.session_id)
            task.session_id = result.session_id
            task.task_kind = candidate.task_kind
            task.request_id = result.request_id
            task.plan_request_id = result.request_id if task.task_kind == "sync-plan" else None
            task.session_kind = task.task_kind
            task.setup_folders = candidate.folders
            task.recorded_comparison = candidate.record
            task.unsaved = candidate.unsaved
            task.start_response_ids.add(command_id)
            task.transition = False
            task.condition.notify_all()
        return result

    def _await_start_response(self, entry: _StartResponse) -> TaskStartView | dict[str, object]:
        with self._condition:
            while not entry.complete:
                self._condition.wait()
            if entry.result is not None:
                return entry.result
            assert entry.failure_code is not None
            _raise_start_failure(entry.failure_code)

    def _inventory_command_count_locked(self) -> int:
        return sum(entry.inventory_command for entry in self._start_responses.values())

    def _leave_start_response(self, entry: _StartResponse) -> None:
        with self._condition:
            entry.participants -= 1
            if (
                entry.complete
                and entry.participants == 0
                and ((entry.result is None and not entry.retain_failure) or self._closing)
            ):
                if self._start_responses.get(entry.command_id) is entry:
                    self._start_responses.pop(entry.command_id, None)
            self._condition.notify_all()

    def _validate_and_publish_start(
        self,
        command_id: str,
        candidate: object,
        provisional: _TaskState | None,
    ) -> TaskStartView:
        if type(candidate) is not TaskStartView:
            raise RuntimeError("planning lifecycle returned invalid task data")
        candidate.__post_init__()
        if provisional is None:
            pending: _StartResponse | None = None
            with self._condition:
                task = self._tasks.get(candidate.task_id)
                if task is None:
                    pending = self._start_responses.get(command_id)
                    if pending is not None:
                        pending.participants += 1
            if pending is not None:
                try:
                    replay = self._await_start_response(pending)
                finally:
                    self._leave_start_response(pending)
                if replay != candidate:
                    raise RuntimeError("task lifecycle replay changed its result")
                with self._condition:
                    task = self._tasks.get(candidate.task_id)
            if (
                task is None
                or task.command_id != command_id
                or task.session_id != candidate.session_id
            ):
                raise RuntimeError("task lifecycle replay has no delivery state")
            return candidate

        if provisional.task_id != candidate.task_id:
            raise ObservationConflictError(
                "planning lifecycle returned a different task"
            )
        with provisional.condition:
            if provisional.closing:
                raise TaskUnavailableError("task registry closed during start")
            provisional._presentation(candidate.session_id)
            provisional.session_id = candidate.session_id
            if provisional.task_kind is None:
                provisional.task_kind = "sync-plan"
            provisional.request_id = candidate.request_id
            if provisional.task_kind == "sync-plan":
                provisional.plan_request_id = candidate.request_id
            provisional.session_kind = provisional.task_kind
            provisional.start_response_ids.add(command_id)
            provisional.condition.notify_all()
        with self._condition:
            if self._closing:
                raise TaskUnavailableError("task registry closed during start")
            if self._provisional.get(provisional.task_id) is not provisional:
                raise RuntimeError("provisional task delivery is unavailable")
            if provisional.task_id in self._tasks:
                raise RuntimeError("task delivery publication was repeated")
            self._provisional.pop(provisional.task_id, None)
            self._tasks[provisional.task_id] = provisional
            self._condition.notify_all()
        return candidate

    def _discard_provisional(self, task: _TaskState) -> None:
        with task.condition:
            task.closing = True
            task.generation += 1
            task.condition.notify_all()
        with self._condition:
            if self._provisional.get(task.task_id) is task:
                self._provisional.pop(task.task_id, None)
                self._rail.remove(task.task_id)
            self._condition.notify_all()

    def read_task_snapshot(
        self, task_id: str, session_id: str, *, after_revision: int | None,
    ) -> dict[str, object]:
        """Observe one immutable revision. No reader advances a cursor or releases a result."""

        task = self._require_task(task_id, session_id)
        with task.condition:
            self._require_live_locked(task, session_id)
            if task.transition:
                raise ObservationConflictError("task observation is changing")
            state = task._presentation(session_id)
            if after_revision is not None and (
                type(after_revision) is not int or not 0 <= after_revision <= state.revision
            ):
                raise ValueError("invalid task observation revision")
            repair = task.observer_failed
            if repair:
                task.transition = True
                task.observer_failed = False
                task.generation += 1
                generation = task.generation

        if repair:
            self._repair_observer(task, session_id, generation, state.last_reduced_sequence + 1)

        def interrupted() -> bool:
            return (task.closing or task.transition or task.session_id != session_id
                    or task.observer_failed or task.terminal_record is not None)

        with task.condition:
            changed = task.condition.wait_for(
                lambda: interrupted() or task._presentation(session_id).revision != after_revision,
                self._snapshot_wait,
            )
            if changed and after_revision is not None:
                task.condition.wait_for(
                    lambda: interrupted() or task._presentation(session_id).urgent_revision > after_revision,
                    _UPDATE_BATCH_SECONDS,
                )
            self._require_live_locked(task, session_id)
            if task.transition or task.observer_failed:
                raise ObservationConflictError("task observation interrupted")
            state = task._presentation(session_id)
        snapshot = state.snapshot()
        if task.unsaved:
            snapshot["unsaved"] = True
        return snapshot

    def _repair_observer(
        self, task: _TaskState, session_id: str, generation: int, next_sequence: int,
    ) -> None:
        """Only a failed host subscription needs reattachment, never a lost read."""
        failed = interrupted = False
        try:
            current = self._lifecycle.reobserve_task(
                task.task_id, session_id, task.sink(generation), next_sequence,
            )
            validate_session_record_view(current, expected_session_id=session_id)
            if current.result is not None:
                task._offer(generation, current)
        except BaseException as error:
            failed = True
            interrupted = not isinstance(error, Exception)
            _retire_exception_graph(error)
        finally:
            current = None
            with task.condition:
                if failed and generation == task.generation:
                    task.generation += 1
                    task.observer_failed = True
                task.transition = False
                task.condition.notify_all()
        if interrupted:
            raise KeyboardInterrupt("task observation interrupted")
        if failed:
            raise ObservationConflictError("task observation unavailable")

    def begin_close(self) -> None:
        """Reject tasks and withdraw adapter-local delivery state."""

        if self.save_release is not None:
            self._lifecycle.quiesce_queue()
        with self._condition:
            self._closing = True
            tasks = tuple(self._tasks.values()) + tuple(self._provisional.values())
            for command_id, response in tuple(self._start_responses.items()):
                if (
                    response.complete
                    and response.participants == 0
                    and not response.delivery_retiring
                ):
                    self._start_responses.pop(command_id, None)
            self._condition.notify_all()
        for task in tasks:
            with task.condition:
                task.closing = True
                task.generation += 1
                task.condition.notify_all()
        with self._condition:
            self._plan_views.clear()
            self._inventory_views.clear()

    def release_terminal_session(
        self,
        task_id: str,
        session_id: str,
        terminal_revision: int,
    ) -> TaskSessionReleaseView:
        """Release terminal stream authority while retaining the task and plan."""

        self._require_task_identity(task_id, session_id)
        receipt_key = (task_id, session_id)
        with self._condition:
            close_receipt = self._close_receipts.get(receipt_key)
            if close_receipt is not None:
                self._close_receipts.move_to_end(receipt_key)
                return TaskSessionReleaseView(task_id, session_id)
            task = self._tasks.get(task_id)
        if task is None:
            raise TaskUnavailableError("task is unavailable")

        with task.condition:
            while task.transition and task.session_id == session_id and not task.session_released and not task.closing:
                task.condition.wait()
            if task.session_id != session_id:
                raise TaskUnavailableError("task is unavailable")
            if (type(terminal_revision) is not int or task.presentation_state is None
                    or task.presentation_state.revision != terminal_revision):
                raise TaskUnavailableError("terminal revision does not match")
            if task.session_released:
                return TaskSessionReleaseView(
                    task_id, session_id, task.scan_unread, bool(task.unanswered),
                    self._mismatch_cleared_locked(task))
            self._require_live_locked(task, session_id)
            delivery = self._terminal_delivery_locked(task)
            task.transition = True
            task.generation += 1
            task.condition.notify_all()
        try:
            return self._release_observed(task, session_id, delivery)
        finally:
            with task.condition:
                task.transition = False
                task.condition.notify_all()

    def _release_observed(
        self, task: _TaskState, session_id: str, delivery: TaskTerminalDelivery,
    ) -> TaskSessionReleaseView:
        task_id = task.task_id
        execution_release = task.execution_session_id == session_id
        ordinary = task.ordinary_integrity
        ordinary_release = ordinary is not None and ordinary.session_id == session_id
        try:
            result = self._lifecycle.release_task_session(task_id, session_id, delivery)
        except BaseException as error:
            _retire_exception_graph(error)
            raise
        if (
            type(result) is not TaskSessionReleaseView
            or result.task_id != task_id
            or result.session_id != session_id
        ):
            raise RuntimeError("task lifecycle returned invalid release data")
        result.__post_init__()
        retained_summary = None
        if execution_release and not task.unopened:
            retained_summary = self._lifecycle.read_task_execution_summary(task_id)
            if (
                type(retained_summary) is not RetainedExecutionSummary
                or retained_summary.task_id != task_id
            ):
                raise RuntimeError(
                    "task lifecycle returned invalid retained execution summary"
                )
        retained_ordinary = self._lifecycle.read_task_inventory_integrity(task_id) if ordinary_release else None
        mismatch_cleared = retained_ordinary is not None and self._clears_execution_mismatch(
            task, delivery.record, retained_ordinary.items)
        # Release holds the task's transition, so nothing else changes this.
        unanswered = task.unanswered if retained_ordinary is None else unanswered_after_check(
            task.unanswered, delivery.record, retained_ordinary.items, ordinary.asked,
            ordinary.ledger_instance)
        scan_completed = delivery.record.kind == "inventory" and delivery.record.state == "completed"
        scan = (self._lifecycle.read_task_scan_details(task_id, task.request_id)
                if scan_completed else None)
        browse = None
        if task.task_kind in BROWSE_KINDS and delivery.record.state == "completed":
            get_snapshot = (self._lifecycle.get_task_storage if task.task_kind == "storage"
                            else self._lifecycle.get_task_comparison)
            browse = get_snapshot(task_id, task.request_id)
        with task.condition:
            self._require_live_locked(task, session_id)
            # A new mismatch reopens it.
            cleared = mismatch_cleared or (task.execution_mismatch_cleared and not (
                ordinary_release and delivery.record.result.integrity == "mismatch"))
            if (retained_summary is not None and task.execution_summary != retained_summary
                    or cleared != task.execution_mismatch_cleared):
                next_revision = _next_execution_revision(task.execution_revision)
                task.execution_summary = retained_summary or task.execution_summary
                task.execution_mismatch_cleared = cleared
                task.execution_revision = next_revision
            if execution_release:
                task.execution_terminal_record = task.terminal_record
            if retained_ordinary is not None:
                if (retained_ordinary.task_id != task_id or retained_ordinary.session_id != session_id
                        or retained_ordinary.request_id != ordinary.request_id
                        or retained_ordinary.location_id != ordinary.location_id or retained_ordinary.mode != ordinary.mode):
                    raise ObservationConflictError("ordinary terminal result changed identity")
                # Replace the live subset, including the empty terminal population.
                replacement = _InventoryIntegrityState(ordinary.mode, ordinary.location_id,
                    ordinary.membership, ordinary.request_id, ordinary.session_id, ordinary.revision + 1,
                    copied_scope=ordinary.copied_scope,
                    ledger_instance=ordinary.ledger_instance,
                    path_rows=None if ordinary.path_rows is None else dict(ordinary.path_rows),
                    row_paths=dict(ordinary.row_paths))
                for item in retained_ordinary.items:
                    replacement.add(asdict(item))
                replacement.complete = True
                replacement.outcome = delivery.record.state
                replacement.result = asdict(retained_ordinary.result)
                replacement.ended_at = delivery.record.ended_at
                task.ordinary_integrity = replacement
            task.unanswered = unanswered
            if browse is not None:
                task.scan_unread = browse.unread
            if scan_completed:
                if scan is None or scan.unread:
                    task.scan_unread = True
                elif not scan.selected_paths and not scan.subtree_roots:
                    task.scan_unread = False
            self._note_run_locked(task, delivery.record)
            run_facts = task.last_run_token, task.run_degraded, task.lost_inventory_audit
            task.session_released = True
            task.closing = True
            if task.task_kind == "sync-plan" or task.restored_check:
                task.inventory_view_dirty = True
            released = TaskSessionReleaseView(
                task_id, session_id, task.scan_unread, bool(unanswered),
                self._mismatch_cleared_locked(task))
            task.condition.notify_all()
        if self.save_release is not None:
            self.save_release(task_id, session_id, *run_facts)
        return released

    def _clears_execution_mismatch(
        self, task: _TaskState, check: SessionRecordView, items: tuple[IntegrityOutcomeView, ...],
    ) -> bool:
        if task.execution_terminal_record is None:
            return False
        operation_ids = tuple(task.execution_membership)
        # Read only if the two outcomes leave it to the files.
        found = (
            item for start in range(0, len(operation_ids), RETAINED_EXECUTION_READ_LIMIT)
            for item in self._lifecycle.read_task_integrity_items(
                task.task_id, operation_ids[start:start + RETAINED_EXECUTION_READ_LIMIT]).items
        )
        return verify_clears_mismatch(task.execution_terminal_record, found, check, items)

    def request_task_close(
        self,
        task_id: str,
        session_id: str | None,
    ) -> TaskCloseRequestView:
        """Cancel a busy session or close one exact task when it is ready."""

        if session_id is None:
            return self._close_task_shell(task_id)
        self._require_task_identity(task_id, session_id)
        receipt_key = (task_id, session_id)
        with self._condition:
            receipt = self._close_receipt_locked(receipt_key)
            if receipt is not None:
                if type(receipt) is not TaskCloseView:
                    raise RuntimeError("task close receipt has invalid ownership")
                return TaskCloseRequestView(task_id, session_id, "closed")
            task = self._tasks.get(task_id)
        if task is None:
            raise TaskUnavailableError("task is unavailable")
        with task.condition:
            if task.session_id != session_id:
                raise TaskUnavailableError("task is unavailable")
            released = task.session_released
            terminal = task.terminal_record is not None
        if not released:
            if not terminal:
                try:
                    if task.unopened and task.presentation_state.started:
                        self._open_input(task, release=True)
                    self._lifecycle.cancel_task_session(task_id, session_id)
                except TaskUnavailableError:
                    with task.condition:
                        if task.terminal_record is None:
                            raise
            return TaskCloseRequestView(task_id, session_id, "pending")
        result = self.close_task(task_id, session_id)
        return TaskCloseRequestView(result.task_id, result.session_id, "closed")

    def close_tasks(
        self, proposed: tuple[tuple[str, str | None], ...],
    ) -> BulkTaskCloseView:
        """Close, in order, each proposed task that is safe to close.

        It never cancels a session and never waits for one to start or end:
        a task that is not ready is kept.
        """

        return BulkTaskCloseView(tuple(
            BulkTaskCloseItemView(task_id, session_id, self._close_if_safe(task_id, session_id))
            for task_id, session_id in proposed
        ))

    def _close_if_safe(self, task_id: str, session_id: str | None) -> str:
        with self._condition:
            # Another Close that has detached this task still holds its slot.
            self._close_receipt_locked((task_id, session_id))
            task = self._tasks.get(task_id)
            if task is None:
                return "closed"  # Task ids are never reused.
            with task.condition:
                if self._closing or not self._safe_to_close_locked(task, session_id):
                    return "kept"
                # Claimed in the hold that found it safe, so no start or
                # replacement can take the task in between.
                if session_id is None:
                    self._claim_shell_locked(task)
                else:
                    delivery = self._retire_task_locked(task)
        try:
            if session_id is None:
                self._close_claimed_shell(task)
            else:
                self._close_retired_task(task, session_id, delivery)
        except Exception as error:
            _retire_exception_graph(error)
            if isinstance(error, TaskCloseSaveRefused):
                return "save_refused"
            if isinstance(error, RecoveryUncertain):
                return "save_uncertain"
            _LOG.error("a task in a bulk close could not be closed")
            return "failed"
        return "closed"

    @staticmethod
    def _safe_to_close_locked(task: _TaskState, session_id: str | None) -> bool:
        """Whether closing loses nothing the user may still have to act on.

        Workflows decide which outcomes are settled, and which files the task's
        checks still owe an answer for. The execution counts too, as a later
        session replaces only the session, unless a Verify has cleared the
        mismatch that was all it found.
        ``closing`` says nothing of a released task, as release sets it too; on
        a blank one it means that another Close has it.
        """

        if task.session_id != session_id or task.transition or task.retiring:
            return False
        if session_id is None:
            return task.restored is None and not task.closing
        current = task.terminal_record
        execution = None if task.execution_mismatch_cleared else task.execution_terminal_record
        return (
            task.session_released
            and current is not None
            and task.lost_inventory_audit is None
            and not task.scan_unread
            and not task.unanswered
            and all(
                outcome_settled(record.kind, record.state, record.result)
                for record in (current, execution) if record is not None
            )
        )

    def _close_task_shell(self, task_id: str) -> TaskCloseRequestView:
        if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
            raise TaskUnavailableError("task is unavailable")
        receipt_key = (task_id, None)
        while True:
            with self._condition:
                receipt = self._close_receipt_locked(receipt_key)
                if receipt is not None:
                    if type(receipt) is not TaskShellView:
                        raise RuntimeError("task shell close receipt has invalid ownership")
                    return TaskCloseRequestView(task_id, None, "closed")
                task = self._tasks.get(task_id)
                if task is None:
                    raise TaskUnavailableError("task is unavailable")
                with task.condition:
                    if task.restored is None:
                        # A start that has attached owns the shell's delivery.
                        if task.session_id is not None or task.transition:
                            raise TaskUnavailableError("task is unavailable")
                    elif self._closing:
                        raise TaskUnavailableError("task is unavailable")
                    if not task.transition:
                        task.transition = task.restored is not None
                        self._claim_shell_locked(task)
                        break
            # A restored task's replacement or another Close may itself
            # leave a tombstone. Read it after the transition settles.
            with task.condition:
                task.condition.wait_for(lambda: not task.transition)
        try:
            return self._close_claimed_shell(task)
        finally:
            if task.restored is not None:
                with task.condition:
                    task.transition = False
                    task.condition.notify_all()

    @staticmethod
    def _claim_shell_locked(task: _TaskState) -> None:
        task.closing = True
        task.generation += 1
        task.condition.notify_all()

    def _close_claimed_shell(self, task: _TaskState) -> TaskCloseRequestView:
        task_id = task.task_id
        receipt_key = (task_id, None)
        detached = False

        def detach() -> None:
            nonlocal detached
            detached = True
            self._drop_task(task, receipt_key, TaskShellView(task_id), None)

        try:
            if task.restored is None:
                result = self._lifecycle.close_task_shell(task_id, detach)
            else:
                result = self._lifecycle.close_restored_task(task_id, task.restored.saved.session_id, detach)
            if type(result) is not TaskShellView or result.task_id != task_id:
                raise RuntimeError("task lifecycle returned invalid shell close data")
            result.__post_init__()
        except BaseException:
            with task.condition:
                task.closing = False
                task.condition.notify_all()
            raise
        finally:
            if detached:
                self._end_close_in_flight(receipt_key)
        self._require_detached(task)
        return TaskCloseRequestView(task_id, None, "closed")

    def close_task(self, task_id: str, session_id: str) -> TaskCloseView:
        """Explicitly release one terminal task and its retained plan."""

        self._require_task_identity(task_id, session_id)
        receipt_key = (task_id, session_id)
        with self._condition:
            receipt = self._close_receipt_locked(receipt_key)
            if receipt is not None:
                if type(receipt) is not TaskCloseView:
                    raise RuntimeError("task close receipt has invalid ownership")
                return receipt
            task = self._tasks.get(task_id)
        if task is None:
            raise TaskUnavailableError("task is unavailable")
        with task.condition:
            while task.transition and task.session_id == session_id:
                task.condition.wait()
            if task.session_id != session_id:
                raise TaskUnavailableError("task is unavailable")
            if not task.session_released:
                raise TaskUnavailableError("task terminal result has not been acknowledged")
            delivery = self._retire_task_locked(task)
        return self._close_retired_task(task, session_id, delivery)

    def _retire_task_locked(self, task: _TaskState) -> TaskTerminalDelivery:
        """Leave a released task only its Close."""

        delivery = self._terminal_delivery_locked(task)
        task.retiring = True
        task.closing = True
        task.generation += 1
        task.condition.notify_all()
        return delivery

    def _close_retired_task(
        self, task: _TaskState, session_id: str, delivery: TaskTerminalDelivery,
    ) -> TaskCloseView:
        task_id = task.task_id
        receipt_key = (task_id, session_id)
        response: _StartResponse | None = None
        with self._condition:
            while True:
                receipt = self._close_receipt_locked(receipt_key)
                if receipt is not None:
                    if type(receipt) is not TaskCloseView:
                        raise RuntimeError("task close receipt has invalid ownership")
                    return receipt
                if self._closing:
                    raise TaskUnavailableError("task registry is closing")
                response_key = task.start_command_id or task.command_id
                response = self._start_responses.get(response_key)
                if response is None and response_key is not None:
                    raise RuntimeError("task start response is unavailable")
                # Restored sessions have no start command or replay receipt.
                owner = response if response is not None else task
                if not owner.delivery_retiring:
                    # A concurrent Close may have yielded the task to a
                    # new action after a definite refusal.
                    with task.condition:
                        if task.session_id != session_id or task.transition:
                            raise TaskUnavailableError("task is unavailable")
                        task.retiring = True
                    owner.delivery_retiring = True
                    self._condition.notify_all()
                    break
                self._condition.wait()

        detached = False

        def detach() -> None:
            nonlocal detached
            detached = True
            self._drop_task(
                task, receipt_key, TaskCloseView(task_id, session_id), response,
            )

        try:
            result = self._lifecycle.close_task(
                task_id,
                session_id,
                delivery,
                detach,
            )
            if (
                type(result) is not TaskCloseView
                or result.task_id != task_id
                or result.session_id != session_id
            ):
                raise RuntimeError("task lifecycle returned invalid close data")
            result.__post_init__()
        except BaseException as error:
            _retire_exception_graph(error)
            with self._condition:
                owner.delivery_retiring = False
                if isinstance(error, TaskCloseSaveRefused):
                    with task.condition:
                        task.retiring = False
                        task.condition.notify_all()
                if (
                    self._closing
                    and self._start_responses.get(response_key) is response
                ):
                    self._start_responses.pop(response_key, None)
                self._condition.notify_all()
            raise
        finally:
            if detached:
                self._end_close_in_flight(receipt_key)
        self._require_detached(task)
        return result

    def _drop_task(
        self,
        task: _TaskState,
        receipt_key: tuple[str, str | None],
        tombstone: TaskCloseView | TaskShellView,
        response: _StartResponse | None,
    ) -> None:
        """Remove the task's entry, views and responses; write its tombstone."""

        with self._condition:
            self._closes_in_flight.add(receipt_key)
            self._close_receipts[receipt_key] = tombstone
            self._close_receipts.move_to_end(receipt_key)
            while len(self._close_receipts) > _CLOSE_RECEIPT_CAPACITY:
                self._close_receipts.popitem(last=False)
            if self._tasks.get(task.task_id) is task:
                self._tasks.pop(task.task_id, None)
                self._rail.remove(task.task_id)
            self._plan_views.pop(task.task_id, None)
            task.comparison = None
            task.storage = None
            self._inventory_views.pop(task.task_id, None)
            for command_id in task.start_response_ids:
                self._start_responses.pop(command_id, None)
            if response is not None:
                response.delivery_retiring = False
                if self._start_responses.get(response.command_id) is response:
                    self._start_responses.pop(response.command_id, None)
            self._condition.notify_all()

    def _require_detached(self, task: _TaskState) -> None:
        with self._condition:
            if self._tasks.get(task.task_id) is task:
                raise RuntimeError("task lifecycle did not detach the task")

    def _end_close_in_flight(self, receipt_key: tuple[str, str | None]) -> None:
        with self._condition:
            self._closes_in_flight.discard(receipt_key)
            self._condition.notify_all()

    def _close_receipt_locked(
        self, receipt_key: tuple[str, str | None],
    ) -> TaskCloseView | TaskShellView | None:
        # A concurrent closer sees the tombstone only once the slot is released.
        while receipt_key in self._closes_in_flight:
            self._condition.wait()
        receipt = self._close_receipts.get(receipt_key)
        if receipt is not None:
            self._close_receipts.move_to_end(receipt_key)
        return receipt

    @staticmethod
    def _terminal_delivery_locked(task: _TaskState) -> TaskTerminalDelivery:
        record = task.terminal_record
        if record is None:
            raise TaskUnavailableError("task terminal record is unavailable")
        return TaskTerminalDelivery(
            record,
            task.terminal_event,
        )

    def _require_task(self, task_id: str, session_id: str) -> _TaskState:
        self._require_task_identity(task_id, session_id)
        with self._condition:
            task = self._tasks.get(task_id)
        if task is None:
            raise TaskUnavailableError("task is unavailable")
        with task.condition:
            self._require_live_locked(task, session_id)
        return task

    def _controlled_task(self, task_id: str, session_id: str) -> _TaskState | None:
        self._require_task_identity(task_id, session_id)
        with self._condition:
            task = self._tasks.get(task_id)
        if task is not None:
            with task.condition:
                self._require_live_locked(task, session_id)
        return task

    @staticmethod
    def _require_live_locked(task: _TaskState, session_id: str) -> None:
        if task.closing or task.session_id != session_id:
            raise TaskUnavailableError("task is unavailable")

    @staticmethod
    def _require_task_identity(task_id: str, session_id: str) -> None:
        if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
            raise TaskUnavailableError("task is unavailable")
        if type(session_id) is not str or _OPAQUE_ID.fullmatch(session_id) is None:
            raise TaskUnavailableError("task is unavailable")


def _next_execution_revision(current: int) -> int:
    if current >= MAX_JAVASCRIPT_SAFE_INTEGER:
        raise OverflowError("execution revision is exhausted")
    return current + 1


def _execution_evidence_wire(value: ExecutionEvidenceResult) -> dict[str, object]:
    if type(value) is not ExecutionEvidenceResult:
        raise RuntimeError("retained execution evidence has invalid data")
    content = value.content
    return {
        "state": value.state.value,
        "content": None if content is None else {
            "algorithm": content.algorithm,
            "digest": content.digest.hex(),
            "size": str(content.size),
            "provenance": content.provenance.value,
            "observed_at": content.observed_at.isoformat(),
        },
    }


def _retained_execution_maps(
    task_id: str,
    run_id: str,
    expected_operation_ids: tuple[str, ...],
    operation_window: object,
    integrity_window: object,
    evidence_window: object,
    *,
    compact: bool = True,
) -> tuple[
    dict[str, object],
    dict[str, object],
    dict[str, dict[str, object]],
]:
    if (
        type(operation_window) is not RetainedExecutionItemWindow
        or type(integrity_window) is not RetainedIntegrityItemWindow
        or type(evidence_window) is not ExecutionEvidenceWindow
        or operation_window.task_id != task_id
        or integrity_window.task_id != task_id
        or operation_window.run_id != run_id
        or operation_window.run_id != integrity_window.run_id
        or evidence_window.run_token != operation_window.run_id
    ):
        raise RuntimeError("retained execution read changed its task binding")
    expected = frozenset(expected_operation_ids)
    operations: dict[str, object] = {}
    for item in operation_window.items:
        if compact:
            try:
                item_id = item.item_id
                if item.phase != "execute" or type(item_id) is not str:
                    raise TypeError
                value: object = {
                    "result": item.outcome.value,
                    "reason": item.reason,
                    "recording": item.recording.value,
                    "recording_reason": (
                        None
                        if item.recording_reason is None
                        else item.recording_reason.value
                    ),
                    "detail_omitted_count": item.detail_omitted_count,
                }
            except (AttributeError, TypeError) as error:
                raise RuntimeError(
                    "retained operation item has invalid data"
                ) from error
        else:
            view = result_item_view(item)
            if type(view) is not OperationItemView:
                raise RuntimeError("retained operation item has invalid data")
            item_id = view.item_id
            value = view
        if item_id not in expected or item_id in operations:
            raise RuntimeError("retained operation item has invalid data")
        operations[item_id] = value
    integrity: dict[str, object] = {}
    for item in integrity_window.items:
        if compact:
            try:
                item_id = item.item_id
                if item.phase != "verify" or type(item_id) is not str:
                    raise TypeError
                value = {
                    "result": item.result.value,
                    "reason": None if item.reason is None else item.reason.value,
                    "recording": item.recording.value,
                    "record_disposition": (
                        None
                        if item.record_disposition is None
                        else item.record_disposition.value
                    ),
                    "detail_omitted_count": item.detail_omitted_count,
                }
            except (AttributeError, TypeError) as error:
                raise RuntimeError(
                    "retained integrity item has invalid data"
                ) from error
        else:
            view = result_item_view(item)
            if type(view) is not IntegrityOutcomeView:
                raise RuntimeError("retained integrity item has invalid data")
            item_id = view.item_id
            value = view
        if item_id not in expected or item_id in integrity:
            raise RuntimeError("retained integrity item has invalid data")
        integrity[item_id] = value
    return operations, integrity, _execution_evidence_map(evidence_window, expected)


def _execution_evidence_map(
    evidence_window: ExecutionEvidenceWindow, expected: set[str] | frozenset[str],
) -> dict[str, dict[str, object]]:
    evidence: dict[str, dict[str, object]] = {}
    for result in evidence_window.results:
        if type(result) is not ExecutionEvidenceResult:
            raise RuntimeError("retained execution evidence has invalid data")
        if result.operation_id not in expected or result.operation_id in evidence:
            raise RuntimeError("retained execution evidence is duplicated")
        evidence[result.operation_id] = _execution_evidence_wire(result)
    return evidence


def _decorate_execution_window(
    window: dict[str, object],
    execution: dict[str, object],
    operations: Mapping[str, object],
    integrity: Mapping[str, object],
    evidence: Mapping[str, dict[str, object]],
) -> dict[str, object]:
    rows = []
    for row in window["rows"]:
        operation_id = row["operation_id"]
        overlay = None
        if operation_id is not None:
            operation = operations.get(operation_id)
            automatic = integrity.get(operation_id)
            current_evidence = evidence.get(operation_id)
            overlay = {
                "operation": (
                    None if operation is None else dict(operation)
                ),
                "automatic_verification": (
                    None if automatic is None else dict(automatic)
                ),
                "evidence": (
                    None
                    if current_evidence is None
                    else {
                        **current_evidence,
                        "content": (
                            None
                            if current_evidence["content"] is None
                            else dict(current_evidence["content"])
                        ),
                    }
                ),
            }
        rows.append({**row, "execution": overlay})
    return {
        **window,
        "execution": execution,
        "rows": rows,
    }


def _execution_detail_empty(
    disposition: str,
    execution_revision: int,
    operation_id: str,
) -> dict[str, object]:
    return {
        "disposition": disposition,
        "execution_revision": execution_revision,
        "operation_id": operation_id,
        "operation": None,
        "automatic_verification": None,
        "evidence": None,
    }


def _require_opaque_id(value: object, label: str) -> None:
    if type(value) is not str or _OPAQUE_ID.fullmatch(value) is None:
        raise RuntimeError(f"{label} is invalid")


__all__ = [
    "ObservationConflictError",
    "TaskRegistry",
]
