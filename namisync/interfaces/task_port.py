"""Task lifecycle contract and exact adapter-facing task views."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

from namisync.interfaces.database_guidance import DesktopGuidance
from namisync.interfaces.ui_state import MAX_JAVASCRIPT_SAFE_INTEGER

from namisync.workflows import (
    MAX_RECOVERY_TASKS,
    RecoveryRefused,
    RecoveryTask,
    BASELINE_KIND, REBASELINE_KIND, VERIFY_KIND,
    EXECUTION_KIND,
    COMPARISON_KIND, STORAGE_KIND, StorageSnapshot, AdoptionRefusal, AdoptionResult, AdoptionReview, ComparisonSnapshot,
    INVENTORY_KIND,
    PLAN_KIND,
    ExecutionEvidenceWindow,
    ForgetResultView,
    ForgetReviewView,
    HistoryItemPageView,
    HistoryNoteSaveView,
    HistoryRunPageView,
    HistoryRunSummaryView,
    LedgerLocationPageView,
    LocationCountsView,
    PurgeResultView,
    PurgeReviewView,
    RetainedExecutionItemWindow,
    RetainedExecutionSummary,
    RetainedIntegrityItemWindow,
    SessionAdmissionRefused,
    PlanProjection,
    InventoryProjection,
    InventoryPublication,
    InventoryDetails,
    RetainedInventoryIntegrity,
)
from namisync.workflows.database_maintenance import (
    DatabaseLeftoverListing,
    DatabasePairBackup,
    DatabasePairCheck,
    DatabasePairRestore,
    RestoreReview,
)
from namisync.workflows.inventory import LocationCandidate, PresetLocationAdmission
from namisync.workflows.presets import (
    PresetApplicationView,
    PresetChangeView,
    PresetProbeView,
    PresetsView,
)
from namisync.workflows.runtime import InventoryChecksums, PruneRefused, PruneResult, PruneReview
from namisync.workflows.views import (
    PhaseResultView,
    SavedSettingsView,
    SettingsSaveView,
    SemanticSettingsPatchView,
    SessionEventView,
    SessionRecordView,
    SetupOptionsView,
    validate_session_record_view,
)


TASK_EFFECT_CAPACITY = MAX_RECOVERY_TASKS
_RAIL_LABEL_LIMIT = 512
_OPAQUE_ID = re.compile(r"[0-9a-f]{32}")
_TASK_ID = re.compile(r"task-[0-9a-f]{32}")
BROWSE_KINDS = frozenset({COMPARISON_KIND, STORAGE_KIND})
_TASK_KINDS = BROWSE_KINDS | {PLAN_KIND, INVENTORY_KIND}
_TASK_RECORD_PAUSE_SUPPORT = {
    PLAN_KIND: False,
    COMPARISON_KIND: False,
    STORAGE_KIND: False,
    INVENTORY_KIND: False,
    EXECUTION_KIND: True,
    BASELINE_KIND: True, REBASELINE_KIND: True, VERIFY_KIND: True,
}

TaskDeliveryUpdate = SessionEventView | SessionRecordView
TaskDeliverySink = Callable[[TaskDeliveryUpdate], None]


@dataclass(frozen=True, slots=True)
class SessionObservationSink:
    offer: TaskDeliverySink
    external_wait: Callable[[str, bool], None] | None = field(default=None, kw_only=True)

    def __call__(self, update: TaskDeliveryUpdate) -> None:
        self.offer(update)


@dataclass(frozen=True, slots=True)
class TaskObservationSink(SessionObservationSink):
    recover: Callable[[SessionRecordView], None]
    fail: Callable[[str], None]
    # The observed session's stream reported its audit degraded: advisory,
    # monotonic, and given precedence by the terminal result.
    audit_degraded: Callable[[str], None]


TaskDeliveryFactory = Callable[[str], TaskDeliverySink]
TaskShellDeliveryFactory = Callable[[str], None]
# Removes the adapter's delivery state for one retired task.
TaskDetach = Callable[[], None]


@dataclass(frozen=True, slots=True)
class _PlanSelectionSummary:
    revision: int
    state: str
    requires_destructive_confirmation: bool
    irreversible_update_count: int
    destructive_operation_count: int
    irreversible_operation_count: int
    destructive_operation_counts: Mapping[str, int]
    required_bytes: str


class TaskUnavailableError(LookupError):
    """A task is absent, closed, or does not own the supplied session."""


class TaskCapacityError(TaskUnavailableError):
    """No task slot was free for a create or a start that needs a new task."""


class TaskSlotReservedError(TaskCapacityError):
    """Only the slot kept for replacing a task was free."""


class TaskAdmissionBusyError(RuntimeError):
    """The dispatcher refused a task start before admission. The user can retry."""


class TaskMaintenancePendingError(TimeoutError):
    """No session was admitted because idle maintenance has not settled."""


class TaskDatabaseMaintenanceError(RuntimeError):
    """No session was admitted because database maintenance holds the pair."""


class TaskCloseSaveRefused(RecoveryRefused):
    """No retirement was saved and no cleanup began. The task remains usable."""


class LedgerRestoringError(SessionAdmissionRefused):
    """No session was admitted because this window is restoring the ledger."""


class LedgerRestoredError(SessionAdmissionRefused):
    """No session was admitted because the ledger it read was restored meanwhile."""


class TaskIntentConflictError(RuntimeError):
    """A task command id was reused for a different resolved intent."""


@dataclass(frozen=True, slots=True)
class TaskStartView:
    task_id: str
    request_id: str
    session_id: str

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)
        _require_opaque_id(self.request_id, "task request id")
        _require_opaque_id(self.session_id, "task session id")


@dataclass(frozen=True, slots=True)
class TaskSetupLocationView:
    """A started task's folder as its start named it: shown, never resolved."""

    display: str

    def __post_init__(self) -> None:
        if type(self.display) is not str or not self.display:
            raise TypeError("Setup location display must be text")
        self.display.encode("utf-8")

    @property
    def rail_label(self) -> str:
        """Bound the aggregate list while retaining both the root and the leaf."""
        if len(self.display) <= _RAIL_LABEL_LIMIT:
            return self.display
        half = _RAIL_LABEL_LIMIT // 2
        return self.display[:half - 1] + "…" + self.display[-half:]


def released_run_facts(
    kind: str, state: str, disposition: str, audit: str, request_id: str,
    execution_run: str | None, last_run: str | None, degraded: bool,
    lost: str | None, *, checked_files: bool, recorded_comparison: bool = False,
) -> tuple[str | None, bool, str | None]:
    """B9 links prefer an execution that ran, then the latest run of the task."""
    if kind == COMPARISON_KIND:
        return (request_id, audit == "degraded", lost) if recorded_comparison else (last_run, degraded, lost)
    if disposition != "ran" or kind in (PLAN_KIND, STORAGE_KIND) or (kind == INVENTORY_KIND and state == "canceled"):
        return last_run, degraded, lost
    if kind != EXECUTION_KIND:
        if audit == "degraded":
            lost = (lost or "scan") if kind == INVENTORY_KIND else "check"
        elif state == "completed" and (lost == "scan" or checked_files):
            lost = None
    return execution_run or request_id, degraded or audit == "degraded", lost


@dataclass(frozen=True, slots=True)
class RestoredTask:
    saved: RecoveryTask
    task_kind: str
    folders: tuple[TaskSetupLocationView, ...]
    interrupted: bool = False
    held: bool = False
    last_committed_seq: int = 0

    @property
    def state(self) -> str:
        if self.saved.close_only:
            return "close-only"
        if self.interrupted:
            return "interrupted"
        return "unknown" if self.saved.unresolved else "ready"

    @property
    def can_restart(self) -> bool:
        return self.state in ("ready", "interrupted")


@dataclass(frozen=True, slots=True)
class PlanAgainReadinessView:
    source_state: str
    source_candidates: tuple[str, ...]
    target_state: str
    target_candidates: tuple[str, ...]

    def __post_init__(self) -> None:
        states = {"resolved", "offline", "ambiguous", "missing", "unavailable", "changed"}
        if self.source_state not in states or self.target_state not in states:
            raise ValueError("Plan-again readiness state is invalid")
        for candidates in (self.source_candidates, self.target_candidates):
            if type(candidates) is not tuple or not all(
                type(item) is str and bool(item) for item in candidates
            ):
                raise TypeError("Plan-again readiness candidates are invalid")


@dataclass(frozen=True, slots=True)
class TaskSetupSnapshotView:
    setup_state: str
    task_kind: str | None
    source: TaskSetupLocationView | None
    target: TaskSetupLocationView | None
    root: TaskSetupLocationView | None
    options: SetupOptionsView | None
    plan_again: PlanAgainReadinessView | None = None
    # Whether the host would open an Edit setup draft of this task now.
    can_edit: bool = False
    record: bool = False

    def __post_init__(self) -> None:
        if type(self.record) is not bool or self.record and self.task_kind != COMPARISON_KIND:
            raise TypeError("Setup recording choice is invalid")
        if type(self.can_edit) is not bool:
            raise TypeError("Setup snapshot edit availability is invalid")
        if self.setup_state not in {"default", "frozen"}:
            raise ValueError("Setup snapshot state is invalid")
        if self.task_kind is not None and self.task_kind not in _TASK_KINDS:
            raise ValueError("Setup snapshot task kind is invalid")
        for value in (self.source, self.target, self.root):
            if value is not None and type(value) is not TaskSetupLocationView:
                raise TypeError("Setup snapshot location is invalid")
        if self.options is not None and type(self.options) is not SetupOptionsView:
            raise TypeError("Setup snapshot options are invalid")
        if self.plan_again is not None and type(self.plan_again) is not PlanAgainReadinessView:
            raise TypeError("Plan-again readiness is invalid")
        if self.plan_again is not None:
            self.plan_again.__post_init__()
        if self.setup_state == "default" and (
            self.task_kind is not None
            or any(value is not None for value in (self.source, self.target, self.root))
            or self.options is None
            or self.plan_again is not None
            or self.can_edit
        ):
            raise ValueError("default Setup snapshot is inconsistent")
        if self.setup_state == "frozen" and self.task_kind == "sync-plan" and (
            self.source is None
            or self.target is None
            or self.root is not None
            or self.options is None
        ):
            raise ValueError("frozen plan Setup snapshot is inconsistent")
        if self.task_kind == COMPARISON_KIND and (
            self.source is None or self.target is None or self.root is not None
            or self.options is not None or self.plan_again is not None or self.can_edit
        ):
            raise ValueError("comparison Setup snapshot is inconsistent")
        if self.task_kind == STORAGE_KIND and self.can_edit:
            raise ValueError("Storage has no Edit setup draft")
        if self.setup_state == "frozen" and self.task_kind in (INVENTORY_KIND, STORAGE_KIND) and (
            self.root is None
            or self.source is not None
            or self.target is not None
            or self.options is not None
            or self.plan_again is not None
        ):
            raise ValueError("frozen inventory Setup snapshot is inconsistent")


@dataclass(frozen=True, slots=True)
class TaskStartOutcome:
    """A task's first session, and the folders it started on for display.

    ``folders`` is source then target for a plan, the root for an inventory.
    The admitted identities and options stay with the service.
    """

    start: TaskStartView
    task_kind: str
    folders: tuple[TaskSetupLocationView, ...]
    unsaved: bool = False
    record: bool = False

    def __post_init__(self) -> None:
        if type(self.record) is not bool or self.record and self.task_kind != COMPARISON_KIND:
            raise TypeError("task recording choice is invalid")
        if type(self.start) is not TaskStartView:
            raise TypeError("task start outcome has invalid identity")
        if type(self.unsaved) is not bool or self.unsaved and self.task_kind != PLAN_KIND:
            raise TypeError("only a new plan can start in memory")
        if self.task_kind not in _TASK_KINDS:
            raise ValueError("task start outcome kind is invalid")
        if (
            type(self.folders) is not tuple
            or len(self.folders) != (1 if self.task_kind in (INVENTORY_KIND, STORAGE_KIND) else 2)
            or any(type(item) is not TaskSetupLocationView for item in self.folders)
        ):
            raise TypeError("task start outcome has invalid folders")


@dataclass(frozen=True, slots=True)
class TaskSetupView:
    """What the service keeps of a started task's Setup, beside its folders."""

    task_kind: str
    options: SetupOptionsView | None
    plan_again: PlanAgainReadinessView | None


@dataclass(frozen=True, slots=True)
class TaskSetupDraftView:
    """A started task's Setup, its folders found and admitted afresh."""

    task_kind: str
    source: PresetLocationAdmission | None
    target: PresetLocationAdmission | None
    root: PresetLocationAdmission | None
    options: SetupOptionsView | None

    def __post_init__(self) -> None:
        plan = self.task_kind == PLAN_KIND
        if self.task_kind not in (PLAN_KIND, INVENTORY_KIND) or any(
            (value is not None) != wanted
            for value, wanted in (
                (self.source, plan), (self.target, plan),
                (self.root, not plan), (self.options, plan),
            )
        ):
            raise ValueError("task Setup draft is inconsistent")
        for value in (self.source, self.target, self.root):
            if value is not None and type(value) is not PresetLocationAdmission:
                raise TypeError("task Setup draft location is invalid")


@dataclass(frozen=True, slots=True)
class TaskShellView:
    task_id: str

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)


@dataclass(frozen=True, slots=True)
class TaskPredecessorView:
    """The task a listed task replaced.

    ``run_token`` names the History run of the last task in the chain that
    ran. ``kept`` says why the replaced task was not closed, and only while it
    is still listed.
    """

    task_id: str
    run_token: str | None
    kept: str | None

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)
        if self.run_token is not None:
            _require_opaque_id(self.run_token, "predecessor run token")
        if self.kept not in {None, "audit-degraded", "close-failed"}:
            raise ValueError("predecessor kept reason is invalid")


@dataclass(frozen=True, slots=True)
class TaskSummaryView:
    task_id: str
    session_id: str | None
    session_state: str | None
    session_released: bool
    task_kind: str | None = None
    request_id: str | None = None
    plan_request_id: str | None = None
    session_kind: str | None = None
    execution_session_id: str | None = None
    predecessor: TaskPredecessorView | None = None
    scan_unread: bool = False
    check_unanswered: bool = False
    mismatch_cleared: bool | None = None
    prior_session_id: str | None = None
    restore_state: str | None = None
    folder_labels: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)
        if self.predecessor is not None:
            if type(self.predecessor) is not TaskPredecessorView:
                raise TypeError("task summary predecessor is invalid")
            self.predecessor.__post_init__()
            if self.predecessor.task_id == self.task_id:
                raise ValueError("task summary names itself as its predecessor")
        if self.session_id is not None:
            _require_opaque_id(self.session_id, "task session id")
        if self.session_state not in {
            None,
            "active",
            "completed",
            "failed",
            "canceled",
            "refused",
        }:
            raise ValueError("task summary state is invalid")
        if type(self.session_released) is not bool:
            raise TypeError("task summary release state is invalid")
        if type(self.scan_unread) is not bool:
            raise TypeError("task summary scan state is invalid")
        if self.scan_unread and self.task_kind is None:
            raise ValueError("a blank task has no scan state")
        if type(self.check_unanswered) is not bool:
            raise TypeError("task summary check state is invalid")
        if self.check_unanswered and self.task_kind is None:
            raise ValueError("a blank task has no check state")
        if self.mismatch_cleared is not None:
            if type(self.mismatch_cleared) is not bool:
                raise TypeError("task summary mismatch state is invalid")
            if self.task_kind != "sync-plan":
                raise ValueError("only a sync task has a mismatch state")
        if (self.session_state is None) != (self.session_id is None):
            raise ValueError("task summary session state is inconsistent")
        if self.session_released and self.session_state in {None, "active"}:
            raise ValueError("released task requires terminal session truth")
        if self.task_kind is not None and self.task_kind not in _TASK_KINDS:
            raise ValueError("task summary kind is invalid")
        if type(self.folder_labels) is not tuple:
            raise TypeError("task folder labels must be a tuple")
        if self.folder_labels or self.restore_state is not None:
            count = 1 if self.task_kind in (INVENTORY_KIND, STORAGE_KIND) else 2
            if self.task_kind is None or len(self.folder_labels) != count:
                raise ValueError("task folder labels do not match the task kind")
            for label in self.folder_labels:
                if type(label) is not str or not 0 < len(label) <= _RAIL_LABEL_LIMIT:
                    raise ValueError("invalid task folder label")
                label.encode("utf-8")
        if self.task_kind in BROWSE_KINDS or self.session_kind in BROWSE_KINDS:
            if (self.restore_state not in (None, "ready", "close-only")
                    or self.task_kind not in BROWSE_KINDS
                    or (self.restore_state is None and self.task_kind != self.session_kind)
                    or self.check_unanswered
                    or self.scan_unread and (not self.session_released or self.session_state != "completed")):
                raise ValueError("comparison session is inconsistent")
        if self.restore_state in ("opening", "check"):
            if (self.session_id is None or self.prior_session_id is not None or self.task_kind is None
                    or self.request_id is None or self.session_kind not in (
                        EXECUTION_KIND, VERIFY_KIND, BASELINE_KIND, REBASELINE_KIND,
                    )):
                raise ValueError("invalid restored session")
            if self.session_kind != EXECUTION_KIND:
                _require_opaque_id(self.request_id, "integrity request")
                if self.plan_request_id is not None or self.execution_session_id is not None:
                    raise ValueError("unexpected restored execution")
                return
            if self.restore_state == "check":
                raise ValueError("unexpected saved check")
        elif self.restore_state is not None or self.prior_session_id is not None:
            _require_opaque_id(self.prior_session_id, "prior session id")
            if (self.restore_state not in {"ready", "interrupted", "unknown", "close-only"}
                    or self.task_kind is None or self.session_id is not None
                    or self.request_id is not None or self.plan_request_id is not None
                    or self.session_kind is not None or self.execution_session_id is not None
                    or self.scan_unread or self.check_unanswered or self.mismatch_cleared is not None):
                raise ValueError("restored task summary is inconsistent")
            return
        if self.request_id is not None:
            _require_opaque_id(self.request_id, "task request id")
        if (self.task_kind is None) != (self.request_id is None):
            raise ValueError("task summary request identity is inconsistent")
        if self.plan_request_id is not None:
            _require_opaque_id(self.plan_request_id, "original plan request id")
        if (self.task_kind == "sync-plan") != (self.plan_request_id is not None):
            raise ValueError("task summary original plan identity is inconsistent")
        if (
            self.session_kind is not None
            and self.session_kind not in _TASK_RECORD_PAUSE_SUPPORT
        ):
            raise ValueError("task summary session kind is invalid")
        if (self.session_id is None) != (self.session_kind is None):
            raise ValueError("task summary session kind is inconsistent")
        if self.execution_session_id is not None:
            _require_opaque_id(self.execution_session_id, "original execution session id")
        has_execution = self.task_kind == PLAN_KIND and self.session_kind not in (None, PLAN_KIND)
        if has_execution != (self.execution_session_id is not None) or (
            (self.session_kind == EXECUTION_KIND)
            != (self.execution_session_id is not None and self.execution_session_id == self.session_id)
        ):
            raise ValueError("task summary execution identity is inconsistent")


@dataclass(frozen=True, slots=True)
class TaskListView:
    tasks: tuple[TaskSummaryView, ...]

    def __post_init__(self) -> None:
        if type(self.tasks) is not tuple or len(self.tasks) > TASK_EFFECT_CAPACITY:
            raise ValueError("task list is invalid")
        seen: set[str] = set()
        for task in self.tasks:
            if type(task) is not TaskSummaryView:
                raise TypeError("task list item is invalid")
            task.__post_init__()
            if task.task_id in seen:
                raise ValueError("task list repeats an identity")
            seen.add(task.task_id)


@dataclass(frozen=True, slots=True)
class TaskCloseRequestView:
    task_id: str
    session_id: str | None
    disposition: str

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)
        if self.session_id is not None:
            _require_opaque_id(self.session_id, "task session id")
        if self.disposition not in {"pending", "closed"}:
            raise ValueError("task close disposition is invalid")
        if self.session_id is None and self.disposition != "closed":
            raise ValueError("blank task close cannot remain pending")


@dataclass(frozen=True, slots=True)
class BulkTaskCloseItemView:
    """What a bulk close did with one proposed task.

    ``closed``: closed now, or no longer listed. ``kept``: not safe to close,
    and nothing was done to it. ``failed``: its close began and did not finish.
    A refused save leaves the task usable. An uncertain save needs reopening.
    """

    task_id: str
    session_id: str | None
    disposition: str

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)
        if self.session_id is not None:
            _require_opaque_id(self.session_id, "task session id")
        if self.disposition not in {"closed", "kept", "failed"} and (
            self.session_id is None or self.disposition not in {"save_refused", "save_uncertain"}
        ):
            raise ValueError("bulk task close disposition is invalid")


@dataclass(frozen=True, slots=True)
class BulkTaskCloseView:
    tasks: tuple[BulkTaskCloseItemView, ...]


@dataclass(frozen=True, slots=True)
class TaskCloseView:
    task_id: str
    session_id: str

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)
        _require_opaque_id(self.session_id, "task session id")


@dataclass(frozen=True, slots=True)
class TaskSessionReleaseView:
    """An exact released session.

    ``scan_unread``, ``check_unanswered`` and ``mismatch_cleared`` are the
    registry's facts about the task as this release left it, equal to those its
    task list gives; the lifecycle leaves the defaults.
    """

    task_id: str
    session_id: str
    scan_unread: bool = False
    check_unanswered: bool = False
    mismatch_cleared: bool | None = None

    def __post_init__(self) -> None:
        _require_task_id(self.task_id)
        _require_opaque_id(self.session_id, "task session id")
        if type(self.scan_unread) is not bool:
            raise TypeError("task release scan state is invalid")
        if type(self.check_unanswered) is not bool:
            raise TypeError("task release check state is invalid")
        if self.mismatch_cleared is not None and type(self.mismatch_cleared) is not bool:
            raise TypeError("task release mismatch state is invalid")


@dataclass(frozen=True, slots=True)
class TaskTerminalDelivery:
    """Exact terminal delivery fact supplied to application settlement."""

    record: SessionRecordView
    terminal_event: SessionEventView | None = None

    def __post_init__(self) -> None:
        _validate_task_observation(self.record)
        event = self.terminal_event
        if event is None:
            return
        _validate_task_observation(
            event,
            expected_session_id=self.record.session_id,
        )
        if event.body_type != "Terminal":
            raise ValueError("task terminal delivery event is not terminal")


class TaskLifecyclePort(Protocol):
    """Narrow task-bound application lifecycle surface for adapters."""

    def create_task_shell(
        self,
        command_id: str,
        delivery_factory: TaskShellDeliveryFactory,
    ) -> TaskShellView: ...

    def close_task_shell(self, task_id: str, detach: TaskDetach) -> TaskShellView: ...

    def restore_tasks(self) -> tuple[RestoredTask, ...]: ...

    def quiesce_queue(self) -> None: ...

    def open_held_task(
        self, task_id: str, session_id: str,
        prepare: Callable[[tuple[str, ...], Iterable[Mapping[str, object]], PhaseResultView | None,
                           frozenset[str] | None, tuple[PlanProjection, _PlanSelectionSummary, str, str] | None],
                          Callable[[], None]], *,
        check: Callable[[], None], guard: Callable[[], AbstractContextManager], review: bool,
    ) -> RestoredTask | None: ...

    def get_held_inventory(self, task_id: str, ledger_instance: str) -> InventoryPublication: ...

    def close_restored_task(
        self, task_id: str, prior_session_id: str, detach: TaskDetach,
    ) -> TaskShellView: ...

    def cancel_task_session(self, task_id: str, session_id: str) -> object: ...

    def read_setup_options(self) -> SetupOptionsView: ...

    def commit_setup_defaults(self, patch: SemanticSettingsPatchView) -> SetupOptionsView: ...

    def prepare_setup_options(self, value: SetupOptionsView) -> SetupOptionsView: ...

    def read_presets(self) -> PresetsView: ...

    def probe_presets(self) -> PresetProbeView: ...

    def save_sync_preset(
        self,
        name: str,
        source: LocationCandidate,
        target: LocationCandidate,
        options: SetupOptionsView,
    ) -> PresetChangeView: ...

    def save_inventory_preset(
        self, name: str, root: LocationCandidate,
    ) -> PresetChangeView: ...

    def rename_preset(self, name: str, new_name: str) -> PresetChangeView: ...

    def delete_preset(self, name: str) -> PresetChangeView: ...

    def reorder_presets(
        self, kind: str, names: tuple[str, ...], from_index: int, to_index: int,
    ) -> PresetChangeView: ...

    def recover_presets(self) -> PresetChangeView: ...

    def apply_preset(self, name: str) -> PresetApplicationView: ...

    def list_history_page(
        self,
        limit: int,
        *,
        activity_kind: str | tuple[str, ...] | None,
        since: datetime | None,
        until: datetime | None,
        after: str | None,
    ) -> HistoryRunPageView: ...

    def get_history_summary(self, run_token: str) -> HistoryRunSummaryView: ...

    def get_history_items(
        self,
        run_token: str,
        *,
        after_order: int,
        through_order: int | None,
        removed_item_count: int | None,
        limit: int,
    ) -> HistoryItemPageView: ...

    def save_history_note(
        self, run_token: str, expected: str | None, note: str | None,
    ) -> HistoryNoteSaveView: ...

    def read_ledger_instance(self) -> str: ...

    def require_ledger_instance(self, expected: str) -> None: ...

    def list_locations(self, *, after: int | None, query: str = "") -> LedgerLocationPageView: ...

    def read_location_counts(self, location_id: int) -> LocationCountsView | None: ...

    def review_forget(self, location_id: int) -> ForgetReviewView | None: ...

    def commit_forget(self, location_id: int, token: str) -> ForgetResultView: ...

    def read_settings(self) -> SavedSettingsView: ...

    def save_changed_settings(
        self, patch: SemanticSettingsPatchView, *,
        all_details_days: int | None = None, changes_days: int | None = None,
    ) -> SettingsSaveView: ...

    def review_prune(self, *, all_details_days: int, changes_days: int) -> PruneReview: ...

    def commit_prune(self, token: str, *, enable: tuple[int, int] | None = None) -> PruneResult: ...

    def disable_auto_prune(self) -> SavedSettingsView: ...

    def prune_status(self) -> tuple[bool, PruneRefused | None, tuple[date, int] | None]: ...

    def review_purge(self, location_id: int) -> PurgeReviewView | None: ...

    def commit_purge(self, location_id: int, token: str) -> PurgeResultView: ...

    def list_database_leftovers(self) -> tuple[DatabaseLeftoverListing, ...]: ...

    def check_databases(self) -> DatabasePairCheck: ...

    def backup_databases(self) -> DatabasePairBackup: ...

    def delete_database_file(self, role: str, token: str) -> str: ...

    def review_restore(self, role: str, backup: str) -> RestoreReview: ...

    def restore_database(
        self, role: str, backup: str, *, listed: bool,
    ) -> DatabasePairRestore: ...

    def desktop_guidance(self) -> DesktopGuidance: ...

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
    ) -> TaskStartView | TaskStartOutcome: ...

    def start_task_storage(
        self, task_id: str, session_id: str | None, path: str, *,
        retire: bool, command_id: str, signature: tuple[object, ...], delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | TaskStartOutcome: ...

    def get_task_storage(self, task_id: str, request_id: str) -> StorageSnapshot: ...

    def start_task_comparison(
        self, task_id: str, session_id: str | None, a: str, b: str, record: bool, *,
        retire: bool, command_id: str, signature: tuple[object, ...], delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | TaskStartOutcome: ...

    def get_task_comparison(self, task_id: str, request_id: str) -> ComparisonSnapshot: ...

    def review_task_adoption(self, task_id: str, request_id: str, node_id: str | None, review_id: str) -> AdoptionReview | AdoptionRefusal: ...

    def dismiss_task_adoption(self, task_id: str, request_id: str, review_id: str) -> bool: ...

    def commit_task_adoption(self, task_id: str, request_id: str, token: str, direction: str) -> AdoptionResult | AdoptionRefusal: ...

    def start_task_setup_inventory(
        self,
        task_id: str,
        root: LocationCandidate,
        *,
        command_id: str,
        signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | TaskStartOutcome: ...

    def start_task_inventory_refresh(
        self, task_id: str, request_id: str, *, location_id: int, ledger_instance: str,
        selected_paths: tuple[str, ...], subtree_roots: tuple[str, ...],
        command_id: str, signature: tuple[object, ...],
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView: ...

    def start_task_inventory_integrity(
        self, task_id: str, request_id: str, *, location_id: int, ledger_instance: str,
        selected_paths: tuple[str, ...], mode: str, accept_current_evidence: bool,
        command_id: str, signature: tuple[object, ...], delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView: ...

    def read_task_inventory_integrity(self, task_id: str) -> RetainedInventoryIntegrity: ...

    def read_task_scan_details(self, task_id: str, request_id: str) -> InventoryDetails | None: ...

    def read_task_copied_paths(self, task_id: str) -> tuple[str, ...]: ...

    def change_task_inventory_visibility(
        self, task_id: str, request_id: str, *, action: str, location_id: int,
        ledger_instance: str, row_ids: tuple[str, ...], expected_revision: int, command_id: str,
        signature: tuple[object, ...],
    ) -> dict[str, object]: ...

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
    ) -> TaskStartView | TaskStartOutcome: ...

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
    ) -> TaskStartView | TaskStartOutcome | object: ...

    def start_task_execution(
        self,
        task_id: str,
        request_id: str,
        *,
        expected_revision: int,
        destructive_acknowledged: bool,
        command_id: str,
        delivery_factory: TaskDeliveryFactory,
    ) -> TaskStartView | object: ...

    def recover_task_execution(
        self,
        task_id: str,
        request_id: str,
        *,
        expected_revision: int,
        destructive_acknowledged: bool,
        command_id: str,
    ) -> TaskStartView | None: ...

    def read_task_setup(self, task_id: str) -> TaskSetupView: ...

    def admit_task_setup(self, task_id: str) -> TaskSetupDraftView: ...

    def get_plan_projection(
        self, request_id: str
    ) -> tuple[PlanProjection, _PlanSelectionSummary, str, str]: ...

    def get_plan_selection_phase(self, request_id: str, expected_revision: int) -> str: ...

    def get_plan_selection_membership(
        self,
        request_id: str,
        expected_revision: int,
    ) -> frozenset[str]: ...

    def get_task_inventory_projection(self, task_id: str, request_id: str) -> tuple[InventoryProjection, InventoryDetails]: ...

    def get_task_execution_inventory(self, task_id: str, request_id: str, session_id: str, *, ledger_instance: str | None = None) -> InventoryPublication: ...

    def read_inventory_checksums(
        self, location_id: int, row_ids: tuple[str, ...], *, ledger_instance: str,
    ) -> InventoryChecksums: ...

    def read_inventory_detail(self, location_id: int, row_id: str, *, ledger_instance: str) -> dict[str, object] | None: ...

    def reobserve_task(
        self,
        task_id: str,
        session_id: str,
        sink: TaskDeliverySink,
        from_sequence: int,
    ) -> SessionRecordView: ...

    def release_task_session(
        self,
        task_id: str,
        session_id: str,
        delivery: TaskTerminalDelivery,
    ) -> TaskSessionReleaseView: ...

    def pause_task_session(self, task_id: str, session_id: str) -> object: ...

    def resume_generation(self) -> int: ...

    def resume_task_session(self, task_id: str, session_id: str, *, generation: int) -> object: ...

    def pause_all_task_sessions(self) -> object: ...

    def resume_all_task_sessions(self, *, generation: int) -> object: ...

    def cancel_all_task_sessions(self, *, skipped: list[str]) -> object: ...

    def local_blocker(self, session_id: str) -> str | None: ...

    def wait_task_settlement(self, session_id: str) -> None: ...

    def close_task(
        self,
        task_id: str,
        session_id: str,
        delivery: TaskTerminalDelivery,
        detach: TaskDetach,
    ) -> TaskCloseView: ...

    def read_live_execution_evidence(
        self, request_id: str, session_id: str, operation_ids: tuple[str, ...],
    ) -> ExecutionEvidenceWindow: ...

    def read_task_execution_summary(self, task_id: str) -> RetainedExecutionSummary: ...

    def read_task_execution_items(
        self, task_id: str, operation_ids: tuple[str, ...]
    ) -> RetainedExecutionItemWindow: ...

    def read_task_integrity_items(
        self, task_id: str, operation_ids: tuple[str, ...]
    ) -> RetainedIntegrityItemWindow: ...

    def read_task_execution_evidence(
        self, task_id: str, operation_ids: tuple[str, ...]
    ) -> ExecutionEvidenceWindow: ...


def _validate_task_observation(
    update: object,
    *,
    expected_session_id: str | None = None,
) -> None:
    if type(update) is SessionEventView:
        if (
            expected_session_id is not None
            and update.session_id != expected_session_id
        ):
            raise ValueError("session event belongs to another session")
        if type(update.sequence) is not int:
            raise TypeError("task event sequence must be an exact integer")
        if update.sequence < 1:
            raise ValueError("task event sequence must be positive")
    elif type(update) is SessionRecordView:
        validate_session_record_view(
            update,
            expected_session_id=expected_session_id,
        )
        expected_pause_support = _TASK_RECORD_PAUSE_SUPPORT.get(update.kind)
        if (
            expected_pause_support is None
            or update.supports_pause is not expected_pause_support
            or update.result is None
        ):
            raise ValueError("task record requires a supported terminal result")
    else:
        raise TypeError("task updates must be exact service view types")


def _require_opaque_id(value: object, label: str) -> None:
    if type(value) is not str or _OPAQUE_ID.fullmatch(value) is None:
        raise RuntimeError(f"{label} is invalid")


def _require_task_id(value: object) -> None:
    if type(value) is not str or _TASK_ID.fullmatch(value) is None:
        raise ValueError("task id is invalid")


__all__ = [
    "BulkTaskCloseItemView",
    "BulkTaskCloseView",
    "TASK_EFFECT_CAPACITY",
    "TaskCapacityError",
    "TaskCloseView",
    "TaskCloseSaveRefused",
    "TaskCloseRequestView",
    "TaskDeliveryFactory",
    "TaskDeliverySink",
    "TaskDeliveryUpdate",
    "TaskDetach",
    "SessionObservationSink",
    "TaskObservationSink",
    "TaskPredecessorView",
    "TaskIntentConflictError",
    "TaskLifecyclePort",
    "TaskListView",
    "TaskSessionReleaseView",
    "TaskShellDeliveryFactory",
    "TaskShellView",
    "TaskSlotReservedError",
    "TaskStartView",
    "TaskSummaryView",
    "TaskTerminalDelivery",
    "TaskUnavailableError",
]
