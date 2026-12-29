"""Exact production command policies and dependency-bound handlers."""

from __future__ import annotations

import os
import re
import sqlite3
import stat
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

from namisync.interfaces.database_guidance import SETTINGS_UNAVAILABLE, DesktopGuidance, desktop_history
from namisync.interfaces.ui_state import (
    APPEARANCE_VALUE_VERSION,
    MAX_JAVASCRIPT_SAFE_INTEGER,
    AppearanceValue,
    CosmeticDisposition,
    CosmeticReplaceResult,
    CosmeticSectionSnapshot,
    ThemeMode,
)
from namisync.interfaces.task_port import (
    TASK_EFFECT_CAPACITY,
    BulkTaskCloseItemView,
    BulkTaskCloseView,
    TaskCloseRequestView,
    TaskCloseView,
    TaskIntentConflictError,
    TaskListView,
    TaskPredecessorView,
    TaskSessionReleaseView,
    TaskShellView,
    TaskStartView,
    TaskSummaryView,
    TaskSetupDraftView,
    TaskSetupLocationView,
    TaskSetupSnapshotView,
)
from namisync.interfaces.web.readiness import (
    CommandPhase,
    ReadinessContext,
)
from namisync.interfaces.web.slots import SlotUnavailableError
from namisync.interfaces.web.volumes import VolumeQueries
from .shell_actions import ShellRows
from namisync.interfaces.service import (
    BulkControlView,
    CommandIdConflictError,
    ControlView,
    ExecutionAdmissionView,
    ExecutionSession,
    InventoryDetailsView,
    InventoryDispositionView,
    InventoryRowView,
    LocationResolutionView,
    LocationSession,
    PlanningRefusedError,
    PlanSession,
    PreservationSettingsView,
    ResultClassificationView,
    ScanWarningView,
    SelectionMutationView,
    SelectionOperationView,
    SelectionPreviewView,
    SemanticSettingsPatchView,
    SemanticSettingsView,
    SetupOptionsView,
    SessionEventView,
    SessionRecordView,
    ShutdownView,
    SyncPathInputError,
)
from namisync.workflows.models import (
    ExecutionDetails,
    HistoryEventPageView,
    HistoryEventView,
    HistoryItemPageView,
    HistoryItemView,
    HistoryLocationView,
    UnfinishedRunView,
    HistoryRunSummaryView,
    PlanOperationView,
    PlanReview,
    RefusalView,
)
from namisync.workflows.views import (
    IntegrityOutcomeView,
    OperationItemView,
    OperationResultView,
    PhaseResultView,
    RecordingIssueView,
    ReviewFactLimitView,
)
from namisync.workflows import (
    HISTORY_ACTIVITY_KINDS,
    is_database_damage,
    ShellPath,
    DatabaseAdmissionError,
    ExecutionRefusalView,
    ForgetRefused,
    ForgetResultView,
    ForgetReviewView,
    HistoryCursorError,
    HistoryNoteSaveView,
    HistoryRunPageView,
    LedgerLocationPageView,
    LiteralLocationChanged,
    LocationCountsView,
    PlanSortColumn,
    PurgeRefused,
    PurgeResultView,
    PurgeReviewView,
    RememberedLocationReplaced,
    SortDirection,
    is_history_activity_filter,
)
from namisync.workflows.runtime import MAX_KEEP_DAYS, PruneRefused, PruneResult, PruneReview
from namisync.workflows.views import SavedSettingsView, SettingsSaveView
from namisync.workflows.database_maintenance import (
    ROLES,
    DatabaseArchive,
    DatabaseLeftoverListing,
    DatabasePairBackup,
    DatabasePairCheck,
    DatabasePairRestore,
    RestoreReview,
)
from .plan_review import PLAN_FILTERS
from .storage_review import COLUMNS as STORAGE_COLUMNS
from .comparison_review import COLUMNS as COMPARISON_COLUMNS, FILTERS as COMPARISON_FILTERS
from .inventory_review import INVENTORY_FILTERS
from namisync.workflows.inventory import (
    LocationCandidate,
    LocationCandidateResult,
    LocationCandidateState,
    PresetLocationAdmission,
    RememberedLocations,
)
from namisync.workflows.presets import (
    MAX_PRESETS,
    PresetApplicationView,
    PresetChangeView,
    PresetProbeView,
    PresetsView,
    PresetView,
)


_OPAQUE_ID = re.compile(r"[0-9a-f]{32}")
_READINESS_CHALLENGE = re.compile(r"[0-9a-f]{32}")
_SLOT_ID = re.compile(r"slot-[0-9a-f]{32}")
_TASK_ID = re.compile(r"task-[0-9a-f]{32}")

# Each control_all_tasks action and the counts it may report; the others stay zero.
_BULK_CONTROL_COUNTS = {
    "pause": ("paused", "held", "already_pausing", "still_running"),
    "resume": ("resumed", "opening"),
    "cancel": ("canceling",),
}

SERVICE_PUBLIC_VIEW_DATACLASSES: frozenset[type[object]] = frozenset(
    {
        BulkControlView,
        ControlView,
        ExecutionAdmissionView,
        ExecutionSession,
        InventoryDetailsView,
        InventoryDispositionView,
        InventoryRowView,
        LocationResolutionView,
        LocationSession,
        PlanSession,
        PreservationSettingsView,
        ResultClassificationView,
        ScanWarningView,
        SelectionMutationView,
        SelectionOperationView,
        SelectionPreviewView,
        SemanticSettingsPatchView,
        SemanticSettingsView,
        SetupOptionsView,
        SessionEventView,
        SessionRecordView,
        ShutdownView,
    }
)
NESTED_PUBLIC_VIEW_DATACLASSES: frozenset[type[object]] = frozenset(
    {
        ExecutionDetails,
        HistoryEventPageView,
        HistoryEventView,
        HistoryItemPageView,
        HistoryItemView,
        HistoryLocationView,
        HistoryRunSummaryView,
        UnfinishedRunView,
        IntegrityOutcomeView,
        OperationItemView,
        OperationResultView,
        PhaseResultView,
        RecordingIssueView,
        ReviewFactLimitView,
        PlanOperationView,
        PlanReview,
        RefusalView,
        ExecutionRefusalView,
    }
)
ADAPTER_PUBLIC_VIEW_DATACLASSES: frozenset[type[object]] = frozenset(
    {
        BulkTaskCloseItemView,
        BulkTaskCloseView,
        TaskCloseRequestView,
        TaskCloseView,
        TaskSessionReleaseView,
        TaskShellView,
        TaskStartView,
        TaskPredecessorView,
        TaskSummaryView,
        TaskListView,
    }
)
PUBLIC_VIEW_DATACLASSES = (
    SERVICE_PUBLIC_VIEW_DATACLASSES
    | NESTED_PUBLIC_VIEW_DATACLASSES
    | ADAPTER_PUBLIC_VIEW_DATACLASSES
)
class CommandPayloadError(ValueError):
    """A command payload does not match its exact declared schema."""


class CommandAdmissionError(RuntimeError):
    """An admitted command lacks its exact composition-owned context."""


class PickerUnavailableError(RuntimeError):
    """The native picker did not return its documented result shape."""


class CommandConflictError(RuntimeError):
    """A receipted bridge command no longer matches its first intent."""


class FolderChoiceChangedError(SlotUnavailableError):
    """A live slot needs a new choice, even though the path still exists."""

    def __init__(self, purpose: str) -> None:
        super().__init__("the chosen folder changed")
        self.purpose = purpose


class FolderChoiceUnavailableError(SlotUnavailableError):
    """A plan start found exactly one folder choice, ``purpose``, unavailable."""

    def __init__(self, purpose: str) -> None:
        super().__init__("folder slot is unavailable", (purpose,))
        self.purpose = purpose


class CommandAccess(StrEnum):
    READ_ONLY = "read-only"
    MUTATING = "mutating"


class FieldRequirement(StrEnum):
    FORBIDDEN = "forbidden"
    REQUIRED = "required"


class CommandResponsePolicy(StrEnum):
    STARTUP_5_SECONDS = "startup-5-seconds"
    LOCAL_5_SECONDS = "local-5-seconds"
    INTERACTIVE = "interactive"
    FEEDBACK_ONLY = "feedback-only"
    MUTATION_OBSERVED = "mutation-observed"
    DRAIN_30_SECONDS = "drain-30-seconds"


class CommandRetry(StrEnum):
    NONE = "none"
    SAME_PAYLOAD_ONCE = "same-payload-once"


class CommandWork(StrEnum):
    DIRECT = "direct"
    ASYNC_SMALL = "async-small"


class FolderSlotAuthority(Protocol):
    """Consumer contract for the path-owning slot table added separately."""

    def store(
        self,
        candidate: LocationCandidate,
        *,
        purpose: str,
        display: str | None = None,
    ) -> tuple[str, str]: ...

    def resolve_pair(
        self, source_id: str, target_id: str
    ) -> tuple[LocationCandidate, LocationCandidate]: ...

    def resolve(self, slot_id: str, *, purpose: str) -> LocationCandidate: ...

    def store_continuation(self, candidate, result, *, purpose: str, admit) -> str: ...

    def resolve_continuation(
        self, slot_id: str, *, purpose: str, mount_index: int
    ): ...


class CommandService(Protocol):
    """Operations the desktop can request without task custody."""

    def read_setup_options(self) -> SetupOptionsView: ...

    def commit_setup_defaults(self, patch: SemanticSettingsPatchView) -> SetupOptionsView: ...

    def prepare_setup_options(self, value: SetupOptionsView) -> SetupOptionsView: ...

    def remembered_locations(self) -> RememberedLocations: ...

    def admit_location_candidate(self, candidate: LocationCandidate) -> LocationCandidateResult: ...

    def read_presets(self) -> PresetsView: ...

    def probe_presets(self) -> PresetProbeView: ...

    def save_sync_preset(
        self,
        name: str,
        source: LocationCandidate,
        target: LocationCandidate,
        options: SetupOptionsView,
    ) -> PresetChangeView: ...

    def save_inventory_preset(self, name: str, root: LocationCandidate) -> PresetChangeView: ...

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
        self, run_token: str, *, after_order: int, through_order: int | None,
        removed_item_count: int | None, limit: int,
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


class TaskAuthority(Protocol):
    def shell_paths(self, view, task_id, request_id, expected_revision, node_id) -> dict[str, ShellPath]: ...

    def create_task_shell(self, command_id: str) -> TaskShellView: ...

    def list_tasks(self) -> TaskListView: ...

    def read_task_setup(self, task_id: str) -> TaskSetupSnapshotView: ...

    def edit_task_setup(
        self, task_id: str,
    ) -> tuple[TaskSetupDraftView, tuple[TaskSetupLocationView, ...]]: ...

    def start_setup_plan(self, *args, **kwargs) -> TaskStartView: ...

    def start_setup_inventory(self, *args, **kwargs) -> TaskStartView: ...

    def start_plan_again(self, *args, **kwargs) -> TaskStartView: ...

    def start_replacement(self, *args, **kwargs) -> TaskStartView | ExecutionAdmissionView: ...

    def start_storage(self, *args, **kwargs) -> TaskStartView: ...

    def read_storage(self, *args, **kwargs) -> dict[str, object]: ...

    def start_comparison(self, *args, **kwargs) -> TaskStartView: ...

    def comparison_blocker(self, task_id: str, session_id: str) -> str | None: ...

    def read_comparison(self, *args, **kwargs) -> dict[str, object]: ...

    def review_adoption(self, task_id: str, request_id: str, node_id: str | None, review_id: str) -> dict[str, object]: ...

    def dismiss_adoption(self, task_id: str, request_id: str, review_id: str) -> dict[str, object]: ...

    def commit_adoption(self, task_id: str, request_id: str, token: str, direction: str) -> dict[str, object]: ...

    def open_plan_view(self, *args, **kwargs) -> dict[str, object]: ...

    def open_inventory_view(self, *args, **kwargs) -> dict[str, object]: ...

    def refresh_inventory(self, *args, **kwargs) -> TaskStartView: ...

    def change_inventory_visibility(self, *args, **kwargs) -> dict[str, object]: ...

    def update_inventory_view(self, *args, **kwargs) -> dict[str, object]: ...

    def set_inventory_selection(self, *args, **kwargs) -> dict[str, object]: ...

    def mutate_inventory_highlight(self, *args, **kwargs) -> dict[str, object]: ...

    def set_inventory_highlighted_selection(self, *args, **kwargs) -> dict[str, object]: ...

    def get_inventory_window(self, *args, **kwargs) -> dict[str, object]: ...

    def get_inventory_detail(self, *args, **kwargs) -> dict[str, object]: ...

    def get_inventory_anchor(self, *args, **kwargs) -> dict[str, object]: ...

    def update_plan_view(self, *args, **kwargs) -> dict[str, object]: ...

    def get_plan_window(self, *args, **kwargs) -> dict[str, object]: ...
    def get_plan_detail(self, *args, **kwargs) -> dict[str, object]: ...

    def get_execution_detail(self, *args, **kwargs) -> dict[str, object]: ...

    def get_plan_anchor(self, *args, **kwargs) -> dict[str, object]: ...
    def reveal_plan_move(self, *args, **kwargs) -> dict[str, object]: ...

    def get_plan_operation_anchor(self, *args, **kwargs) -> dict[str, object]: ...

    def mutate_plan_selection(self, *args, **kwargs) -> dict[str, object]: ...

    def mutate_plan_scope(self, *args, **kwargs) -> dict[str, object]: ...

    def mutate_plan_highlight(self, *args, **kwargs) -> dict[str, object]: ...

    def mutate_plan_highlighted_selection(self, *args, **kwargs) -> dict[str, object]: ...

    def start_execution(self, *args, **kwargs) -> object: ...

    def control_execution(self, *args, **kwargs) -> object | None: ...
    def control_integrity(self, *args, **kwargs) -> object | None: ...
    def cancel_task_session(self, task_id: str, session_id: str) -> object | None: ...
    def open_saved_task(self, task_id: str, session_id: str) -> None: ...
    def control_all_tasks(self, action: str) -> object: ...
    def start_inventory_integrity(self, *args, **kwargs) -> object: ...

    def replay_start(
        self,
        command_id: str,
        wire_intent: tuple[object, ...],
    ) -> TaskStartView | None: ...

    def read_task_snapshot(
        self, task_id: str, session_id: str, *, after_revision: int | None,
    ) -> dict[str, object]: ...

    def release_terminal_session(
        self, task_id: str, session_id: str, terminal_revision: int,
    ) -> TaskSessionReleaseView: ...

    def request_task_close(
        self,
        task_id: str,
        session_id: str | None,
    ) -> TaskCloseRequestView: ...

    def close_tasks(
        self, proposed: tuple[tuple[str, str | None], ...],
    ) -> BulkTaskCloseView: ...


class CosmeticStateAuthority(Protocol):
    """Exact interface-owned state surface exposed through the bridge."""

    def read_section(
        self,
        section: str,
        value_version: int,
    ) -> CosmeticSectionSnapshot: ...

    def replace_section(
        self,
        section: str,
        value_version: int,
        expected_revision: int,
        value: AppearanceValue,
    ) -> CosmeticReplaceResult: ...


PayloadValidator = Callable[[object], object]
CommandHandler = Callable[[object], object]
FolderPicker = Callable[[], list[str] | tuple[str, ...] | None]


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """One immutable command row; the mapping key is its wire name."""

    validate_payload: PayloadValidator
    handler: CommandHandler
    access: CommandAccess
    command_id: FieldRequirement
    revision: FieldRequirement
    response_policy: CommandResponsePolicy
    retry: CommandRetry
    phase: CommandPhase = CommandPhase.OPEN
    work: CommandWork = CommandWork.DIRECT

    def invoke(
        self,
        payload: object,
        *,
        context: object,
    ) -> object:
        invocation = self.prepare_for_bridge(payload, context=context)
        return self.invoke_prepared_for_bridge(invocation)

    def prepare_for_bridge(
        self,
        payload: object,
        *,
        context: object,
    ) -> object:
        """Validate one admitted payload before selecting its work owner."""

        if (
            type(context) is not ReadinessContext
            or context.phase is not self.phase
        ):
            raise CommandAdmissionError(
                "command requires its exact admitted readiness context"
            )
        validated = self.validate_payload(payload)
        if self.phase is CommandPhase.BOOTSTRAP:
            return _BootstrapCommandInvocation(validated, context.generation)
        return validated

    def invoke_prepared_for_bridge(self, invocation: object) -> object:
        """Invoke an exact payload already validated at bridge admission."""

        return self.handler(invocation)


@dataclass(frozen=True, slots=True)
class _BootstrapCommandInvocation:
    payload: object
    generation: int


@dataclass(frozen=True, slots=True)
class _ReadinessEchoPayload:
    challenge: str


@dataclass(frozen=True, slots=True)
class _PickFolderPayload:
    purpose: str
    drop_id: str | None


@dataclass(frozen=True, slots=True)
class _StartPlanPayload:
    task_id: str
    command_id: str
    source_id: str
    target_id: str
    options: SetupOptionsView


@dataclass(frozen=True, slots=True)
class _ReadSetupPayload:
    task_id: str | None


@dataclass(frozen=True, slots=True)
class _EditSetupPayload:
    task_id: str


@dataclass(frozen=True, slots=True)
class _PrepareSetupPayload:
    options: SetupOptionsView


@dataclass(frozen=True, slots=True)
class _AdmitLocationPayload:
    purpose: str
    candidate: LocationCandidate | None
    continuation_id: str | None = None
    mount_index: int | None = None


@dataclass(frozen=True, slots=True)
class _StartStoragePayload:
    task_id: str
    session_id: str | None
    command_id: str
    path: str


@dataclass(frozen=True, slots=True)
class _StartComparisonPayload:
    task_id: str
    session_id: str | None
    command_id: str
    a: str
    b: str
    record: bool


@dataclass(frozen=True, slots=True)
class _StartInventoryPayload:
    task_id: str
    command_id: str
    root_id: str


@dataclass(frozen=True, slots=True)
class _PlanAgainPayload:
    task_id: str
    command_id: str
    source_mount: str | None
    target_mount: str | None


@dataclass(frozen=True, slots=True)
class _ReplaceTaskPayload:
    """``folder_ids`` is None for Retry, source and target for a Sync draft,
    the root for an Inventory draft; only a Sync draft has options."""

    task_id: str
    session_id: str
    command_id: str
    folder_ids: tuple[str, ...] | None
    options: SetupOptionsView | None
    accept_loss: bool


@dataclass(frozen=True, slots=True)
class _OpenPlanViewPayload:
    task_id: str


@dataclass(frozen=True, slots=True)
class _UpdatePlanViewPayload:
    task_id: str
    expected_revision: int
    search_query: str
    filters: frozenset[str]
    sort_column: PlanSortColumn
    sort_direction: SortDirection
    collapse_node_id: str | None
    collapsed: bool | None


@dataclass(frozen=True, slots=True)
class _PlanWindowPayload:
    task_id: str
    expected_revision: int
    offset: int
    limit: int


@dataclass(frozen=True, slots=True)
class _InventoryWindowPayload:
    task_id: str
    expected_revision: int
    offset: int
    limit: int
    anchor_node_id: str | None


@dataclass(frozen=True, slots=True)
class _InventoryDetailPayload:
    task_id: str
    expected_revision: int
    node_id: str


@dataclass(frozen=True, slots=True)
class _PlanDetailPayload:
    task_id: str
    expected_revision: int
    node_id: str


@dataclass(frozen=True, slots=True)
class _InventorySelectionPayload:
    task_id: str
    request_id: str
    expected_revision: int
    node_id: str | None
    selected: bool


@dataclass(frozen=True, slots=True)
class _InventoryHighlightedSelectionPayload:
    task_id: str
    request_id: str
    expected_revision: int
    expected_highlight_revision: int
    selected: bool


@dataclass(frozen=True, slots=True)
class _InventoryRefreshPayload:
    task_id: str
    request_id: str
    command_id: str
    expected_revision: int
    node_id: str | None


@dataclass(frozen=True, slots=True)
class _ExecutionDetailPayload:
    task_id: str
    operation_id: str
    expected_execution_revision: int


@dataclass(frozen=True, slots=True)
class _InventoryAnchorPayload:
    task_id: str
    session_id: str
    expected_revision: int
    item_id: str


@dataclass(frozen=True, slots=True)
class _PlanAnchorPayload:
    task_id: str
    expected_revision: int
    node_id: str


@dataclass(frozen=True, slots=True)
class _PlanOperationAnchorPayload:
    task_id: str
    session_id: str
    expected_revision: int
    operation_id: str


@dataclass(frozen=True, slots=True)
class _MutatePlanSelectionPayload:
    task_id: str
    command_id: str
    expected_selection_revision: int
    expected_view_revision: int
    node_id: str
    selected: bool


@dataclass(frozen=True, slots=True)
class _MutatePlanScopePayload:
    task_id: str
    command_id: str
    expected_view_revision: int
    expected_selection_revision: int
    selected: bool


@dataclass(frozen=True, slots=True)
class _MutatePlanHighlightPayload:
    task_id: str
    expected_view_revision: int
    expected_highlight_revision: int
    gesture: str
    node_id: str | None


@dataclass(frozen=True, slots=True)
class _MutatePlanHighlightedSelectionPayload:
    task_id: str
    command_id: str
    expected_view_revision: int
    expected_highlight_revision: int
    expected_selection_revision: int
    selected: bool


@dataclass(frozen=True, slots=True)
class _StartExecutionPayload:
    task_id: str
    request_id: str
    command_id: str
    expected_revision: int
    destructive_acknowledged: bool


@dataclass(frozen=True, slots=True)
class _StartInventoryIntegrityPayload:
    task_id: str
    request_id: str
    command_id: str
    expected_revision: int
    mode: str
    accept_current_evidence: bool
    scope: str


@dataclass(frozen=True, slots=True)
class _ControlExecutionPayload:
    task_id: str
    session_id: str
    action: str


@dataclass(frozen=True, slots=True)
class _CancelTaskSessionPayload:
    task_id: str
    session_id: str


@dataclass(frozen=True, slots=True)
class _ControlAllTasksPayload:
    action: str


@dataclass(frozen=True, slots=True)
class _CreateTaskPayload:
    command_id: str


@dataclass(frozen=True, slots=True)
class _ReadTaskSnapshotPayload:
    task_id: str
    session_id: str
    after_revision: int | None


@dataclass(frozen=True, slots=True)
class _CloseTaskPayload:
    task_id: str
    session_id: str | None


@dataclass(frozen=True, slots=True)
class _CloseTasksPayload:
    tasks: tuple[tuple[str, str | None], ...]


@dataclass(frozen=True, slots=True)
class _ReleaseTerminalSessionPayload:
    task_id: str
    session_id: str
    terminal_revision: int


@dataclass(frozen=True, slots=True)
class _ReadCosmeticSectionPayload:
    section: str
    value_version: int
    applied_presentation_revision: int | None


@dataclass(frozen=True, slots=True)
class _ReplaceCosmeticSectionPayload:
    section: str
    value_version: int
    expected_revision: int
    theme: ThemeMode


@dataclass(frozen=True, slots=True)
class _PresetNamePayload:
    name: str


@dataclass(frozen=True, slots=True)
class _RenamePresetPayload:
    name: str
    new_name: str


@dataclass(frozen=True, slots=True)
class _ReorderPresetsPayload:
    kind: str
    names: tuple[str, ...]
    from_index: int
    to_index: int


@dataclass(frozen=True, slots=True)
class _SavePresetPayload:
    name: str
    kind: str
    source_id: str | None = None
    target_id: str | None = None
    root_id: str | None = None
    options: SetupOptionsView | None = None


@dataclass(frozen=True, slots=True)
class _ListHistoryRunsPayload:
    activity_kind: str | tuple[str, ...] | None
    since: datetime | None
    until: datetime | None
    after: str | None


@dataclass(frozen=True, slots=True)
class _ReadHistoryRunPayload:
    run_token: str


@dataclass(frozen=True, slots=True)
class _ReadHistoryItemsPayload:
    run_token: str
    after_order: int
    through_order: int | None
    removed_item_count: int | None


@dataclass(frozen=True, slots=True)
class _SaveHistoryNotePayload:
    run_token: str
    expected_note: str | None
    note: str | None


@dataclass(frozen=True, slots=True)
class _ListLocationsPayload:
    after: int | None
    query: str
    ledger_instance: str | None


@dataclass(frozen=True, slots=True)
class _LocationCountsPayload:
    location_id: int
    ledger_instance: str


@dataclass(frozen=True, slots=True)
class _LocationPayload:
    location_id: int


@dataclass(frozen=True, slots=True)
class _LocationCommitPayload:
    location_id: int
    token: str


@dataclass(frozen=True, slots=True)
class _DeleteFilePayload:
    role: str
    token: str


@dataclass(frozen=True, slots=True)
class _RestorePayload:
    role: str
    backup: str


def production_command_specs(
    *,
    picker: FolderPicker,
    slots: FolderSlotAuthority,
    registry: TaskAuthority,
    service: CommandService,
    cosmetics: CosmeticStateAuthority,
    shell_ready: Callable[[int], None],
    readiness_echo: Callable[[int, str], bool],
    appearance_acknowledged: Callable[[int], None] | None = None,
    shell_action: Callable[[str, str], bool] | None = None,
    take_drop: Callable[[str], str | None] | None = None,
) -> Mapping[str, CommandSpec]:
    """Bind the exact production rows to process-local dependencies."""

    if not callable(picker):
        raise TypeError("picker must be callable")
    if not callable(shell_ready):
        raise TypeError("shell readiness callback must be callable")
    if not callable(readiness_echo):
        raise TypeError("readiness echo callback must be callable")
    if appearance_acknowledged is not None and not callable(
        appearance_acknowledged
    ):
        raise TypeError("appearance acknowledgment callback must be callable")

    def acknowledge_shell(invocation: object) -> object:
        if (
            type(invocation) is not _BootstrapCommandInvocation
            or invocation.payload is not None
        ):
            raise TypeError("shell_ready received an unvalidated payload")
        shell_ready(invocation.generation)
        return {"acknowledged": True}

    def acknowledge_readiness_echo(invocation: object) -> object:
        if (
            type(invocation) is not _BootstrapCommandInvocation
            or type(invocation.payload) is not _ReadinessEchoPayload
        ):
            raise TypeError("readiness_echo received an unvalidated payload")
        acknowledged = readiness_echo(
            invocation.generation,
            invocation.payload.challenge,
        )
        if type(acknowledged) is not bool:
            raise TypeError("readiness echo callback returned invalid data")
        return {"acknowledged": acknowledged}

    shell_rows = ShellRows()
    volumes = VolumeQueries(shell_rows)

    def pick_folder(payload: object) -> object:
        if not isinstance(payload, _PickFolderPayload):
            raise TypeError("pick_folder received an unvalidated payload")
        if payload.drop_id is not None:
            path = take_drop(payload.drop_id) if take_drop is not None else None
            if path is None:
                return None
            # WebView2 reports files and folders alike. Check on the command
            # worker, never in the UI thread's native message callback.
            try:
                if not stat.S_ISDIR(os.stat(path).st_mode):
                    return False
            except OSError:
                return None
            selected = (path,)
        else:
            try:
                selected = picker()
            except BaseException as error:
                raise PickerUnavailableError(
                    "native folder picker could not open"
                ) from error
        if selected is None:
            return None
        if (
            type(selected) not in {list, tuple}
            or len(selected) != 1
            or type(selected[0]) is not str
            or not selected[0]
        ):
            raise PickerUnavailableError("native folder picker returned invalid data")
        try:
            selected[0].encode("utf-8")
        except UnicodeEncodeError as error:
            raise PickerUnavailableError(
                "native folder picker returned invalid data"
            ) from error
        if payload.purpose == "browse":
            path = selected[0]
            if "\0" in path or len(path.encode("utf-16-le")) > 32767 * 2:
                raise PickerUnavailableError("native folder picker returned invalid data")
            return path
        return _admit_location_choice(
            payload.purpose,
            LocationCandidate.literal(selected[0]),
            service,
            slots, shell_rows,
            allow_continuation=True,
        )

    def admit_location(payload: object) -> object:
        if type(payload) is not _AdmitLocationPayload:
            raise TypeError("admit_location received an unvalidated payload")
        if payload.candidate is not None:
            return _admit_location_choice(
                payload.purpose, payload.candidate, service, slots, shell_rows
            )
        assert payload.continuation_id is not None
        assert payload.mount_index is not None
        candidate, binding, candidates, selected_mount = slots.resolve_continuation(
            payload.continuation_id,
            purpose=payload.purpose,
            mount_index=payload.mount_index,
        )
        if candidate.path is not None:
            selected = LocationCandidate.literal(
                candidate.path, selected_mount=selected_mount
            )
        else:
            assert candidate.location_id is not None
            selected = LocationCandidate.remembered(
                candidate.location_id, selected_mount=selected_mount,
                ledger_instance=candidate.ledger_instance,
            )
        fresh = _admit_candidate(service, selected)
        if type(fresh) is not LocationCandidateResult:
            raise RuntimeError("location service returned invalid data")
        changed = (
            fresh.binding is None
            or fresh.binding.volume_id != binding.volume_id
            or fresh.binding.volume_relative_path != binding.volume_relative_path
            or fresh.binding.location_id != binding.location_id
            or fresh.candidates != candidates
        )
        if fresh.state is LocationCandidateState.AMBIGUOUS and changed:
            return _changed_location_choice(payload.purpose, fresh)
        if fresh.state is not LocationCandidateState.RESOLVED:
            return _location_choice_wire(
                payload.purpose,
                fresh,
                None,
                None,
                fresh.root_path,
                None if fresh.binding is None else fresh.binding.location_id,
            )
        if (
            changed
            or fresh.binding.selected_mount != selected_mount
        ):
            return _changed_location_choice(payload.purpose, fresh)
        return _admit_location_choice(
            payload.purpose, selected, service, slots, shell_rows, admitted=fresh
        )

    def probe_recent_pairs(payload: object) -> object:
        if payload is not None:
            raise TypeError("probe_recent_pairs received an unvalidated payload")
        recents = service.remembered_locations()
        if type(recents) is not RememberedLocations:
            raise RuntimeError("location service returned invalid recents")
        states: dict[int, str] = {}
        pairs: list[dict[str, object]] = []
        for pair in recents.pairs:
            for location in (pair.source, pair.target):
                if location.location_id in states:
                    continue
                result = _admit_candidate(service, LocationCandidate.remembered(
                    location.location_id, ledger_instance=recents.ledger_instance,
                ))
                if type(result) is not LocationCandidateResult:
                    raise RuntimeError("location service returned invalid data")
                states[location.location_id] = result.state.value
            pairs.append(
                {
                    "mapping_id": str(pair.mapping_id),
                    "source_id": str(pair.source.location_id),
                    "target_id": str(pair.target.location_id),
                    "source_state": states[pair.source.location_id],
                    "target_state": states[pair.target.location_id],
                }
            )
        return {"ledger_instance": recents.ledger_instance, "pairs": pairs}

    def prepare_setup(payload: object) -> object:
        if type(payload) is not _PrepareSetupPayload:
            raise TypeError("prepare_setup received an unvalidated payload")
        try:
            result = service.prepare_setup_options(payload.options)
        except (TypeError, ValueError) as error:
            raise PlanningRefusedError("Setup options were refused") from error
        return _setup_options_to_wire(result)

    def read_setup(payload: object) -> object:
        if type(payload) is not _ReadSetupPayload:
            raise TypeError("read_setup received an unvalidated payload")
        if payload.task_id is None:
            snapshot = TaskSetupSnapshotView(
                "default",
                None,
                None,
                None,
                None,
                service.read_setup_options(),
            )
            return {
                "task_id": None,
                "snapshot": _setup_snapshot_to_wire(snapshot),
                "recents": _remembered_locations_to_wire(
                    service.remembered_locations(), shell_rows
                ),
            }
        return {
            "task_id": payload.task_id,
            "snapshot": _setup_snapshot_to_wire(
                registry.read_task_setup(payload.task_id)
            ),
            "recents": None,
        }

    def read_setup_defaults(payload: object) -> object:
        if payload is not None:
            raise TypeError("read_setup_defaults received an unvalidated payload")
        return _setup_options_to_wire(service.read_setup_options())

    def commit_setup_defaults(payload: object) -> object:
        if type(payload) is not SemanticSettingsPatchView:
            raise TypeError("commit_setup_defaults received an unvalidated payload")
        return _setup_options_to_wire(service.commit_setup_defaults(payload))

    def read_presets(payload: object) -> object:
        if payload is not None:
            raise TypeError("read_presets received an unvalidated payload")
        return _presets_to_wire(service.read_presets(), shell_rows)

    def probe_presets(payload: object) -> object:
        if payload is not None:
            raise TypeError("probe_presets received an unvalidated payload")
        return _preset_probe_to_wire(service.probe_presets())

    def save_preset(payload: object) -> object:
        if type(payload) is not _SavePresetPayload:
            raise TypeError("save_preset received an unvalidated payload")
        # A forged, expired or wrong-purpose slot raises SlotUnavailableError
        # here, before anything is admitted or written.
        if payload.kind == "sync":
            assert payload.source_id is not None and payload.target_id is not None
            assert payload.options is not None
            source, target = slots.resolve_pair(payload.source_id, payload.target_id)
            with _lapsed_choices(source=source, target=target):
                result = service.save_sync_preset(
                    payload.name, source, target, payload.options,
                )
        else:
            assert payload.root_id is not None
            root = slots.resolve(payload.root_id, purpose="inventory")
            with _lapsed_choices(inventory=root):
                result = service.save_inventory_preset(payload.name, root)
        return _preset_change_to_wire(result)

    def rename_preset(payload: object) -> object:
        if type(payload) is not _RenamePresetPayload:
            raise TypeError("rename_preset received an unvalidated payload")
        return _preset_change_to_wire(
            service.rename_preset(payload.name, payload.new_name)
        )

    def delete_preset(payload: object) -> object:
        if type(payload) is not _PresetNamePayload:
            raise TypeError("delete_preset received an unvalidated payload")
        return _preset_change_to_wire(service.delete_preset(payload.name))

    def reorder_presets(payload: object) -> object:
        if type(payload) is not _ReorderPresetsPayload:
            raise TypeError("reorder_presets received an unvalidated payload")
        return _preset_change_to_wire(service.reorder_presets(
            payload.kind, payload.names, payload.from_index, payload.to_index,
        ))

    def recover_presets(payload: object) -> object:
        if payload is not None:
            raise TypeError("recover_presets received an unvalidated payload")
        return _preset_change_to_wire(service.recover_presets())

    def saved_choice(
        purpose: str, admission: PresetLocationAdmission | None, shown: str | None = None,
    ):
        """A saved folder's fresh admission; ``shown`` names one not found."""

        if admission is None:
            return None
        if type(admission) is not PresetLocationAdmission:
            raise RuntimeError("saved folder admission is invalid")
        admission.__post_init__()
        fresh = admission.result
        if fresh is not None:
            # The fresh admission, whose state the view guarantees is the
            # admission's own: only a resolved one, which names the saved
            # volume, becomes a folder slot, and never a continuation.
            wire = _admit_location_choice(
                purpose, fresh.candidate, service, slots, shell_rows, admitted=fresh,
            )
            return wire if wire["display"] is not None else {**wire, "display": shown}
        return {
            "purpose": purpose,
            "state": admission.state.value,
            "choice_id": None,
            "continuation_id": None,
            "display": shown,
            "location_id": None,
            "candidates": list(admission.candidates),
            "detail": admission.detail,
        }

    def edit_setup(payload: object) -> object:
        if type(payload) is not _EditSetupPayload:
            raise TypeError("edit_setup received an unvalidated payload")
        draft, folders = registry.edit_task_setup(payload.task_id)
        if type(draft) is not TaskSetupDraftView:
            raise RuntimeError("task authority returned invalid Setup draft")
        draft.__post_init__()
        shown = [folder.display for folder in folders]
        plan = draft.task_kind == "sync-plan"
        return {
            "task_id": payload.task_id,
            "task_kind": draft.task_kind,
            "source": saved_choice("source", draft.source, shown[0]),
            "target": saved_choice("target", draft.target, shown[-1]),
            "root": saved_choice("inventory", draft.root, shown[0]),
            "options": _setup_options_to_wire(draft.options) if plan else None,
        }

    def apply_preset(payload: object) -> object:
        if type(payload) is not _PresetNamePayload:
            raise TypeError("apply_preset received an unvalidated payload")
        result = service.apply_preset(payload.name)
        if type(result) is not PresetApplicationView:
            raise RuntimeError("presets service returned invalid data")
        result.__post_init__()
        return {
            "disposition": result.disposition,
            "reason": result.reason,
            "preset": (
                None if result.preset is None else _preset_summary_to_wire(result.preset)
            ),
            "source": saved_choice("source", result.source),
            "target": saved_choice("target", result.target),
            "root": saved_choice("inventory", result.root),
            "options": (
                None if result.options is None else _setup_options_to_wire(result.options)
            ),
        }

    # History reads (M2-B6). Each answers what History holds now, in band;
    # only an unexpected failure becomes internal_error.

    def list_history_runs(payload: object) -> object:
        if type(payload) is not _ListHistoryRunsPayload:
            raise TypeError("list_history_runs received an unvalidated payload")

        def read() -> tuple[str, object]:
            try:
                page = service.list_history_page(
                    _HISTORY_RUN_PAGE_SIZE,
                    activity_kind=payload.activity_kind,
                    since=payload.since,
                    until=payload.until,
                    after=payload.after,
                )
            except HistoryCursorError:
                # Well formed at ingress, yet no place in the run list.
                return "cursor-invalid", None
            if type(page) is not HistoryRunPageView:
                raise RuntimeError("history service returned invalid data")
            # A History never made is an empty first page, as in the runtime.
            return "listed", {"runs": page.runs, "next_cursor": page.next_cursor}

        return _read_database(read, "page")

    def read_history_run(payload: object) -> object:
        if type(payload) is not _ReadHistoryRunPayload:
            raise TypeError("read_history_run received an unvalidated payload")

        def read() -> tuple[str, object]:
            try:
                run = service.get_history_summary(payload.run_token)
            except KeyError:
                return "unknown-run", None
            if type(run) is not HistoryRunSummaryView:
                raise RuntimeError("history service returned invalid data")
            return "found", run

        return _read_database(read, "run")

    def read_history_items(payload: object) -> object:
        if type(payload) is not _ReadHistoryItemsPayload:
            raise TypeError("read_history_items received an unvalidated payload")
        held = payload.through_order
        removed = payload.removed_item_count

        def read() -> tuple[str, object]:
            try:
                page = service.get_history_items(
                    payload.run_token,
                    after_order=payload.after_order,
                    through_order=held,
                    removed_item_count=removed,
                    limit=_HISTORY_ITEM_PAGE_SIZE,
                )
            except KeyError:
                # A traversal holding a watermark saw this run; now it is gone.
                return ("unknown-run" if held is None else "run-changed"), None
            except ValueError:
                # Ingress bounds every argument, so the reader refuses only a
                # held watermark past what History now holds, or one from
                # before a prune or restore renumbered the items. Confirm that,
                # with the one-item page that captures today's counts, before
                # ending the traversal on it.
                if held is not None:
                    try:
                        now = service.get_history_items(
                            payload.run_token, after_order=0, through_order=None,
                            removed_item_count=None, limit=1,
                        )
                    except KeyError:
                        return "run-changed", None
                    if type(now) is HistoryItemPageView and (
                        now.through_order < held or now.removed_item_count != removed
                    ):
                        return "run-changed", None
                raise
            if type(page) is not HistoryItemPageView:
                raise RuntimeError("history service returned invalid data")
            return "listed", {
                "run_token": page.run_token, "through_order": page.through_order,
                "removed_item_count": page.removed_item_count, "next_after_order": page.next_after_order,
                "has_more": page.has_more,
                "items": [{"item_order": entry.item_order, "event_seq": entry.event_seq, "item": entry.item,
                           "shell_id": shell_rows.remember({"item": ShellPath(entry.item.path, None)})}
                          for entry in page.items],
            }

        return _read_database(read, "page")

    # A run's note (M2-B11). What the save did or why it did nothing is
    # answered in band; any other failure is internal_error, and the page says
    # the save could not be confirmed.

    def save_history_note(payload: object) -> object:
        if type(payload) is not _SaveHistoryNotePayload:
            raise TypeError("save_history_note received an unvalidated payload")
        saved = service.save_history_note(
            payload.run_token, payload.expected_note, payload.note,
        )
        if type(saved) is not HistoryNoteSaveView:
            raise RuntimeError("history service returned invalid data")
        return {
            "state": saved.state, "note": saved.note, "reason": saved.reason,
            "direction": _history_direction(
                saved.remedy, saved.reason in ("history-in-use", "history-unavailable"),
            ),
        }

    # The Data page (M2-B3a). Reads answer what the ledger holds now, in band,
    # as History's do; a forget or purge answers what it did or why it deleted
    # nothing. Any other failure of one is internal_error: the delete may have
    # committed, and the page says to look again.

    def list_locations(payload: object) -> object:
        if type(payload) is not _ListLocationsPayload:
            raise TypeError("list_locations received an unvalidated payload")

        def read() -> tuple[str, object]:
            instance = payload.ledger_instance or service.read_ledger_instance()
            page = service.list_locations(after=payload.after, query=payload.query)
            try:
                service.require_ledger_instance(instance)
            except RememberedLocationReplaced:
                return "replaced", None
            if type(page) is not LedgerLocationPageView:
                raise RuntimeError("ledger service returned invalid data")
            shown = page.locations[:_LOCATION_PAGE_SIZE]
            more = len(page.locations) > len(shown) or page.next_after is not None
            return "listed", {
                "ledger_instance": instance,
                "locations": [
                    {
                        "location_id": str(location.location_id),
                        "text": location.location_text,
                        "shell_id": shell_rows.remember({"item": ShellPath(
                            location.recorded_root or location.volume_relative_path,
                            location.volume_id, location.mount_hint,
                        )}),
                        "volume_label": location.volume_label,
                        "volume_serial": location.volume_id.serial,
                        "last_recorded_at": location.last_seen_at,
                    }
                    for location in shown
                ],
                "next_after": str(shown[-1].location_id) if more else None,
            }

        return _read_database(read, "page", ledger=True)

    def read_location_counts(payload: object) -> object:
        if type(payload) is not _LocationCountsPayload:
            raise TypeError("read_location_counts received an unvalidated payload")

        def read() -> tuple[str, object]:
            counts = service.read_location_counts(payload.location_id)
            try:
                service.require_ledger_instance(payload.ledger_instance)
            except RememberedLocationReplaced:
                return "replaced", None
            if counts is None:
                return "gone", None
            if type(counts) is not LocationCountsView:
                raise RuntimeError("ledger service returned invalid data")
            return "counted", {
                "rows": counts.total,
                "verified": counts.verified,
                "unverified": counts.unverified,
                "modified": counts.modified,
                "mismatched": counts.mismatched,
                "missing": counts.missing,
                "acknowledged": counts.acknowledged,
                "mappings": counts.mappings,
            }

        return _read_database(read, "counts", ledger=True)

    def read_prune_days(payload: object) -> object:
        if payload is not None:
            raise TypeError("read_prune_days received an unvalidated payload")
        try:
            return _saved_days(service.read_settings())
        except ValueError as error:
            return _prune_refusal(error)

    def read_prune_status(payload: object) -> object:
        if payload is not None:
            raise TypeError("read_prune_status received an unvalidated payload")
        try:
            enabled = service.read_settings().auto_prune
        except ValueError as error:
            return _prune_refusal(error)
        running, failure, last = service.prune_status()
        if type(enabled) is not bool or type(running) is not bool:
            raise RuntimeError("invalid pruning status")
        return {
            "auto_prune": enabled, "running": running,
            "stopped": (None if failure is None else "write-failed" if failure.reason == "write-failed"
                        else _prune_refusal(failure)),
            "last": None if last is None else {"day": last[0].isoformat(), "items": _prune_count(last[1])},
        }

    def save_prune_days(payload: object) -> object:
        if type(payload) is not _PruneDay:
            raise TypeError("save_prune_days received an unvalidated payload")
        try:
            if payload.key == "auto_prune":
                return _saved_days(service.disable_auto_prune())
            saved = service.save_changed_settings(SemanticSettingsPatchView(), **{payload.key: payload.days})
        except ValueError as error:
            if type(error) is ValueError:  # The other limit can change under the settings lock.
                return {"state": "conflict", "days": _saved_days(service.read_settings())}
            return _prune_refusal(error)
        if type(saved) is not SettingsSaveView:
            raise RuntimeError("invalid settings result")
        days = _saved_days(saved.after)
        if days[payload.key] != payload.days:
            raise RuntimeError("invalid settings result")
        return days

    def review_prune(payload: object) -> object:
        if type(payload) is not _PruneDays:
            raise TypeError("review_prune received an unvalidated payload")
        try:
            if _saved_days(service.read_settings()) != asdict(payload):
                return _prune_refusal(PruneRefused("changed", "Settings changed."))
            review = service.review_prune(
                all_details_days=payload.all_details_days, changes_days=payload.changes_days,
            )
        except Exception as error:
            return _prune_refusal(error)
        if (type(review) is not PruneReview or type(review.token) is not str
                or not _OPAQUE_ID.fullmatch(review.token)):
            raise RuntimeError("invalid prune review")
        a, b = review.all_details_before, review.changes_before
        if a.tzinfo is None or b.tzinfo is None or b > a:
            raise RuntimeError("invalid prune dates")
        return {"state": "reviewed", "review": {
            **_prune_counts(review), "token": review.token,
            "all_details_before": a.astimezone().date().isoformat(),
            "changes_before": b.astimezone().date().isoformat(),
            "reclaimable_bytes": _prune_count(review.reclaimable_bytes),
        }}

    def commit_prune(payload: object) -> object:
        if type(payload) is not _CommitPrune:
            raise TypeError("commit_prune received an unvalidated payload")
        try:
            result = service.commit_prune(payload.token, enable=payload.enable)
        except PruneRefused as error:
            return _prune_refusal(error)
        if (type(result) is not PruneResult or result.check not in ("pruned", "failed", "interrupted")
                or type(result.compacted) is not bool):
            raise RuntimeError("invalid prune result")
        record = result.history
        history = None if record is None else record.state
        if record is not None and history not in ("recorded", "partial", "not-recorded"):
            raise RuntimeError("invalid prune recording")
        removed = bool(result.stage_one.runs or result.stage_two.runs)
        if (record is not None and not removed or removed and record is None and result.check != "interrupted"):
            raise RuntimeError("invalid prune recording")
        compact_failed = result.check == "pruned" and result.error is not None
        if result.compacted and compact_failed:
            raise RuntimeError("invalid compaction result")
        if result.check == "pruned" and removed and not (result.compacted or compact_failed):
            raise RuntimeError("invalid compaction result")
        return {
            "state": "done" if result.check == "pruned" else "stopped",
            **({"enabled": result.enabled, "settings_failed": result.settings_failed} if payload.enable is not None else {}),
            **_prune_counts(result), "compacted": result.compacted,
            "compact_failed": compact_failed,
            "history": history, "direction": _history_direction(
                record.remedy if record else None, history in ("partial", "not-recorded"),
            ),
        }

    def review_purge(payload: object) -> object:
        if type(payload) is not _LocationPayload:
            raise TypeError("review_purge received an unvalidated payload")

        def read() -> tuple[str, object]:
            review = service.review_purge(payload.location_id)
            if review is None:
                return "gone", None
            if type(review) is not PurgeReviewView:
                raise RuntimeError("ledger service returned invalid data")
            return "reviewed", {
                "text": review.location_text,
                "rows": review.rows,
                "correspondence_pairs": review.correspondence_pairs,
                "paired_warning": review.paired_warning,
                "history_problem": review.history_problem,
                "token": review.token,
            }

        return _read_database(read, "review", ledger=True)

    def review_forget(payload: object) -> object:
        if type(payload) is not _LocationPayload:
            raise TypeError("review_forget received an unvalidated payload")

        def read() -> tuple[str, object]:
            review = service.review_forget(payload.location_id)
            if review is None:
                return "gone", None
            if type(review) is not ForgetReviewView:
                raise RuntimeError("ledger service returned invalid data")
            return "reviewed", {
                "text": review.location_text,
                "rows": review.inventory_rows,
                "mappings": review.mappings,
                "removed_mappings": review.removed_mappings,
                "correspondence_pairs": review.correspondence_pairs,
                "run_rows": review.run_rows,
                "history_problem": review.history_problem,
                "token": review.token,
            }

        return _read_database(read, "review", ledger=True)

    def commit_purge(payload: object) -> object:
        if type(payload) is not _LocationCommitPayload:
            raise TypeError("commit_purge received an unvalidated payload")
        try:
            result = service.commit_purge(payload.location_id, payload.token)
        except PurgeRefused as error:
            return _location_refusal(error)
        if type(result) is not PurgeResultView:
            raise RuntimeError("ledger service returned invalid data")
        return _location_result(result.rows, result.history)

    def commit_forget(payload: object) -> object:
        if type(payload) is not _LocationCommitPayload:
            raise TypeError("commit_forget received an unvalidated payload")
        try:
            result = service.commit_forget(payload.location_id, payload.token)
        except ForgetRefused as error:
            return _location_refusal(error)
        if type(result) is not ForgetResultView:
            raise RuntimeError("ledger service returned invalid data")
        return _location_result(result.inventory_rows, result.history)

    def list_database_leftovers(payload: object) -> object:
        if payload is not None:
            raise TypeError("list_database_leftovers received an unvalidated payload")
        listings = service.list_database_leftovers()
        if any(type(listing) is not DatabaseLeftoverListing for listing in listings):
            raise RuntimeError("ledger service returned invalid data")
        return {"databases": [_leftovers_to_wire(listing, shell_rows) for listing in listings]}

    # The page's databases (M2-B3b). Each answers what it came to, or the code
    # of why it did nothing, which the page words; the guidance's own lines
    # come with what the page cannot act on itself. Any other failure is
    # internal_error, as a commit's is: a restore may have completed.

    def check_databases(payload: object) -> object:
        if payload is not None:
            raise TypeError("check_databases received an unvalidated payload")
        result = service.check_databases()
        if type(result) is not DatabasePairCheck:
            raise RuntimeError("database service returned invalid data")
        guidance = service.desktop_guidance()
        # No check means that the claims were refused: nothing was read.
        return {
            "state": "checked" if result.checks else "in-use",
            "databases": [
                {
                    "role": check.role,
                    "state": str(check.state),
                    "guidance": _guidance_to_wire(
                        guidance, guidance.finding(check),
                    ),
                }
                for check in result.checks
            ],
        }

    def backup_databases(payload: object) -> object:
        if payload is not None:
            raise TypeError("backup_databases received an unvalidated payload")
        result = service.backup_databases()
        if type(result) is not DatabasePairBackup:
            raise RuntimeError("database service returned invalid data")
        contract = result.contract
        done = contract.state == "ready"
        return {
            "state": "done" if done else "refused",
            "reason": None if done else contract.reason or str(contract.state),
            "guidance": [] if done else _refusal_to_wire(service.desktop_guidance(), contract),
            "backed_up": [backup.role for backup in result.backups],
            "removed": len(result.removed),
            "not_removed": [
                path.name for path, _error in result.removal_failures[:_LEFTOVER_LIMIT]
            ],
            "unlisted": [role for role, _folder, _error in result.unlisted],
        }

    def delete_database_file(payload: object) -> object:
        if type(payload) is not _DeleteFilePayload:
            raise TypeError("delete_database_file received an unvalidated payload")
        return {"state": service.delete_database_file(payload.role, payload.token)}

    def review_restore(payload: object) -> object:
        if type(payload) is not _RestorePayload:
            raise TypeError("review_restore received an unvalidated payload")
        review = service.review_restore(payload.role, payload.backup)
        if type(review) is not RestoreReview:
            raise RuntimeError("database service returned invalid data")
        return {
            "state": "reviewed" if review.backup is not None else review.state,
            "review": None if review.backup is None else {
                **_backup_to_wire(review.backup), "history_problem": review.history_problem,
            },
        }

    def restore_database(payload: object) -> object:
        if type(payload) is not _RestorePayload:
            raise TypeError("restore_database received an unvalidated payload")
        result = service.restore_database(payload.role, payload.backup, listed=True)
        if type(result) is not DatabasePairRestore:
            raise RuntimeError("database service returned invalid data")
        contract, restore, record = result.contract, result.restore, result.history
        ready = contract.state == "ready"
        kept = result.kept if restore is None else restore.kept
        return {
            "state": "refused" if restore is None else "done",
            **({"auto_prune_disabled": result.auto_prune_disabled} if result.auto_prune_disabled is not None else {}),
            "reason": None if ready else contract.reason or str(contract.state),
            "guidance": (
                [{"command": True, "text": result.command}] if result.command is not None
                else [] if ready else _refusal_to_wire(service.desktop_guidance(), contract)
            ),
            "task_ids": _task_ids(result.tasks),
            "other_tasks": _other_tasks(result.tasks),
            "kept": None if kept is None else kept.name,
            "history": None if record is None else {
                "state": record.state, "problem": record.problem,
                "direction": desktop_history(record.remedy),
            },
        }

    def start_plan(payload: object) -> object:
        if not isinstance(payload, _StartPlanPayload):
            raise TypeError("start_plan received an unvalidated payload")
        wire_intent = (
            "start-plan",
            payload.task_id,
            payload.source_id,
            payload.target_id,
            _setup_options_signature(payload.options),
        )
        try:
            result = registry.replay_start(payload.command_id, wire_intent)
            if result is None:
                try:
                    source, target = slots.resolve_pair(
                        payload.source_id,
                        payload.target_id,
                    )
                    with _lapsed_choices(source=source, target=target):
                        result = registry.start_setup_plan(
                            payload.task_id,
                            source,
                            target,
                            payload.options,
                            command_id=payload.command_id,
                            wire_intent=wire_intent,
                        )
                except SlotUnavailableError as error:
                    result = registry.replay_start(payload.command_id, wire_intent)
                    if result is None:
                        # Name the one lapsed choice so Setup can ask for it.
                        if error.purposes in {("source",), ("target",)}:
                            raise FolderChoiceUnavailableError(
                                error.purposes[0]
                            ) from error
                        raise
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "start_plan command id conflicts with retained intent"
            ) from error
        except SyncPathInputError as error:
            raise PlanningRefusedError(
                "start_plan roots were refused"
            ) from error
        if not _is_valid_task_start(result):
            raise RuntimeError("planning service returned invalid data")
        return result

    def start_storage(payload: object) -> object:
        if type(payload) is not _StartStoragePayload:
            raise TypeError("start_storage received an unvalidated payload")
        args = (payload.task_id, payload.session_id, payload.path)
        try:
            result = registry.start_storage(*args, command_id=payload.command_id,
                                            wire_intent=("storage", *args))
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError("Storage command intent changed") from error
        except (OSError, ValueError) as error:
            raise PlanningRefusedError("Storage location is unavailable") from error
        if not _is_valid_task_start(result):
            raise RuntimeError("Storage service returned invalid data")
        return result

    def start_comparison(payload: object) -> object:
        if type(payload) is not _StartComparisonPayload:
            raise TypeError("start_comparison received an unvalidated payload")
        args = (payload.task_id, payload.session_id, payload.a, payload.b, payload.record)
        try:
            result = registry.start_comparison(*args, command_id=payload.command_id,
                                               wire_intent=("comparison", *args))
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError("comparison command intent changed") from error
        if not _is_valid_task_start(result):
            raise RuntimeError("comparison service returned invalid data")
        return result

    def browse_read(kind, action, expected_type):
        def read(payload):
            if type(payload) is not expected_type:
                raise TypeError("comparison received an unvalidated payload")
            reader = registry.read_storage if kind == "storage" else registry.read_comparison
            return reader(action=action, **asdict(payload))
        return read

    def start_inventory(payload: object) -> object:
        if type(payload) is not _StartInventoryPayload:
            raise TypeError("start_inventory received an unvalidated payload")
        wire_intent = (
            "start-inventory",
            payload.task_id,
            payload.root_id,
        )
        try:
            result = registry.replay_start(payload.command_id, wire_intent)
            if result is None:
                try:
                    root = slots.resolve(payload.root_id, purpose="inventory")
                    with _lapsed_choices(inventory=root):
                        result = registry.start_setup_inventory(
                            payload.task_id,
                            root,
                            command_id=payload.command_id,
                            wire_intent=wire_intent,
                        )
                except SlotUnavailableError:
                    result = registry.replay_start(payload.command_id, wire_intent)
                    if result is None:
                        raise
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "start_inventory command id conflicts with retained intent"
            ) from error
        except SyncPathInputError as error:
            raise PlanningRefusedError(
                "start_inventory root was refused"
            ) from error
        if not _is_valid_task_start(result):
            raise RuntimeError("inventory service returned invalid data")
        return result

    def plan_again(payload: object) -> object:
        if type(payload) is not _PlanAgainPayload:
            raise TypeError("plan_again received an unvalidated payload")
        wire_intent = (
            "plan-again",
            payload.task_id,
            payload.source_mount,
            payload.target_mount,
        )
        try:
            result = registry.replay_start(payload.command_id, wire_intent)
            if result is None:
                result = registry.start_plan_again(
                    payload.task_id,
                    source_mount=payload.source_mount,
                    target_mount=payload.target_mount,
                    command_id=payload.command_id,
                    wire_intent=wire_intent,
                )
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "plan_again command id conflicts with retained intent"
            ) from error
        except (SyncPathInputError, KeyError, ValueError) as error:
            raise PlanningRefusedError(
                "plan_again reviewed roots were refused"
            ) from error
        if not _is_valid_task_start(result):
            raise RuntimeError("Plan-again service returned invalid data")
        return result

    def replace_task(payload: object) -> object:
        if type(payload) is not _ReplaceTaskPayload:
            raise TypeError("replace_task received an unvalidated payload")
        ids, options = payload.folder_ids, payload.options
        wire_intent = ("replace-task", payload.task_id, payload.session_id, *(
            ("retry",) if ids is None
            else ("inventory", *ids) if options is None
            else ("sync", *ids, _setup_options_signature(options))
        ))
        try:
            result = registry.replay_start(payload.command_id, wire_intent)
            if result is None:
                try:
                    if ids is None:
                        chosen = {}
                    elif options is None:
                        chosen = {"inventory": slots.resolve(*ids, purpose="inventory")}
                    else:
                        chosen = dict(zip(("source", "target"), slots.resolve_pair(*ids)))
                    with _lapsed_choices(**chosen):
                        result = registry.start_replacement(
                            payload.task_id,
                            payload.session_id,
                            None if ids is None else tuple(chosen.values()),
                            options,
                            accept_loss=payload.accept_loss,
                            command_id=payload.command_id,
                            wire_intent=wire_intent,
                        )
                except SlotUnavailableError as error:
                    result = registry.replay_start(payload.command_id, wire_intent)
                    if result is None:
                        if error.purposes in {("source",), ("target",)}:
                            raise FolderChoiceUnavailableError(
                                error.purposes[0]
                            ) from error
                        raise
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "replace_task command id conflicts with retained intent"
            ) from error
        except SyncPathInputError as error:
            raise PlanningRefusedError(
                "replace_task folders were refused"
            ) from error
        if type(result) is ExecutionAdmissionView:
            if result.disposition != "confirmation-required":
                raise RuntimeError("replacement service returned invalid data")
        elif not _is_valid_task_start(result):
            raise RuntimeError("replacement service returned invalid data")
        return result

    def open_plan_view(payload: object) -> object:
        if type(payload) is not _OpenPlanViewPayload:
            raise TypeError("open_plan_view received an unvalidated payload")
        return registry.open_plan_view(payload.task_id)

    def refresh_inventory(payload: object) -> object:
        if type(payload) is not _InventoryRefreshPayload:
            raise TypeError("refresh_inventory received an unvalidated payload")
        intent = ("inventory-refresh", payload.task_id, payload.request_id,
                  payload.expected_revision, payload.node_id)
        try:
            return registry.refresh_inventory(
                payload.task_id, payload.request_id,
                expected_revision=payload.expected_revision, node_id=payload.node_id,
                command_id=payload.command_id, wire_intent=intent,
            )
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError("inventory refresh command id conflicts") from error
        except (KeyError, ValueError) as error:
            raise PlanningRefusedError("inventory refresh scope was refused") from error

    def start_inventory_integrity(payload: object) -> object:
        if type(payload) is not _StartInventoryIntegrityPayload:
            raise TypeError("start_inventory_integrity received an unvalidated payload")
        intent = ("inventory-integrity", payload.task_id, payload.request_id,
                  payload.expected_revision, payload.mode, payload.accept_current_evidence, payload.scope)
        try:
            return registry.start_inventory_integrity(payload.task_id, payload.request_id,
                expected_revision=payload.expected_revision, mode=payload.mode,
                accept_current_evidence=payload.accept_current_evidence,
                scope=payload.scope,
                command_id=payload.command_id, wire_intent=intent)
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError("ordinary integrity command id conflicts") from error
        except (KeyError, ValueError) as error:
            raise PlanningRefusedError("ordinary integrity selection was refused") from error

    def control_integrity(payload: object) -> object:
        if type(payload) is not _ControlExecutionPayload:
            raise TypeError("control_integrity received an unvalidated payload")
        result = registry.control_integrity(payload.task_id, payload.session_id, payload.action)
        if result is None:
            return _finished_control(payload.session_id)
        if type(result) is not ControlView or result.session_id != payload.session_id:
            raise RuntimeError("task registry returned invalid control data")
        return result

    def inventory_visibility(payload: object, action: str) -> object:
        if type(payload) is not _InventoryRefreshPayload:
            raise TypeError("inventory visibility received an unvalidated payload")
        intent = ("inventory-visibility", action, payload.task_id, payload.request_id,
                  payload.expected_revision, payload.node_id)
        try:
            return registry.change_inventory_visibility(
                payload.task_id, payload.request_id, action=action,
                expected_revision=payload.expected_revision, node_id=payload.node_id,
                command_id=payload.command_id, wire_intent=intent,
            )
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError("inventory visibility command id conflicts") from error
        except (KeyError, ValueError) as error:
            raise PlanningRefusedError("inventory visibility scope was refused") from error

    def open_inventory_view(payload: object) -> object:
        if type(payload) is not _OpenPlanViewPayload:
            raise TypeError("open_inventory_view received an unvalidated payload")
        return registry.open_inventory_view(payload.task_id)

    def update_inventory_view(payload: object) -> object:
        if type(payload) is not _UpdatePlanViewPayload:
            raise TypeError("update_inventory_view received an unvalidated payload")
        return registry.update_inventory_view(
            payload.task_id, expected_revision=payload.expected_revision,
            search_query=payload.search_query, filters=payload.filters,
            sort_column=payload.sort_column, sort_direction=payload.sort_direction,
            collapse_node_id=payload.collapse_node_id, collapsed=payload.collapsed,
        )

    def set_inventory_selection(payload: object) -> object:
        if type(payload) is not _InventorySelectionPayload:
            raise TypeError("set_inventory_selection received an unvalidated payload")
        return registry.set_inventory_selection(payload.task_id, payload.request_id,
            expected_revision=payload.expected_revision, node_id=payload.node_id,
            selected=payload.selected)

    def mutate_inventory_highlight(payload: object) -> object:
        if type(payload) is not _MutatePlanHighlightPayload:
            raise TypeError("mutate_inventory_highlight received an unvalidated payload")
        return registry.mutate_inventory_highlight(payload.task_id,
            expected_view_revision=payload.expected_view_revision,
            expected_highlight_revision=payload.expected_highlight_revision,
            gesture=payload.gesture, node_id=payload.node_id)

    def set_inventory_highlighted_selection(payload: object) -> object:
        if type(payload) is not _InventoryHighlightedSelectionPayload:
            raise TypeError("set_inventory_highlighted_selection received an unvalidated payload")
        return registry.set_inventory_highlighted_selection(payload.task_id, payload.request_id,
            expected_revision=payload.expected_revision,
            expected_highlight_revision=payload.expected_highlight_revision, selected=payload.selected)

    def get_inventory_window(payload: object) -> object:
        if type(payload) is not _InventoryWindowPayload:
            raise TypeError("get_inventory_window received an unvalidated payload")
        return registry.get_inventory_window(
            payload.task_id, expected_revision=payload.expected_revision,
            offset=payload.offset, limit=payload.limit,
            **({} if payload.anchor_node_id is None else {"anchor_node_id": payload.anchor_node_id}),
        )

    def get_inventory_detail(payload: object) -> object:
        if type(payload) is not _InventoryDetailPayload:
            raise TypeError("get_inventory_detail received an unvalidated payload")
        return registry.get_inventory_detail(
            payload.task_id, expected_revision=payload.expected_revision, node_id=payload.node_id,
        )

    def update_plan_view(payload: object) -> object:
        if type(payload) is not _UpdatePlanViewPayload:
            raise TypeError("update_plan_view received an unvalidated payload")
        return registry.update_plan_view(
            payload.task_id,
            expected_revision=payload.expected_revision,
            search_query=payload.search_query,
            filters=payload.filters,
            sort_column=payload.sort_column,
            sort_direction=payload.sort_direction,
            collapse_node_id=payload.collapse_node_id,
            collapsed=payload.collapsed,
        )

    def get_plan_window(payload: object) -> object:
        if type(payload) is not _PlanWindowPayload:
            raise TypeError("get_plan_window received an unvalidated payload")
        return registry.get_plan_window(
            payload.task_id,
            expected_revision=payload.expected_revision,
            offset=payload.offset,
            limit=payload.limit,
        )

    def get_plan_detail(payload: object) -> object:
        if type(payload) is not _PlanDetailPayload:
            raise TypeError("get_plan_detail received an unvalidated payload")
        return registry.get_plan_detail(
            payload.task_id, expected_revision=payload.expected_revision,
            node_id=payload.node_id,
        )

    def get_execution_detail(payload: object) -> object:
        if type(payload) is not _ExecutionDetailPayload:
            raise TypeError("get_execution_detail received an unvalidated payload")
        return registry.get_execution_detail(
            payload.task_id,
            payload.operation_id,
            expected_execution_revision=payload.expected_execution_revision,
        )

    def reveal_plan_move(payload: object) -> object:
        if type(payload) is not _PlanAnchorPayload:
            raise TypeError("reveal_plan_move received an unvalidated payload")
        return registry.reveal_plan_move(
            payload.task_id, expected_revision=payload.expected_revision, node_id=payload.node_id,
        )

    def get_inventory_anchor(payload: object) -> object:
        if type(payload) is not _InventoryAnchorPayload:
            raise TypeError("get_inventory_anchor received an unvalidated payload")
        return registry.get_inventory_anchor(payload.task_id, session_id=payload.session_id,
            expected_revision=payload.expected_revision, item_id=payload.item_id)

    def get_plan_anchor(payload: object) -> object:
        if type(payload) is _PlanOperationAnchorPayload:
            return registry.get_plan_operation_anchor(
                payload.task_id,
                session_id=payload.session_id,
                expected_revision=payload.expected_revision,
                operation_id=payload.operation_id,
            )
        if type(payload) is not _PlanAnchorPayload:
            raise TypeError("get_plan_anchor received an unvalidated payload")
        return registry.get_plan_anchor(
            payload.task_id,
            expected_revision=payload.expected_revision,
            node_id=payload.node_id,
        )

    def mutate_plan_selection(payload: object) -> object:
        if type(payload) is not _MutatePlanSelectionPayload:
            raise TypeError(
                "mutate_plan_selection received an unvalidated payload"
            )
        try:
            return registry.mutate_plan_selection(
                payload.task_id,
                expected_revision=payload.expected_selection_revision,
                expected_view_revision=payload.expected_view_revision,
                node_id=payload.node_id,
                selected=payload.selected,
                command_id=payload.command_id,
            )
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "mutate_plan_selection command id conflicts with retained intent"
            ) from error

    def mutate_plan_scope(payload: object) -> object:
        if type(payload) is not _MutatePlanScopePayload:
            raise TypeError("mutate_plan_scope received an unvalidated payload")
        try:
            return registry.mutate_plan_scope(
                payload.task_id,
                expected_view_revision=payload.expected_view_revision,
                expected_selection_revision=payload.expected_selection_revision,
                selected=payload.selected,
                command_id=payload.command_id,
            )
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "mutate_plan_scope command id conflicts with retained intent"
            ) from error

    def mutate_plan_highlight(payload: object) -> object:
        if type(payload) is not _MutatePlanHighlightPayload:
            raise TypeError("mutate_plan_highlight received an unvalidated payload")
        return registry.mutate_plan_highlight(
            payload.task_id,
            expected_view_revision=payload.expected_view_revision,
            expected_highlight_revision=payload.expected_highlight_revision,
            gesture=payload.gesture,
            node_id=payload.node_id,
        )

    def mutate_plan_highlighted_selection(payload: object) -> object:
        if type(payload) is not _MutatePlanHighlightedSelectionPayload:
            raise TypeError(
                "mutate_plan_highlighted_selection received an unvalidated payload"
            )
        try:
            return registry.mutate_plan_highlighted_selection(
                payload.task_id,
                expected_view_revision=payload.expected_view_revision,
                expected_highlight_revision=payload.expected_highlight_revision,
                expected_selection_revision=payload.expected_selection_revision,
                selected=payload.selected,
                command_id=payload.command_id,
            )
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "mutate_plan_highlighted_selection command id conflicts with retained intent"
            ) from error

    def start_execution(payload: object) -> object:
        if type(payload) is not _StartExecutionPayload:
            raise TypeError("start_execution received an unvalidated payload")
        wire_intent = (
            "start-execution",
            payload.task_id,
            payload.request_id,
            payload.expected_revision,
            payload.destructive_acknowledged,
        )
        try:
            return registry.start_execution(
                payload.task_id,
                request_id=payload.request_id,
                expected_revision=payload.expected_revision,
                destructive_acknowledged=payload.destructive_acknowledged,
                command_id=payload.command_id,
                wire_intent=wire_intent,
            )
        except (CommandIdConflictError, TaskIntentConflictError) as error:
            raise CommandConflictError(
                "start_execution command id conflicts with retained intent"
            ) from error

    def control_execution(payload: object) -> object:
        if type(payload) is not _ControlExecutionPayload:
            raise TypeError("control_execution received an unvalidated payload")
        result = registry.control_execution(
            payload.task_id,
            payload.session_id,
            payload.action,
        )
        if result is None:
            return _finished_control(payload.session_id)
        if type(result) is not ControlView or result.session_id != payload.session_id:
            raise RuntimeError("task registry returned invalid control data")
        return result

    def open_saved_task(payload: object) -> object:
        if type(payload) is not _CancelTaskSessionPayload:
            raise TypeError("open_saved_task received an unvalidated payload")
        registry.open_saved_task(payload.task_id, payload.session_id)
        return {"session_id": payload.session_id}

    def cancel_task_session(payload: object) -> object:
        if type(payload) is not _CancelTaskSessionPayload:
            raise TypeError("cancel_task_session received an unvalidated payload")
        result = registry.cancel_task_session(payload.task_id, payload.session_id)
        if result is None:
            return _finished_control(payload.session_id)
        if type(result) is not ControlView or result.session_id != payload.session_id:
            raise RuntimeError("task registry returned invalid control data")
        return result

    def control_all_tasks(payload: object) -> object:
        if type(payload) is not _ControlAllTasksPayload:
            raise TypeError("control_all_tasks received an unvalidated payload")
        result = registry.control_all_tasks(payload.action)
        if type(result) is not BulkControlView:
            raise RuntimeError("task registry returned invalid bulk control data")
        used = _BULK_CONTROL_COUNTS[payload.action]
        if not all(
            _is_javascript_safe_integer(getattr(result, name))
            for name in BulkControlView.__slots__
        ) or any(
            getattr(result, name) != 0
            for name in BulkControlView.__slots__ if name not in used
        ):
            raise RuntimeError("task registry returned invalid bulk control data")
        return result

    def create_task(payload: object) -> object:
        if not isinstance(payload, _CreateTaskPayload):
            raise TypeError("create_task received an unvalidated payload")
        try:
            result = registry.create_task_shell(payload.command_id)
        except TaskIntentConflictError as error:
            raise CommandConflictError(
                "create_task command id conflicts with retained intent"
            ) from error
        if type(result) is not TaskShellView:
            raise RuntimeError("task registry returned invalid shell data")
        result.__post_init__()
        return result

    def list_tasks(_payload: object) -> object:
        result = registry.list_tasks()
        if type(result) is not TaskListView:
            raise RuntimeError("task registry returned invalid task list")
        result.__post_init__()
        return result

    def read_task_snapshot(payload: object) -> object:
        if type(payload) is not _ReadTaskSnapshotPayload:
            raise TypeError("read_task_snapshot received an unvalidated payload")
        result = registry.read_task_snapshot(
            payload.task_id, payload.session_id, after_revision=payload.after_revision,
        )
        if (
            type(result) is not dict
            or type(result.get("wire_version")) is not int or result["wire_version"] != 8
            or type(result.get("task_id")) is not str or result["task_id"] != payload.task_id
            or type(result.get("session_id")) is not str or result["session_id"] != payload.session_id
            or not _is_javascript_safe_integer(result.get("revision"))
            or (payload.after_revision is not None and result["revision"] < payload.after_revision)
        ):
            raise RuntimeError("task registry returned invalid snapshot data")
        return result

    def close_task(payload: object) -> object:
        if not isinstance(payload, _CloseTaskPayload):
            raise TypeError("close_task received an unvalidated payload")
        result = registry.request_task_close(payload.task_id, payload.session_id)
        if (
            type(result) is not TaskCloseRequestView
            or result.task_id != payload.task_id
            or result.session_id != payload.session_id
        ):
            raise RuntimeError("task registry returned invalid close data")
        result.__post_init__()
        return result

    def close_tasks(payload: object) -> object:
        if type(payload) is not _CloseTasksPayload:
            raise TypeError("close_tasks received an unvalidated payload")
        result = registry.close_tasks(payload.tasks)
        if (
            type(result) is not BulkTaskCloseView
            or type(result.tasks) is not tuple
            or any(type(item) is not BulkTaskCloseItemView for item in result.tasks)
            or tuple((item.task_id, item.session_id) for item in result.tasks) != payload.tasks
        ):
            raise RuntimeError("task registry returned invalid bulk close data")
        for item in result.tasks:
            item.__post_init__()
        return result

    def release_terminal_session(payload: object) -> object:
        if not isinstance(payload, _ReleaseTerminalSessionPayload):
            raise TypeError(
                "release_terminal_session received an unvalidated payload"
            )
        result = registry.release_terminal_session(
            payload.task_id,
            payload.session_id,
            payload.terminal_revision,
        )
        if (
            type(result) is not TaskSessionReleaseView
            or result.task_id != payload.task_id
            or result.session_id != payload.session_id
        ):
            raise RuntimeError("task registry returned invalid release data")
        return result

    def read_cosmetic_section(payload: object) -> object:
        if type(payload) is not _ReadCosmeticSectionPayload:
            raise TypeError(
                "read_cosmetic_section received an unvalidated payload"
            )
        if (
            payload.applied_presentation_revision is not None
            and appearance_acknowledged is not None
        ):
            appearance_acknowledged(payload.applied_presentation_revision)
        result = cosmetics.read_section(payload.section, payload.value_version)
        return _cosmetic_snapshot_to_wire(result)

    def replace_cosmetic_section(payload: object) -> object:
        if type(payload) is not _ReplaceCosmeticSectionPayload:
            raise TypeError(
                "replace_cosmetic_section received an unvalidated payload"
            )
        result = cosmetics.replace_section(
            payload.section,
            payload.value_version,
            payload.expected_revision,
            AppearanceValue(payload.theme),
        )
        return _cosmetic_replace_result_to_wire(result)

    return MappingProxyType(
        {
            "shell_ready": CommandSpec(
                validate_payload=_validate_empty_payload,
                handler=acknowledge_shell,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.STARTUP_5_SECONDS,
                retry=CommandRetry.NONE,
                phase=CommandPhase.BOOTSTRAP,
            ),
            "readiness_echo": CommandSpec(
                validate_payload=_validate_readiness_echo,
                handler=acknowledge_readiness_echo,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.STARTUP_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
                phase=CommandPhase.BOOTSTRAP,
            ),
            "pick_folder": CommandSpec(
                validate_payload=_validate_pick_folder,
                handler=pick_folder,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.INTERACTIVE,
                retry=CommandRetry.NONE,
            ),
            "shell_action": CommandSpec(
                validate_payload=_validate_shell_action,
                handler=lambda value: shell_rows.invoke(registry, shell_action, value),
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.INTERACTIVE,
                retry=CommandRetry.NONE,
            ),
            "read_volumes": CommandSpec(
                validate_payload=_validate_read_volumes,
                handler=volumes.snapshot,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.NONE,
            ),
            "read_setup": CommandSpec(
                validate_payload=_validate_read_setup,
                handler=read_setup,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "edit_setup": CommandSpec(
                validate_payload=_validate_edit_setup,
                handler=edit_setup,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "read_setup_defaults": CommandSpec(
                validate_payload=_validate_empty_payload,
                handler=read_setup_defaults,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "commit_setup_defaults": CommandSpec(
                validate_payload=_validate_setup_defaults_patch,
                handler=commit_setup_defaults,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "probe_recent_pairs": CommandSpec(
                validate_payload=_validate_probe_recent_pairs,
                handler=probe_recent_pairs,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "prepare_setup": CommandSpec(
                validate_payload=_validate_prepare_setup,
                handler=prepare_setup,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "admit_location": CommandSpec(
                validate_payload=_validate_admit_location,
                handler=admit_location,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "read_presets": CommandSpec(
                validate_payload=_validate_no_preset_payload("read_presets"),
                handler=read_presets,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "probe_presets": CommandSpec(
                validate_payload=_validate_no_preset_payload("probe_presets"),
                handler=probe_presets,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "apply_preset": CommandSpec(
                validate_payload=_validate_preset_name_payload("apply_preset"),
                handler=apply_preset,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "save_preset": CommandSpec(
                validate_payload=_validate_save_preset,
                handler=save_preset,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "rename_preset": CommandSpec(
                validate_payload=_validate_rename_preset,
                handler=rename_preset,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "delete_preset": CommandSpec(
                validate_payload=_validate_preset_name_payload("delete_preset"),
                handler=delete_preset,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "reorder_presets": CommandSpec(
                validate_payload=_validate_reorder_presets,
                handler=reorder_presets,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "recover_presets": CommandSpec(
                validate_payload=_validate_no_preset_payload("recover_presets"),
                handler=recover_presets,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            # A run's summary pays a classification read over its items: a
            # page of them took up to 2.4 s on a million-item History
            # (PERFORMANCE.md). Every History read waits behind the others on
            # the runtime's one History reader, so none has a deadline or an
            # automatic retry, only a notice.
            "list_history_runs": CommandSpec(
                validate_payload=_validate_list_history_runs,
                handler=list_history_runs,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "read_history_run": CommandSpec(
                validate_payload=_validate_read_history_run,
                handler=read_history_run,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "read_history_items": CommandSpec(
                validate_payload=_validate_read_history_items,
                handler=read_history_items,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            # A save waits some seconds for another program's lock on History
            # before it is refused, on its own thread as any direct call. It is
            # safe to send again, but only the user does.
            "save_history_note": CommandSpec(
                validate_payload=_validate_save_history_note,
                handler=save_history_note,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            # The Data page (M2-B3a). Counts, reviews and commits read one
            # location's rows, however many (a forget of 150,000 rows took
            # about 6 s), so none has a deadline or an automatic retry. Each
            # direct call runs on its own thread, so a long one holds one
            # exchange and delays no other command.
            "list_locations": CommandSpec(
                validate_payload=_validate_list_locations,
                handler=list_locations,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "read_location_counts": CommandSpec(
                validate_payload=_validate_location_counts,
                handler=read_location_counts,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "read_prune_days": CommandSpec(
                validate_payload=_validate_no_fields("read_prune_days"),
                handler=read_prune_days,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "read_prune_status": CommandSpec(
                validate_payload=_validate_no_fields("read_prune_status"),
                handler=read_prune_status,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "save_prune_days": CommandSpec(
                validate_payload=_validate_prune_day,
                handler=save_prune_days,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "review_prune": CommandSpec(
                validate_payload=_validate_prune_days,
                handler=review_prune,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "commit_prune": CommandSpec(
                validate_payload=_validate_commit_prune,
                handler=commit_prune,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "review_purge": CommandSpec(
                validate_payload=_validate_location("review_purge"),
                handler=review_purge,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "commit_purge": CommandSpec(
                validate_payload=_validate_location_commit("commit_purge"),
                handler=commit_purge,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "review_forget": CommandSpec(
                validate_payload=_validate_location("review_forget"),
                handler=review_forget,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "commit_forget": CommandSpec(
                validate_payload=_validate_location_commit("commit_forget"),
                handler=commit_forget,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "list_database_leftovers": CommandSpec(
                validate_payload=_validate_no_fields("list_database_leftovers"),
                handler=list_database_leftovers,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            # Its databases (M2-B3b). A check, backup or restore takes as long as
            # its databases are large (a restore of 1.3 GiB took 76 s), so, as
            # with a commit, the reply itself says what it came to, and a lost
            # one is never sent again.
            "check_databases": CommandSpec(
                validate_payload=_validate_no_fields("check_databases"),
                handler=check_databases,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "backup_databases": CommandSpec(
                validate_payload=_validate_no_fields("backup_databases"),
                handler=backup_databases,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "delete_database_file": CommandSpec(
                validate_payload=_validate_delete_file,
                handler=delete_database_file,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "review_restore": CommandSpec(
                validate_payload=_validate_restore("review_restore"),
                handler=review_restore,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "restore_database": CommandSpec(
                validate_payload=_validate_restore("restore_database"),
                handler=restore_database,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "create_task": CommandSpec(
                validate_payload=_validate_create_task,
                handler=create_task,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "list_tasks": CommandSpec(
                validate_payload=_validate_empty_payload,
                handler=list_tasks,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "start_plan": CommandSpec(
                validate_payload=_validate_start_plan,
                handler=start_plan,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "start_storage": CommandSpec(
                validate_payload=_validate_start_storage, handler=start_storage,
                access=CommandAccess.MUTATING, command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE, work=CommandWork.ASYNC_SMALL,
            ),
            "start_comparison": CommandSpec(
                validate_payload=_validate_start_comparison, handler=start_comparison,
                access=CommandAccess.MUTATING, command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE, work=CommandWork.ASYNC_SMALL,
            ),
            "comparison_blocker": CommandSpec(
                validate_payload=_validate_cancel_task_session,
                handler=lambda value: {"task_id": registry.comparison_blocker(value.task_id, value.session_id)},
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "open_storage_view": CommandSpec(
                validate_payload=_validate_open_plan_view, handler=browse_read("storage", "summary", _OpenPlanViewPayload),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "update_storage_view": CommandSpec(
                validate_payload=_validate_update_storage, handler=browse_read("storage", "update", _StorageUpdate),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "get_storage_window": CommandSpec(
                validate_payload=_validate_inventory_window, handler=browse_read("storage", "window", _InventoryWindowPayload),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "open_comparison_view": CommandSpec(
                validate_payload=_validate_open_plan_view, handler=browse_read("comparison", "summary", _OpenPlanViewPayload),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "update_comparison_view": CommandSpec(
                validate_payload=_validate_update_comparison, handler=browse_read("comparison", "update", _ComparisonUpdate),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "get_comparison_window": CommandSpec(
                validate_payload=_validate_inventory_window, handler=browse_read("comparison", "window", _InventoryWindowPayload),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "get_comparison_detail": CommandSpec(
                validate_payload=_validate_plan_detail, handler=browse_read("comparison", "detail", _PlanDetailPayload),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "review_adoption": CommandSpec(
                validate_payload=_validate_adoption_review,
                handler=lambda value: registry.review_adoption(
                    value.task_id, value.request_id, value.node_id, value.review_id,
                ),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "dismiss_adoption": CommandSpec(
                validate_payload=_validate_adoption_dismissal,
                handler=lambda value: registry.dismiss_adoption(value.task_id, value.request_id, value.review_id),
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "commit_adoption": CommandSpec(
                validate_payload=_validate_adoption_commit,
                handler=lambda value: registry.commit_adoption(value.task_id, value.request_id, value.token, value.direction),
                access=CommandAccess.MUTATING, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "start_inventory": CommandSpec(
                validate_payload=_validate_start_inventory,
                handler=start_inventory,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "plan_again": CommandSpec(
                validate_payload=_validate_plan_again,
                handler=plan_again,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "replace_task": CommandSpec(
                validate_payload=_validate_replace_task,
                handler=replace_task,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "open_plan_view": CommandSpec(
                validate_payload=_validate_open_plan_view,
                handler=open_plan_view,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "open_inventory_view": CommandSpec(
                validate_payload=_validate_open_plan_view, handler=open_inventory_view,
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "refresh_inventory": CommandSpec(
                validate_payload=_validate_inventory_refresh, handler=refresh_inventory,
                access=CommandAccess.MUTATING, command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE, work=CommandWork.ASYNC_SMALL,
            ),
            "start_inventory_integrity": CommandSpec(
                validate_payload=_validate_start_inventory_integrity, handler=start_inventory_integrity,
                access=CommandAccess.MUTATING, command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE, work=CommandWork.ASYNC_SMALL,
            ),
            "control_integrity": CommandSpec(
                validate_payload=_validate_control_execution, handler=control_integrity,
                access=CommandAccess.MUTATING, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN, response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
            ),
            "acknowledge_inventory": CommandSpec(
                validate_payload=_validate_inventory_refresh,
                handler=lambda payload: inventory_visibility(payload, "acknowledge"),
                access=CommandAccess.MUTATING, command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE, work=CommandWork.ASYNC_SMALL,
            ),
            "restore_inventory": CommandSpec(
                validate_payload=_validate_inventory_refresh,
                handler=lambda payload: inventory_visibility(payload, "restore"),
                access=CommandAccess.MUTATING, command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE, work=CommandWork.ASYNC_SMALL,
            ),
            "update_inventory_view": CommandSpec(
                validate_payload=_validate_update_inventory_view, handler=update_inventory_view,
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "set_inventory_selection": CommandSpec(
                validate_payload=_validate_inventory_selection, handler=set_inventory_selection,
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "mutate_inventory_highlight": CommandSpec(
                validate_payload=_validate_mutate_plan_highlight, handler=mutate_inventory_highlight,
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "set_inventory_highlighted_selection": CommandSpec(
                validate_payload=_validate_inventory_highlighted_selection, handler=set_inventory_highlighted_selection,
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "get_inventory_window": CommandSpec(
                validate_payload=_validate_inventory_window, handler=get_inventory_window,
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "get_inventory_detail": CommandSpec(
                validate_payload=_validate_inventory_detail, handler=get_inventory_detail,
                access=CommandAccess.READ_ONLY, command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED, response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "update_plan_view": CommandSpec(
                validate_payload=_validate_update_plan_view,
                handler=update_plan_view,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "get_plan_detail": CommandSpec(
                validate_payload=_validate_plan_detail,
                handler=get_plan_detail,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "get_plan_window": CommandSpec(
                validate_payload=_validate_plan_window,
                handler=get_plan_window,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "get_execution_detail": CommandSpec(
                validate_payload=_validate_execution_detail,
                handler=get_execution_detail,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "reveal_plan_move": CommandSpec(
                validate_payload=_validate_plan_move_reveal,
                handler=reveal_plan_move,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "get_inventory_anchor": CommandSpec(
                validate_payload=_validate_inventory_anchor,
                handler=get_inventory_anchor,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "get_plan_anchor": CommandSpec(
                validate_payload=_validate_plan_anchor,
                handler=get_plan_anchor,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "mutate_plan_selection": CommandSpec(
                validate_payload=_validate_mutate_plan_selection,
                handler=mutate_plan_selection,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
            ),
            "mutate_plan_scope": CommandSpec(
                validate_payload=_validate_mutate_plan_scope,
                handler=mutate_plan_scope,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
            ),
            "mutate_plan_highlight": CommandSpec(
                validate_payload=_validate_mutate_plan_highlight,
                handler=mutate_plan_highlight,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
            "mutate_plan_highlighted_selection": CommandSpec(
                validate_payload=_validate_mutate_plan_highlighted_selection,
                handler=mutate_plan_highlighted_selection,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
            ),
            "start_execution": CommandSpec(
                validate_payload=_validate_start_execution,
                handler=start_execution,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.REQUIRED,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "control_execution": CommandSpec(
                validate_payload=_validate_control_execution,
                handler=control_execution,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
            ),
            "open_saved_task": CommandSpec(
                validate_payload=_validate_cancel_task_session,
                handler=open_saved_task,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "cancel_task_session": CommandSpec(
                validate_payload=_validate_cancel_task_session,
                handler=cancel_task_session,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
            ),
            # Bulk control can block behind a wedged audit writer, so it runs
            # on a command worker, never on a thread that must stay responsive.
            "control_all_tasks": CommandSpec(
                validate_payload=_validate_control_all_tasks,
                handler=control_all_tasks,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "read_task_snapshot": CommandSpec(
                validate_payload=_validate_read_task_snapshot,
                handler=read_task_snapshot,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.DRAIN_30_SECONDS,
                retry=CommandRetry.NONE,
            ),
            "release_terminal_session": CommandSpec(
                validate_payload=_validate_release_terminal_session,
                handler=release_terminal_session,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "close_task": CommandSpec(
                validate_payload=_validate_close_task,
                handler=close_task,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "close_tasks": CommandSpec(
                validate_payload=_validate_close_tasks,
                handler=close_tasks,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.MUTATION_OBSERVED,
                retry=CommandRetry.NONE,
                work=CommandWork.ASYNC_SMALL,
            ),
            "read_cosmetic_section": CommandSpec(
                validate_payload=_validate_read_cosmetic_section,
                handler=read_cosmetic_section,
                access=CommandAccess.READ_ONLY,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.FORBIDDEN,
                response_policy=CommandResponsePolicy.LOCAL_5_SECONDS,
                retry=CommandRetry.SAME_PAYLOAD_ONCE,
            ),
            "replace_cosmetic_section": CommandSpec(
                validate_payload=_validate_replace_cosmetic_section,
                handler=replace_cosmetic_section,
                access=CommandAccess.MUTATING,
                command_id=FieldRequirement.FORBIDDEN,
                revision=FieldRequirement.REQUIRED,
                response_policy=CommandResponsePolicy.FEEDBACK_ONLY,
                retry=CommandRetry.NONE,
            ),
        }
    )


def _validate_empty_payload(value: object) -> None:
    if not isinstance(value, dict) or value:
        raise CommandPayloadError("shell_ready payload is invalid")


def _validate_readiness_echo(value: object) -> _ReadinessEchoPayload:
    if not isinstance(value, dict) or set(value) != {"challenge"}:
        raise CommandPayloadError("readiness_echo payload is invalid")
    challenge = value["challenge"]
    if (
        type(challenge) is not str
        or _READINESS_CHALLENGE.fullmatch(challenge) is None
    ):
        raise CommandPayloadError("readiness_echo payload is invalid")
    return _ReadinessEchoPayload(challenge)


def _validate_shell_action(value):
    if type(value) is not dict or set(value) != {"action", "row", "side"}:
        raise CommandPayloadError("invalid shell action")
    action, row, side = value["action"], value["row"], value["side"]
    if (action not in ("list", "check", "copy", "explore", "parent", "properties")
            or type(row) is not dict or (action == "list" and side is not None)
            or (action != "list" and side not in ("source", "target", "previous", "new", "a", "b", "item"))):
        raise CommandPayloadError("invalid shell action")
    if set(row) == {"key"}:
        valid = type(row["key"]) is str and _OPAQUE_ID.fullmatch(row["key"])
    elif set(row) == {"source", "target"}:
        valid = all(type(key) is str and (_SLOT_ID.fullmatch(key) or _OPAQUE_ID.fullmatch(key))
                    for key in row.values())
    elif set(row) == {"view", "task_id", "request_id", "expected_revision", "node_id"}:
        _validate_plan_detail({k: row[k] for k in ("task_id", "expected_revision", "node_id")})
        valid = (row["view"] in ("plan", "inventory", "comparison", "storage")
                 and type(row["request_id"]) is str and _OPAQUE_ID.fullmatch(row["request_id"]))
    else:
        valid = False
    if not valid:
        raise CommandPayloadError("invalid shell row")
    return action, row.copy(), side


def _validate_read_volumes(value: object) -> bool:
    if type(value) is not dict or set(value) != {"refresh"} or type(value["refresh"]) is not bool:
        raise CommandPayloadError("read_volumes payload is invalid")
    return value["refresh"]


def _validate_pick_folder(value: object) -> _PickFolderPayload:
    if not isinstance(value, dict) or set(value) not in ({"purpose"}, {"purpose", "drop_id"}):
        raise CommandPayloadError("pick_folder payload is invalid")
    purpose = value["purpose"]
    if type(purpose) is not str or purpose not in {
        "browse",
        "source",
        "target",
        "inventory",
    }:
        raise CommandPayloadError("pick_folder payload is invalid")
    drop_id = value.get("drop_id")
    if "drop_id" in value and (type(drop_id) is not str or not _OPAQUE_ID.fullmatch(drop_id)):
        raise CommandPayloadError("pick_folder payload is invalid")
    return _PickFolderPayload(purpose, drop_id)


def _validate_start_plan(value: object) -> _StartPlanPayload:
    if not isinstance(value, dict) or set(value) != {
        "task_id",
        "command_id",
        "source_id",
        "target_id",
        "options",
    }:
        raise CommandPayloadError("start_plan payload is invalid")
    task_id = value["task_id"]
    command_id = value["command_id"]
    source_id = value["source_id"]
    target_id = value["target_id"]
    options = value["options"]
    if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
        raise CommandPayloadError("start_plan payload is invalid")
    if type(command_id) is not str or _OPAQUE_ID.fullmatch(command_id) is None:
        raise CommandPayloadError("start_plan payload is invalid")
    if type(source_id) is not str or _SLOT_ID.fullmatch(source_id) is None:
        raise CommandPayloadError("start_plan payload is invalid")
    if type(target_id) is not str or _SLOT_ID.fullmatch(target_id) is None:
        raise CommandPayloadError("start_plan payload is invalid")
    return _StartPlanPayload(
        task_id=task_id,
        command_id=command_id,
        source_id=source_id,
        target_id=target_id,
        options=_validate_setup_options(options, "start_plan"),
    )


def _validate_read_setup(value: object) -> _ReadSetupPayload:
    if type(value) is not dict or set(value) != {"task_id"}:
        raise CommandPayloadError("read_setup payload is invalid")
    task_id = value["task_id"]
    if task_id is not None and (
        type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
    ):
        raise CommandPayloadError("read_setup payload is invalid")
    return _ReadSetupPayload(task_id)


def _validate_edit_setup(value: object) -> _EditSetupPayload:
    if type(value) is not dict or set(value) != {"task_id"}:
        raise CommandPayloadError("edit_setup payload is invalid")
    task_id = value["task_id"]
    if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
        raise CommandPayloadError("edit_setup payload is invalid")
    return _EditSetupPayload(task_id)


def _validate_probe_recent_pairs(value: object) -> None:
    if type(value) is not dict or value:
        raise CommandPayloadError("probe_recent_pairs payload is invalid")


def _validate_prepare_setup(value: object) -> _PrepareSetupPayload:
    if type(value) is not dict or set(value) != {"options"}:
        raise CommandPayloadError("prepare_setup payload is invalid")
    return _PrepareSetupPayload(
        _validate_setup_options(value["options"], "prepare_setup")
    )


def _validate_admit_location(value: object) -> _AdmitLocationPayload:
    if type(value) is not dict:
        raise CommandPayloadError("admit_location payload is invalid")
    keys = set(value)
    if keys not in (
        {"purpose", "candidate"},
        {"purpose", "continuation_id", "mount_index"},
    ):
        raise CommandPayloadError("admit_location payload is invalid")
    purpose = value["purpose"]
    if type(purpose) is not str or purpose not in {
        "source",
        "target",
        "inventory",
    }:
        raise CommandPayloadError("admit_location payload is invalid")
    if keys == {"purpose", "candidate"}:
        return _AdmitLocationPayload(
            purpose,
            _validate_location_candidate(value["candidate"]),
        )
    if keys == {"purpose", "continuation_id", "mount_index"}:
        continuation_id = value["continuation_id"]
        mount_index = value["mount_index"]
        if (
            type(continuation_id) is not str
            or _SLOT_ID.fullmatch(continuation_id) is None
            or type(mount_index) is not int
            or mount_index < 0
        ):
            raise CommandPayloadError("admit_location payload is invalid")
        return _AdmitLocationPayload(
            purpose, None, continuation_id, mount_index
        )
    raise CommandPayloadError("admit_location payload is invalid")


def _validate_browse_start(value, fields):
    if (type(value) is not dict or set(value) != {"task_id", "session_id", "command_id", *fields}
            or type(value["task_id"]) is not str or not _TASK_ID.fullmatch(value["task_id"])
            or type(value["command_id"]) is not str or not _OPAQUE_ID.fullmatch(value["command_id"])
            or value["session_id"] is not None and (
                type(value["session_id"]) is not str or not _OPAQUE_ID.fullmatch(value["session_id"]))):
        raise CommandPayloadError("Browse start payload is invalid")


def _validate_start_storage(value: object) -> _StartStoragePayload:
    _validate_browse_start(value, ("path",))
    try:
        LocationCandidate.literal(value["path"])
    except (TypeError, ValueError) as error:
        raise CommandPayloadError("Storage path is invalid") from error
    return _StartStoragePayload(**value)


def _validate_start_comparison(value: object) -> _StartComparisonPayload:
    _validate_browse_start(value, ("a", "b", "record"))
    if type(value["record"]) is not bool:
        raise CommandPayloadError("start_comparison payload is invalid")
    try:
        for name in ("a", "b"):
            LocationCandidate.literal(value[name])
    except (TypeError, ValueError) as error:
        raise CommandPayloadError("comparison path is invalid") from error
    return _StartComparisonPayload(**value)


def _validate_start_inventory(value: object) -> _StartInventoryPayload:
    if type(value) is not dict or set(value) != {
        "task_id",
        "command_id",
        "root_id",
    }:
        raise CommandPayloadError("start_inventory payload is invalid")
    task_id = value["task_id"]
    command_id = value["command_id"]
    root_id = value["root_id"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or type(command_id) is not str
        or _OPAQUE_ID.fullmatch(command_id) is None
        or type(root_id) is not str
        or _SLOT_ID.fullmatch(root_id) is None
    ):
        raise CommandPayloadError("start_inventory payload is invalid")
    return _StartInventoryPayload(task_id, command_id, root_id)


# Names past this many UTF-16 units are refused at ingress; the store admits 1
# to 64 characters and answers anything else inside this bound with
# ``name-invalid``.
_PRESET_NAME_INGRESS_UNITS = 256


def _validate_no_preset_payload(command: str) -> Callable[[object], None]:
    def validate(value: object) -> None:
        if type(value) is not dict or value:
            raise CommandPayloadError(f"{command} payload is invalid")

    return validate


def _admit_text(value: object, units: int, command: str) -> str:
    # Code points never outnumber UTF-16 units, so the first test bounds the
    # encoding work; the bound itself is in UTF-16 units, as browser text is.
    if type(value) is not str or len(value) > units:
        raise CommandPayloadError(f"{command} payload is invalid")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as error:
        raise CommandPayloadError(f"{command} payload is invalid") from error
    if len(value.encode("utf-16-le")) // 2 > units:
        raise CommandPayloadError(f"{command} payload is invalid")
    return value


def _admit_preset_name(value: object, command: str) -> str:
    return _admit_text(value, _PRESET_NAME_INGRESS_UNITS, command)


def _validate_preset_name_payload(command: str) -> Callable[[object], _PresetNamePayload]:
    def validate(value: object) -> _PresetNamePayload:
        if type(value) is not dict or set(value) != {"name"}:
            raise CommandPayloadError(f"{command} payload is invalid")
        return _PresetNamePayload(_admit_preset_name(value["name"], command))

    return validate


def _validate_rename_preset(value: object) -> _RenamePresetPayload:
    command = "rename_preset"
    if type(value) is not dict or set(value) != {"name", "new_name"}:
        raise CommandPayloadError(f"{command} payload is invalid")
    return _RenamePresetPayload(
        _admit_preset_name(value["name"], command),
        _admit_preset_name(value["new_name"], command),
    )


def _validate_reorder_presets(value: object) -> _ReorderPresetsPayload:
    if type(value) is not dict or set(value) != {"kind", "names", "from_index", "to_index"}:
        raise CommandPayloadError("reorder_presets payload is invalid")
    kind, names = value["kind"], value["names"]
    start, end = value["from_index"], value["to_index"]
    if (
        type(kind) is not str or kind not in ("sync", "inventory")
        or type(names) is not list or not 2 <= len(names) <= MAX_PRESETS
        or type(start) is not int or not 0 <= start < len(names)
        or type(end) is not int or not 0 <= end < len(names) or start == end
    ):
        raise CommandPayloadError("reorder_presets payload is invalid")
    return _ReorderPresetsPayload(
        kind, tuple(_admit_preset_name(name, "reorder_presets") for name in names), start, end,
    )


def _validate_save_preset(value: object) -> _SavePresetPayload:
    command = "save_preset"
    if type(value) is not dict:
        raise CommandPayloadError(f"{command} payload is invalid")
    kind = value.get("kind")
    if kind == "sync" and set(value) == {"name", "kind", "source_id", "target_id", "options"}:
        source_id = value["source_id"]
        target_id = value["target_id"]
        if (
            type(source_id) is not str
            or _SLOT_ID.fullmatch(source_id) is None
            or type(target_id) is not str
            or _SLOT_ID.fullmatch(target_id) is None
        ):
            raise CommandPayloadError(f"{command} payload is invalid")
        return _SavePresetPayload(
            _admit_preset_name(value["name"], command),
            "sync",
            source_id=source_id,
            target_id=target_id,
            options=_validate_setup_options(value["options"], command),
        )
    if kind == "inventory" and set(value) == {"name", "kind", "root_id"}:
        root_id = value["root_id"]
        if type(root_id) is not str or _SLOT_ID.fullmatch(root_id) is None:
            raise CommandPayloadError(f"{command} payload is invalid")
        return _SavePresetPayload(
            _admit_preset_name(value["name"], command), "inventory", root_id=root_id,
        )
    raise CommandPayloadError(f"{command} payload is invalid")


# Run summaries a list page carries. The largest summary holds two contexts
# of 32,767 UTF-16 units (98,301 UTF-8 bytes each) and kilobytes of bounded
# phase, error and issue text, so 25 stay under 5.3 MB of the 8 MiB response.
_HISTORY_RUN_PAGE_SIZE = 25
# Items an item page carries. 32 fit the 8 MiB response while each item's
# JSON stays under 256 KiB, which an item holding its path and another
# maximal path (a move's prior path, 98,301 UTF-8 bytes each) does. A page of
# items with more maximal detail paths is refused as response_too_large,
# never truncated. Ordinary items are under 2 KB.
_HISTORY_ITEM_PAGE_SIZE = 32
# A run-list cursor as HistorySummaryCursor.text() writes it: a positive row
# id, "@", and the run's stored UTC time. The reader's parse checks the rest
# and answers in band.
_HISTORY_CURSOR = re.compile(
    r"[1-9][0-9]{0,15}@[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{6})?(?:Z|\+00:00)"
)
# A run list's time bound: a UTC instant as the browser's toISOString() writes
# it, to the millisecond. The page sends local midnights; the payload's
# validator also refuses a day the calendar lacks and an empty range.
_HISTORY_INSTANT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z"
)
# Why History, or the Data page's ledger, could not be read; the browser words
# each. The database
# failures are named as cli_errors names them: interfaces never import the
# database layer.
HISTORY_UNREADABLE_REASONS = ("busy", "damaged", "admission-refused", "unavailable")
_HISTORY_UNREADABLE_BY_TYPE = {
    "namisync.db.contracts.DatabaseBusyError": "busy",
    "namisync.db.claims.DatabaseClaimRefused": "busy",
    "namisync.db.contracts.DatabaseDamagedError": "damaged",
    "namisync.db.history.HistoryIntegrityError": "damaged",
    "namisync.db.contracts.DatabaseJournalError": "admission-refused",
    "namisync.db.contracts.DatabaseMissingError": "admission-refused",
    # Only these refusals are answered by migrate, restore or reset.
    "namisync.db.schema.SchemaResetRequired": "admission-refused",
    "namisync.db.schema.DatabaseMigrationRequired": "admission-refused",
    "namisync.db.schema.DatabaseNewerVersion": "admission-refused",
    "namisync.db.schema.DatabaseRoleMismatch": "admission-refused",
    "namisync.db.schema.LedgerIsBackup": "admission-refused",
}


def _history_run_token(value: object, command: str) -> str:
    # Every producer's run token is 32 lowercase hex digits: a sync run's id
    # and the request id the service mints for inventory and integrity runs.
    if type(value) is not str or _OPAQUE_ID.fullmatch(value) is None:
        raise CommandPayloadError(f"{command} payload is invalid")
    return value


def _history_instant(value: object, command: str) -> datetime | None:
    if value is None:
        return None
    if type(value) is not str or _HISTORY_INSTANT.fullmatch(value) is None:
        raise CommandPayloadError(f"{command} payload is invalid")
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        instant = None
    # Only the form toISOString() writes back: no day or time the calendar
    # lacks (2026-02-30, year 0), and no 24:00 for the next midnight.
    if instant is None or instant.isoformat(timespec="milliseconds") != value[:-1] + "+00:00":
        raise CommandPayloadError(f"{command} payload is invalid")
    return instant


def _validate_list_history_runs(value: object) -> _ListHistoryRunsPayload:
    command = "list_history_runs"
    if type(value) is not dict or set(value) != {"activity_kind", "since", "until", "after"}:
        raise CommandPayloadError(f"{command} payload is invalid")
    kind = value["activity_kind"]
    after = value["after"]
    if type(kind) is list and len(kind) <= len(HISTORY_ACTIVITY_KINDS):
        kind = tuple(kind)
    if not is_history_activity_filter(kind):
        raise CommandPayloadError(f"{command} payload is invalid")
    if after is not None and (type(after) is not str or _HISTORY_CURSOR.fullmatch(after) is None):
        raise CommandPayloadError(f"{command} payload is invalid")
    since = _history_instant(value["since"], command)
    until = _history_instant(value["until"], command)
    if since is not None and until is not None and since >= until:
        raise CommandPayloadError(f"{command} payload is invalid")
    return _ListHistoryRunsPayload(kind, since, until, after)


def _validate_read_history_run(value: object) -> _ReadHistoryRunPayload:
    command = "read_history_run"
    if type(value) is not dict or set(value) != {"run_token"}:
        raise CommandPayloadError(f"{command} payload is invalid")
    return _ReadHistoryRunPayload(_history_run_token(value["run_token"], command))


def _validate_read_history_items(value: object) -> _ReadHistoryItemsPayload:
    command = "read_history_items"
    if type(value) is not dict or set(value) != {
        "run_token", "after_order", "through_order", "removed_item_count",
    }:
        raise CommandPayloadError(f"{command} payload is invalid")
    run_token = _history_run_token(value["run_token"], command)
    after = value["after_order"]
    through = value["through_order"]
    removed = value["removed_item_count"]
    if type(after) is not int or not 0 <= after <= MAX_JAVASCRIPT_SAFE_INTEGER:
        raise CommandPayloadError(f"{command} payload is invalid")
    # A traversal's first page captures the watermark and the removed count
    # from its start; every later page echoes both and continues inside them.
    if through is None:
        if after != 0 or removed is not None:
            raise CommandPayloadError(f"{command} payload is invalid")
    elif (
        type(through) is not int or not after <= through <= MAX_JAVASCRIPT_SAFE_INTEGER
        or type(removed) is not int or not 0 <= removed <= MAX_JAVASCRIPT_SAFE_INTEGER
    ):
        raise CommandPayloadError(f"{command} payload is invalid")
    return _ReadHistoryItemsPayload(run_token, after, through, removed)


# Notes past this many UTF-16 units are refused at ingress. The store trims and
# judges anything inside it, answering ``note-invalid`` for text it cannot keep.
_NOTE_INGRESS_UNITS = 1024


def _validate_save_history_note(value: object) -> _SaveHistoryNotePayload:
    command = "save_history_note"
    if type(value) is not dict or set(value) != {"run_token", "expected_note", "note"}:
        raise CommandPayloadError(f"{command} payload is invalid")

    def note(field: str) -> str | None:
        text = value[field]
        return None if text is None else _admit_text(text, _NOTE_INGRESS_UNITS, command)

    return _SaveHistoryNotePayload(
        _history_run_token(value["run_token"], command), note("expected_note"), note("note"),
    )


# Locations a list page carries: each holds one display path of up to 32,767
# UTF-16 units, six JSON bytes each at most, so 32 stay under 6.4 MB of the
# 8 MiB response. The ledger's own page is 256.
_LOCATION_PAGE_SIZE = 32
# Leftover files of each kind listed per database; the totals say the rest.
_LEFTOVER_LIMIT = 256
# A location id as the browser holds it: canonical, positive, 64-bit.
_LOCATION_ID = re.compile(r"[1-9][0-9]{0,18}")
# A backup as the listing names it: one file name ending in NamiSync's own
# backup suffix (db/maintenance.py), never a path.
_FILE_NAME_LENGTH = 255
_BACKUP_NAME = re.compile(
    r'[^\\/:*?"<>|\x00-\x1f]+\.(?:archive-|backup-(?:v[1-9][0-9]{0,5}-|g[1-9][0-9]*-)?)[0-9]{8}T[0-9]{12}Z'
)


@dataclass(frozen=True, slots=True)
class _PruneDay:
    key: str
    days: int


def _validate_prune_day(value: object) -> _PruneDay:
    if type(value) is dict and set(value) == {"auto_prune"} and value["auto_prune"] is False:
        return _PruneDay("auto_prune", False)
    if type(value) is not dict or len(value) != 1 or not value.keys() <= {"all_details_days", "changes_days"}:
        raise CommandPayloadError("invalid pruning field")
    key, days = next(iter(value.items()))
    if type(days) is not int or not 1 <= days <= MAX_KEEP_DAYS:
        raise CommandPayloadError("invalid pruning days")
    return _PruneDay(key, days)


@dataclass(frozen=True, slots=True)
class _PruneDays:
    all_details_days: int
    changes_days: int


def _validate_prune_days(value: object) -> _PruneDays:
    if (type(value) is not dict or set(value) != {"all_details_days", "changes_days"}
            or any(type(day) is not int for day in value.values())
            or not 1 <= value["all_details_days"] <= value["changes_days"] <= MAX_KEEP_DAYS):
        raise CommandPayloadError("invalid pruning days")
    return _PruneDays(**value)


def _saved_days(value: SavedSettingsView) -> dict[str, int]:
    if type(value) is not SavedSettingsView:
        raise RuntimeError("invalid saved settings")
    days = {"all_details_days": value.all_details_days, "changes_days": value.changes_days}
    _validate_prune_days(days)
    return days


@dataclass(frozen=True, slots=True)
class _CommitPrune:
    token: str
    enable: tuple[int, int] | None


def _validate_commit_prune(value: object) -> _CommitPrune:
    if (type(value) is not dict or set(value) not in ({"token"}, {"token", "enable"})
            or type(value["token"]) is not str or not _OPAQUE_ID.fullmatch(value["token"])):
        raise CommandPayloadError("invalid prune token")
    days = _validate_prune_days(value["enable"]) if "enable" in value else None
    return _CommitPrune(value["token"], (days.all_details_days, days.changes_days) if days else None)


def _prune_count(value: int) -> int:
    if type(value) is not int or not 0 <= value <= MAX_JAVASCRIPT_SAFE_INTEGER:
        raise RuntimeError("invalid prune count")
    return value


def _prune_counts(result: PruneReview | PruneResult) -> dict[str, object]:
    counts = {}
    for name in ("stage_one", "stage_two"):
        stage = getattr(result, name)
        counts[name] = {"items": _prune_count(stage.items), "runs": _prune_count(stage.runs)}
        if not stage.runs and stage.items:
            raise RuntimeError("invalid prune counts")
    return counts


def _history_direction(remedy, required: bool) -> str | None:
    direction = desktop_history(remedy)
    if required != (direction is not None) or (
        direction is not None and not 1 <= len(direction.encode("utf-16-le")) // 2 <= 1024
    ):
        raise RuntimeError("invalid History direction")
    return direction


def _prune_refusal(error: Exception) -> dict[str, object]:
    # A commit wraps failures before its first write. A review reports them directly.
    cause = error.__cause__ if isinstance(error, PruneRefused) and error.reason == "preparation" else error
    name = f"{type(cause).__module__}.{type(cause).__qualname__}"
    direction = None
    if name == "namisync.db.settings.SettingsFormatError":
        reason, direction = "settings-unavailable", SETTINGS_UNAVAILABLE
    elif name == "namisync.db.history.HistoryIntegrityError" or (
        isinstance(error, PruneRefused) and error.reason == "damaged-run"
    ):
        reason = "damaged-run"
    elif isinstance(error, PruneRefused) and error.remedy and error.remedy.kind == "wait":
        reason = "history-in-use"
    elif isinstance(error, PruneRefused) and error.reason in ("changed", "history-in-use", "history-unavailable", "preparation"):
        reason = error.reason
        direction = _history_direction(error.remedy, reason == "history-unavailable")
    else:
        raise error
    return {"state": "refused", "reason": reason, "direction": direction}


def _location_id(value: object, command: str) -> int:
    if type(value) is str and _LOCATION_ID.fullmatch(value) is not None:
        location_id = int(value)
        if location_id <= MAX_JAVASCRIPT_SAFE_INTEGER:
            return location_id
    raise CommandPayloadError(f"{command} payload is invalid")


def _search_query(value: object, command: str) -> str:
    try:
        if type(value) is str and len(value.encode("utf-8")) <= 65_536:
            return value
    except UnicodeEncodeError as error:
        raise CommandPayloadError(f"{command} payload is invalid") from error
    raise CommandPayloadError(f"{command} payload is invalid")


def _ledger_instance(value: object, command: str) -> str:
    if type(value) is not str or _OPAQUE_ID.fullmatch(value) is None:
        raise CommandPayloadError(f"{command} payload is invalid")
    return value


def _validate_list_locations(value: object) -> _ListLocationsPayload:
    command = "list_locations"
    if type(value) is not dict or "after" not in value:
        raise CommandPayloadError(f"{command} payload is invalid")
    after = value["after"]
    keys = {"after"} if after is None else {"after", "ledger_instance"}
    if set(value) - {"query"} != keys:
        raise CommandPayloadError(f"{command} payload is invalid")
    query = _search_query(value.get("query", ""), command)
    if after is None:
        return _ListLocationsPayload(None, query, None)
    return _ListLocationsPayload(_location_id(after, command), query, _ledger_instance(value["ledger_instance"], command))


def _validate_location_counts(value: object) -> _LocationCountsPayload:
    command = "read_location_counts"
    if type(value) is not dict or set(value) != {"location_id", "ledger_instance"}:
        raise CommandPayloadError(f"{command} payload is invalid")
    return _LocationCountsPayload(
        _location_id(value["location_id"], command), _ledger_instance(value["ledger_instance"], command),
    )


def _validate_location(command: str) -> Callable[[object], _LocationPayload]:
    def validate(value: object) -> _LocationPayload:
        if type(value) is not dict or set(value) != {"location_id"}:
            raise CommandPayloadError(f"{command} payload is invalid")
        return _LocationPayload(_location_id(value["location_id"], command))

    return validate


def _validate_location_commit(command: str) -> Callable[[object], _LocationCommitPayload]:
    def validate(value: object) -> _LocationCommitPayload:
        if type(value) is not dict or set(value) != {"location_id", "token"}:
            raise CommandPayloadError(f"{command} payload is invalid")
        token = value["token"]
        if type(token) is not str or _OPAQUE_ID.fullmatch(token) is None:
            raise CommandPayloadError(f"{command} payload is invalid")
        return _LocationCommitPayload(_location_id(value["location_id"], command), token)

    return validate


def _validate_no_fields(command: str) -> Callable[[object], None]:
    def validate(value: object) -> None:
        if type(value) is not dict or value:
            raise CommandPayloadError(f"{command} payload is invalid")

    return validate


def _validate_delete_file(value: object) -> _DeleteFilePayload:
    if (
        type(value) is not dict or set(value) != {"role", "token"}
        or type(value["role"]) is not str or value["role"] not in ROLES
        or type(value["token"]) is not str or _OPAQUE_ID.fullmatch(value["token"]) is None
    ):
        raise CommandPayloadError("delete_database_file payload is invalid")
    return _DeleteFilePayload(value["role"], value["token"])


def _validate_restore(command: str) -> Callable[[object], _RestorePayload]:
    def validate(value: object) -> _RestorePayload:
        if type(value) is not dict or set(value) != {"role", "backup"}:
            raise CommandPayloadError(f"{command} payload is invalid")
        role, backup = value["role"], value["backup"]
        if (
            type(role) is not str
            or role not in ROLES
            or type(backup) is not str
            or len(backup) > _FILE_NAME_LENGTH
            or _BACKUP_NAME.fullmatch(backup) is None
        ):
            raise CommandPayloadError(f"{command} payload is invalid")
        return _RestorePayload(role, backup)

    return validate


def _task_ids(tasks) -> list[str]:
    # The browser names its own tasks by id; work in this window that no open
    # task shows is only counted.
    return sorted({task.task_id for task in tasks if task.task_id is not None})


def _other_tasks(tasks) -> int:
    return sum(1 for task in tasks if task.task_id is None)


def _location_refusal(error: ForgetRefused | PurgeRefused) -> dict[str, object]:
    return {
        "state": "refused",
        "refusal": error.refusal.value,
        "task_ids": _task_ids(error.tasks),
        "other_tasks": _other_tasks(error.tasks),
        "result": None,
    }


def _location_result(
    rows: int, record,
) -> dict[str, object]:
    return {
        "state": "done",
        "refusal": None,
        "task_ids": [],
        "other_tasks": 0,
        "result": {
            "rows": rows, "history": record.state, "history_direction": desktop_history(record.remedy),
        },
    }


def _guidance_to_wire(guidance: DesktopGuidance, text: str | None) -> list[dict[str, object]]:
    return [{"command": command, "text": line} for command, line in guidance.lines(text)]


def _refusal_to_wire(guidance: DesktopGuidance, contract) -> list[dict[str, object]]:
    return _guidance_to_wire(guidance, guidance.refusal(contract))


def _backup_to_wire(backup) -> dict[str, object]:
    # Only an update's backup names its version; the listing opens no file.
    return {
        "name": backup.path.name, "version": getattr(backup, "version", None),
        "at": backup.at, "size": backup.size, "archive": isinstance(backup, DatabaseArchive),
    }


def _leftovers_to_wire(listing: DatabaseLeftoverListing, shell_rows) -> dict[str, object]:
    folder = ShellPath.local_folder(listing.folder)
    files = listing.files
    temporaries = () if files is None else files.temporaries
    backups = () if files is None else (
        *files.maintenance_backups,
        *sorted(files.archive_backups, key=lambda archive: archive.at, reverse=True),
        *sorted(files.migration_backups, key=lambda backup: (backup.at, backup.path.name), reverse=True),
    )
    return {
        "role": listing.role,
        "state": listing.state,
        "folder": str(listing.folder),
        "name": listing.name,
        "temporary_count": len(temporaries),
        "temporaries": [
            {"name": item.path.name, "kind": item.kind, "size": item.size, "deletion": item.deletion,
             "shell_id": shell_rows.remember({"item": folder.child(item.path.name)})}
            for item in temporaries[:_LEFTOVER_LIMIT]
        ],
        "backup_count": len(backups),
        "backups": [
            {**_backup_to_wire(backup), "deletion": getattr(backup, "deletion", None),
             "shell_id": shell_rows.remember({"item": folder.child(backup.path.name)})}
            for backup in backups[:_LEFTOVER_LIMIT]
        ],
    }


def _unreadable_reason(error: Exception) -> str | None:
    """A bounded code for a database that could not be read, or None if unexpected.

    Each code says what to do next: ``busy`` wait and retry, ``damaged`` keep
    the files, ``admission-refused`` repair the database pair (migrate,
    restore or reset), ``unavailable`` check access to the files. Any other
    admission refusal (a file held locked by another process among them) is
    ``unavailable``, as the database pair's own admission words it: nothing
    there says the files need repair.
    """

    for cls in type(error).__mro__:
        reason = _HISTORY_UNREADABLE_BY_TYPE.get(f"{cls.__module__}.{cls.__qualname__}")
        if reason is not None:
            return reason
    if isinstance(error, (sqlite3.Error, OSError)):
        return "unavailable"
    return None


def _read_database(
    read: Callable[[], tuple[str, object]], field: str, *, ledger: bool = False,
) -> dict[str, object]:
    try:
        state, value = read()
    except Exception as error:
        if ledger and isinstance(error, sqlite3.Error) and is_database_damage(error):
            reason = "damaged"
        else:
            reason = _unreadable_reason(error)
        if reason is None:
            raise
        # No diagnostic text or path crosses: the code says what to do next.
        return {"state": "unreadable", "reason": reason, field: None}
    return {"state": state, "reason": None, field: value}


def _preset_summary_to_wire(value: PresetView) -> dict[str, object]:
    if type(value) is not PresetView:
        raise RuntimeError("presets service returned invalid data")
    value.__post_init__()
    flags = value.flags
    return {
        "name": value.name,
        "folders_key": value.folders_key,
        "source_serial": value.source_serial,
        "target_serial": value.target_serial,
        "root_serial": value.root_serial,
        "kind": value.kind,
        "source": value.source,
        "target": value.target,
        "root": value.root,
        "flags": None if flags is None else {
            "deletion_policy": flags.deletion_policy,
            "trash_on_update": flags.trash_on_update,
            "preserve_created": flags.preserve_created,
            "preserve_acl": flags.preserve_acl,
            "propagate_source_casing": flags.propagate_source_casing,
            "verify_after_execute": flags.verify_after_execute,
            "filter_count": flags.filter_count,
        },
    }


def _presets_to_wire(value: PresetsView, shell_rows) -> dict[str, object]:
    if type(value) is not PresetsView:
        raise RuntimeError("presets service returned invalid data")
    value.__post_init__()
    return {
        "state": value.state,
        "presets": [
            {**_preset_summary_to_wire(item), "shell_id": shell_rows.remember(
                {"item": ShellPath(item.root, item.volumes[0] if item.volumes else None)}
                if item.kind == "inventory" else {
                    "source": ShellPath(item.source, item.volumes[0] if item.volumes else None),
                    "target": ShellPath(item.target, item.volumes[1] if item.volumes else None),
                })}
            for item in value.presets
        ],
    }


def _preset_probe_to_wire(value: PresetProbeView) -> dict[str, object]:
    if type(value) is not PresetProbeView:
        raise RuntimeError("presets service returned invalid data")

    def label(text: str | None) -> str | None:
        # Keep 32 pairs within the small completion even after ASCII escaping.
        return text if text and len(text.encode("utf-16-le")) <= 64 * 2 else None

    return {
        "state": value.state,
        "presets": [
            {
                "name": item.name,
                "folders_key": item.folders_key,
                "source_state": item.source,
                "target_state": item.target,
                "root_state": item.root,
                "source_label": label(item.source_label),
                "target_label": label(item.target_label),
                "root_label": label(item.root_label),
            }
            for item in value.presets
        ],
    }


def _preset_change_to_wire(value: PresetChangeView) -> dict[str, object]:
    """A change's outcome and the preset's name only, so it fits a small completion."""

    if type(value) is not PresetChangeView:
        raise RuntimeError("presets service returned invalid data")
    value.__post_init__()
    return {
        "disposition": value.disposition,
        "reason": value.reason,
        "name": None if value.preset is None else value.preset.name,
        "set_aside": value.set_aside,
    }


def _validate_plan_again(value: object) -> _PlanAgainPayload:
    if type(value) is not dict or set(value) != {
        "task_id",
        "command_id",
        "source_mount",
        "target_mount",
    }:
        raise CommandPayloadError("plan_again payload is invalid")
    task_id = value["task_id"]
    command_id = value["command_id"]
    source_mount = value["source_mount"]
    target_mount = value["target_mount"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or type(command_id) is not str
        or _OPAQUE_ID.fullmatch(command_id) is None
    ):
        raise CommandPayloadError("plan_again payload is invalid")
    for mount in (source_mount, target_mount):
        if mount is not None:
            try:
                LocationCandidate.literal(mount)
            except (TypeError, ValueError) as error:
                raise CommandPayloadError(
                    "plan_again payload is invalid"
                ) from error
    return _PlanAgainPayload(
        task_id,
        command_id,
        source_mount,
        target_mount,
    )


def _validate_replace_task(value: object) -> _ReplaceTaskPayload:
    def required(admitted: bool) -> None:
        if not admitted:
            raise CommandPayloadError("replace_task payload is invalid")

    required(type(value) is dict and set(value) == {
        "command_id", "task_id", "session_id", "setup", "accept_loss",
    })
    for name, shape in (
        ("task_id", _TASK_ID), ("session_id", _OPAQUE_ID), ("command_id", _OPAQUE_ID),
    ):
        required(type(value[name]) is str and shape.fullmatch(value[name]) is not None)
    required(type(value["accept_loss"]) is bool)
    setup = value["setup"]
    ids = options = None
    if setup is not None:
        required(type(setup) is dict and set(setup) in (
            {"source_id", "target_id", "options"}, {"root_id"},
        ))
        names = ("root_id",) if "root_id" in setup else ("source_id", "target_id")
        ids = tuple(setup[name] for name in names)
        required(all(
            type(item) is str and _SLOT_ID.fullmatch(item) is not None for item in ids
        ))
        if "options" in setup:
            options = _validate_setup_options(setup["options"], "replace_task")
    return _ReplaceTaskPayload(
        value["task_id"], value["session_id"], value["command_id"],
        ids, options, value["accept_loss"],
    )


def _validate_open_plan_view(value: object) -> _OpenPlanViewPayload:
    if type(value) is not dict or set(value) != {"task_id"}:
        raise CommandPayloadError("open_plan_view payload is invalid")
    task_id = value["task_id"]
    if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
        raise CommandPayloadError("open_plan_view payload is invalid")
    return _OpenPlanViewPayload(task_id)


@dataclass(frozen=True, slots=True)
class _AdoptionDismissal:
    task_id: str
    request_id: str
    review_id: str


@dataclass(frozen=True, slots=True)
class _AdoptionReview(_AdoptionDismissal):
    node_id: str | None


@dataclass(frozen=True, slots=True)
class _AdoptionCommit:
    task_id: str
    request_id: str
    token: str
    direction: str


def _valid_adoption_task(value: object) -> bool:
    return (type(value) is dict and type(value.get("task_id")) is str and _TASK_ID.fullmatch(value["task_id"]) is not None
            and type(value.get("request_id")) is str and _OPAQUE_ID.fullmatch(value["request_id"]) is not None)


def _valid_adoption_review(value: object) -> bool:
    return (_valid_adoption_task(value) and type(value.get("review_id")) is str
            and _OPAQUE_ID.fullmatch(value["review_id"]) is not None)


def _validate_adoption_dismissal(value: object) -> _AdoptionDismissal:
    if not _valid_adoption_review(value) or set(value) != {"task_id", "request_id", "review_id"}:
        raise CommandPayloadError("dismiss_adoption payload is invalid")
    return _AdoptionDismissal(**value)


def _validate_adoption_review(value: object) -> _AdoptionReview:
    if (not _valid_adoption_review(value) or set(value) != {"task_id", "request_id", "node_id", "review_id"}
            or value["node_id"] is not None and (
                type(value["node_id"]) is not str or not re.fullmatch(r"node-[0-9a-f]{32}", value["node_id"]))):
        raise CommandPayloadError("review_adoption payload is invalid")
    return _AdoptionReview(**value)


def _validate_adoption_commit(value: object) -> _AdoptionCommit:
    if (not _valid_adoption_task(value) or set(value) != {"task_id", "request_id", "token", "direction"}
            or type(value["token"]) is not str or not _OPAQUE_ID.fullmatch(value["token"])
            or value["direction"] not in ("a-to-b", "b-to-a")):
        raise CommandPayloadError("commit_adoption payload is invalid")
    return _AdoptionCommit(**value)


@dataclass(frozen=True, slots=True)
class _StorageUpdate:
    task_id: str
    expected_revision: int
    sort_column: str
    sort_direction: str
    focus_node_id: str | None


def _validate_update_storage(value: object) -> _StorageUpdate:
    if type(value) is not dict or set(value) != {
        "task_id", "expected_revision", "sort_column", "sort_direction", "focus_node_id",
    }:
        raise CommandPayloadError("Storage view is invalid")
    focus = value["focus_node_id"]
    if (type(value["task_id"]) is not str or not _TASK_ID.fullmatch(value["task_id"])
            or not _is_javascript_safe_integer(value["expected_revision"]) or value["expected_revision"] < 0
            or value["sort_column"] not in STORAGE_COLUMNS
            or value["sort_direction"] not in ("ascending", "descending")
            or focus is not None and (type(focus) is not str or not re.fullmatch(r"node-[0-9a-f]{32}", focus))):
        raise CommandPayloadError("Storage gesture is invalid")
    return _StorageUpdate(**value)


@dataclass(frozen=True, slots=True)
class _ComparisonUpdate:
    task_id: str
    expected_revision: int
    search_query: str
    filters: frozenset[str]
    sort_column: str
    sort_direction: str
    collapse_node_id: str | None
    collapsed: bool | None
    focus_node_id: str | None


def _validate_update_comparison(value: object) -> _ComparisonUpdate:
    if type(value) is not dict or "focus_node_id" not in value or value.get("sort_column") not in COMPARISON_COLUMNS:
        raise CommandPayloadError("comparison view is invalid")
    common = value.copy()
    focus = common.pop("focus_node_id")
    if focus is not None and (type(focus) is not str or not re.fullmatch(r"node-[0-9a-f]{32}", focus)):
        raise CommandPayloadError("comparison folder is invalid")
    common["sort_column"] = "filename"
    view = _validate_update_tree_view(common, frozenset(COMPARISON_FILTERS), "update_comparison_view")
    return _ComparisonUpdate(view.task_id, view.expected_revision, view.search_query, view.filters,
                             value["sort_column"], view.sort_direction.value,
                             view.collapse_node_id, view.collapsed, focus)


def _validate_update_inventory_view(value: object) -> _UpdatePlanViewPayload:
    return _validate_update_tree_view(value, INVENTORY_FILTERS, "update_inventory_view")


def _validate_update_plan_view(value: object) -> _UpdatePlanViewPayload:
    return _validate_update_tree_view(value, PLAN_FILTERS, "update_plan_view")


def _validate_update_tree_view(value: object, allowed_filters: frozenset[str], command: str) -> _UpdatePlanViewPayload:
    expected_keys = {
        "task_id",
        "expected_revision",
        "search_query",
        "filters",
        "sort_column",
        "sort_direction",
        "collapse_node_id",
        "collapsed",
    }
    if type(value) is not dict or set(value) != expected_keys:
        raise CommandPayloadError(f"{command} payload is invalid")
    task_id = value["task_id"]
    expected_revision = value["expected_revision"]
    search_query = _search_query(value["search_query"], command)
    filters = value["filters"]
    collapse_node_id = value["collapse_node_id"]
    collapsed = value["collapsed"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or not _is_javascript_safe_integer(expected_revision)
        or expected_revision < 0
        or type(filters) is not list
        or len(filters) > len(allowed_filters)
        or any(type(item) is not str or item not in allowed_filters for item in filters)
        or len(filters) != len(set(filters))
        or collapse_node_id is not None
        and (
            type(collapse_node_id) is not str
            or re.fullmatch(r"node-[0-9a-f]{32}", collapse_node_id) is None
        )
        or collapsed is not None and type(collapsed) is not bool
        or (collapse_node_id is None) != (collapsed is None)
    ):
        raise CommandPayloadError(f"{command} payload is invalid")
    try:
        sort_column = PlanSortColumn(value["sort_column"])
        sort_direction = SortDirection(value["sort_direction"])
        if sort_column is PlanSortColumn.PATH and sort_direction is not SortDirection.ASCENDING:
            raise ValueError
    except (TypeError, ValueError, UnicodeError) as error:
        raise CommandPayloadError(f"{command} payload is invalid") from error
    return _UpdatePlanViewPayload(
        task_id,
        expected_revision,
        search_query,
        frozenset(filters),
        sort_column,
        sort_direction,
        collapse_node_id,
        collapsed,
    )


def _validate_inventory_window(value: object) -> _InventoryWindowPayload:
    if type(value) is not dict:
        raise CommandPayloadError("get_inventory_window payload is invalid")
    anchor_node_id = value.get("anchor_node_id")
    if anchor_node_id is not None and (
        type(anchor_node_id) is not str or re.fullmatch(r"node-[0-9a-f]{32}", anchor_node_id) is None
    ):
        raise CommandPayloadError("get_inventory_window anchor is invalid")
    window = _validate_plan_window({key: item for key, item in value.items() if key != "anchor_node_id"})
    return _InventoryWindowPayload(window.task_id, window.expected_revision, window.offset,
                                   window.limit, anchor_node_id)


def _validate_plan_window(value: object) -> _PlanWindowPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "expected_revision", "offset", "limit"
    }:
        raise CommandPayloadError("get_plan_window payload is invalid")
    task_id = value["task_id"]
    expected_revision = value["expected_revision"]
    offset = value["offset"]
    limit = value["limit"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or not _is_javascript_safe_integer(expected_revision)
        or expected_revision < 0
        or not _is_javascript_safe_integer(offset)
        or offset < 0
        or type(limit) is not int
        or not 1 <= limit <= 256
    ):
        raise CommandPayloadError("get_plan_window payload is invalid")
    return _PlanWindowPayload(task_id, expected_revision, offset, limit)


def _validate_plan_detail(value: object) -> _PlanDetailPayload:
    if type(value) is not dict or set(value) != {"task_id", "expected_revision", "node_id"}:
        raise CommandPayloadError("get_plan_detail payload is invalid")
    task_id, revision, node_id = value["task_id"], value["expected_revision"], value["node_id"]
    if (type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
            or not _is_javascript_safe_integer(revision) or revision < 0
            or type(node_id) is not str or re.fullmatch(r"node-[0-9a-f]{32}", node_id) is None):
        raise CommandPayloadError("get_plan_detail payload is invalid")
    return _PlanDetailPayload(task_id, revision, node_id)


def _validate_inventory_detail(value: object) -> _InventoryDetailPayload:
    if type(value) is not dict or set(value) != {"task_id", "expected_revision", "node_id"}:
        raise CommandPayloadError("get_inventory_detail payload is invalid")
    task_id, revision, node_id = value["task_id"], value["expected_revision"], value["node_id"]
    if (type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
            or not _is_javascript_safe_integer(revision) or revision < 0
            or type(node_id) is not str or re.fullmatch(r"node-[0-9a-f]{32}", node_id) is None):
        raise CommandPayloadError("get_inventory_detail payload is invalid")
    return _InventoryDetailPayload(task_id, revision, node_id)


def _validate_inventory_selection(value: object) -> _InventorySelectionPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "request_id", "expected_revision", "node_id", "selected",
    }:
        raise CommandPayloadError("set_inventory_selection payload is invalid")
    task_id, request_id = value["task_id"], value["request_id"]
    revision, node_id, selected = value["expected_revision"], value["node_id"], value["selected"]
    if (type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
            or type(request_id) is not str or _OPAQUE_ID.fullmatch(request_id) is None
            or not _is_javascript_safe_integer(revision) or revision < 0
            or type(selected) is not bool
            or (node_id is not None and (type(node_id) is not str
                or re.fullmatch(r"node-[0-9a-f]{32}", node_id) is None))):
        raise CommandPayloadError("set_inventory_selection payload is invalid")
    return _InventorySelectionPayload(task_id, request_id, revision, node_id, selected)


def _validate_inventory_highlighted_selection(value: object) -> _InventoryHighlightedSelectionPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "request_id", "expected_revision", "expected_highlight_revision", "selected",
    }:
        raise CommandPayloadError("set_inventory_highlighted_selection payload is invalid")
    revision = value["expected_highlight_revision"]
    if not _is_javascript_safe_integer(revision) or revision < 0:
        raise CommandPayloadError("set_inventory_highlighted_selection payload is invalid")
    selection = _validate_inventory_selection({key: item for key, item in value.items()
        if key != "expected_highlight_revision"} | {"node_id": None})
    return _InventoryHighlightedSelectionPayload(selection.task_id, selection.request_id,
        selection.expected_revision, revision, selection.selected)


def _validate_inventory_refresh(value: object) -> _InventoryRefreshPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "request_id", "command_id", "expected_revision", "node_id",
    }:
        raise CommandPayloadError("refresh_inventory payload is invalid")
    task_id, request_id, command_id = value["task_id"], value["request_id"], value["command_id"]
    revision, node_id = value["expected_revision"], value["node_id"]
    if (type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
            or any(type(identifier) is not str or _OPAQUE_ID.fullmatch(identifier) is None
                   for identifier in (request_id, command_id))
            or not _is_javascript_safe_integer(revision) or revision < 0
            or (node_id is not None and (type(node_id) is not str
                or re.fullmatch(r"node-[0-9a-f]{32}", node_id) is None))):
        raise CommandPayloadError("refresh_inventory payload is invalid")
    return _InventoryRefreshPayload(task_id, request_id, command_id, revision, node_id)


def _validate_execution_detail(value: object) -> _ExecutionDetailPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "operation_id", "expected_execution_revision"
    }:
        raise CommandPayloadError("get_execution_detail payload is invalid")
    task_id = value["task_id"]
    operation_id = value["operation_id"]
    expected_revision = value["expected_execution_revision"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or type(operation_id) is not str
        or _OPAQUE_ID.fullmatch(operation_id) is None
        or not _is_javascript_safe_integer(expected_revision)
        or expected_revision < 0
    ):
        raise CommandPayloadError("get_execution_detail payload is invalid")
    return _ExecutionDetailPayload(task_id, operation_id, expected_revision)


def _validate_plan_move_reveal(value: object) -> _PlanAnchorPayload:
    if type(value) is not dict or set(value) != {"task_id", "expected_revision", "node_id"}:
        raise CommandPayloadError("reveal_plan_move payload is invalid")
    return _validate_plan_anchor(value)


def _validate_inventory_anchor(value: object) -> _InventoryAnchorPayload:
    if type(value) is not dict or set(value) != {"task_id", "session_id", "expected_revision", "item_id"}:
        raise CommandPayloadError("get_inventory_anchor payload is invalid")
    if (type(value["task_id"]) is not str or _TASK_ID.fullmatch(value["task_id"]) is None
            or type(value["session_id"]) is not str or _OPAQUE_ID.fullmatch(value["session_id"]) is None
            or not _is_javascript_safe_integer(value["expected_revision"]) or value["expected_revision"] < 0
            or type(value["item_id"]) is not str or not value["item_id"]):
        raise CommandPayloadError("get_inventory_anchor payload is invalid")
    try:
        if len(value["item_id"].encode("utf-8")) > 1_024:
            raise CommandPayloadError("get_inventory_anchor item exceeds its bound")
    except UnicodeEncodeError as error:
        raise CommandPayloadError("get_inventory_anchor item is invalid") from error
    return _InventoryAnchorPayload(value["task_id"], value["session_id"], value["expected_revision"], value["item_id"])


def _validate_plan_anchor(value: object) -> _PlanAnchorPayload | _PlanOperationAnchorPayload:
    if type(value) is dict and set(value) == {
        "task_id", "session_id", "expected_revision", "operation_id"
    }:
        if (
            type(value["task_id"]) is not str
            or _TASK_ID.fullmatch(value["task_id"]) is None
            or not _is_javascript_safe_integer(value["expected_revision"])
            or value["expected_revision"] < 0
            or type(value["session_id"]) is not str
            or _OPAQUE_ID.fullmatch(value["session_id"]) is None
            or type(value["operation_id"]) is not str
            or _OPAQUE_ID.fullmatch(value["operation_id"]) is None
        ):
            raise CommandPayloadError("get_plan_anchor payload is invalid")
        return _PlanOperationAnchorPayload(
            value["task_id"], value["session_id"],
            value["expected_revision"], value["operation_id"],
        )
    if type(value) is not dict or set(value) != {
        "task_id", "expected_revision", "node_id"
    }:
        raise CommandPayloadError("get_plan_anchor payload is invalid")
    task_id = value["task_id"]
    expected_revision = value["expected_revision"]
    node_id = value["node_id"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or not _is_javascript_safe_integer(expected_revision)
        or expected_revision < 0
        or type(node_id) is not str
        or re.fullmatch(r"node-[0-9a-f]{32}", node_id) is None
    ):
        raise CommandPayloadError("get_plan_anchor payload is invalid")
    return _PlanAnchorPayload(task_id, expected_revision, node_id)


def _validate_mutate_plan_selection(value: object) -> _MutatePlanSelectionPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "command_id", "expected_selection_revision", "expected_view_revision", "node_id", "selected"
    }:
        raise CommandPayloadError("mutate_plan_selection payload is invalid")
    task_id = value["task_id"]
    command_id = value["command_id"]
    expected_revision = value["expected_selection_revision"]
    expected_view_revision = value["expected_view_revision"]
    node_id = value["node_id"]
    selected = value["selected"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or type(command_id) is not str
        or _OPAQUE_ID.fullmatch(command_id) is None
        or not _is_javascript_safe_integer(expected_revision)
        or expected_revision < 0
        or not _is_javascript_safe_integer(expected_view_revision)
        or expected_view_revision < 0
        or type(node_id) is not str
        or re.fullmatch(r"node-[0-9a-f]{32}", node_id) is None
        or type(selected) is not bool
    ):
        raise CommandPayloadError("mutate_plan_selection payload is invalid")
    return _MutatePlanSelectionPayload(
        task_id, command_id, expected_revision, expected_view_revision, node_id, selected
    )


def _validate_mutate_plan_scope(value: object) -> _MutatePlanScopePayload:
    if type(value) is not dict or set(value) != {
        "task_id", "command_id", "expected_view_revision",
        "expected_selection_revision", "selected",
    }:
        raise CommandPayloadError("mutate_plan_scope payload is invalid")
    task_id = value["task_id"]
    command_id = value["command_id"]
    view_revision = value["expected_view_revision"]
    selection_revision = value["expected_selection_revision"]
    selected = value["selected"]
    if (
        type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
        or type(command_id) is not str or _OPAQUE_ID.fullmatch(command_id) is None
        or not _is_javascript_safe_integer(view_revision) or view_revision < 0
        or not _is_javascript_safe_integer(selection_revision) or selection_revision < 0
        or type(selected) is not bool
    ):
        raise CommandPayloadError("mutate_plan_scope payload is invalid")
    return _MutatePlanScopePayload(
        task_id, command_id, view_revision, selection_revision, selected
    )


def _validate_mutate_plan_highlight(value: object) -> _MutatePlanHighlightPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "expected_view_revision", "expected_highlight_revision",
        "gesture", "node_id",
    }:
        raise CommandPayloadError("mutate_plan_highlight payload is invalid")
    task_id = value["task_id"]
    view_revision = value["expected_view_revision"]
    highlight_revision = value["expected_highlight_revision"]
    gesture = value["gesture"]
    node_id = value["node_id"]
    endpoint_gestures = {"replace", "toggle", "extend", "add-range"}
    if (
        type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
        or not _is_javascript_safe_integer(view_revision) or view_revision < 0
        or not _is_javascript_safe_integer(highlight_revision) or highlight_revision < 0
        or type(gesture) is not str
        or gesture not in endpoint_gestures | {"clear"}
        or (
            gesture in endpoint_gestures
            and (type(node_id) is not str or re.fullmatch(r"node-[0-9a-f]{32}", node_id) is None)
        )
        or (gesture == "clear" and node_id is not None)
    ):
        raise CommandPayloadError("mutate_plan_highlight payload is invalid")
    return _MutatePlanHighlightPayload(
        task_id, view_revision, highlight_revision, gesture, node_id
    )


def _validate_mutate_plan_highlighted_selection(
    value: object,
) -> _MutatePlanHighlightedSelectionPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "command_id", "expected_view_revision",
        "expected_highlight_revision", "expected_selection_revision", "selected",
    }:
        raise CommandPayloadError(
            "mutate_plan_highlighted_selection payload is invalid"
        )
    task_id = value["task_id"]
    command_id = value["command_id"]
    view_revision = value["expected_view_revision"]
    highlight_revision = value["expected_highlight_revision"]
    selection_revision = value["expected_selection_revision"]
    selected = value["selected"]
    if (
        type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
        or type(command_id) is not str or _OPAQUE_ID.fullmatch(command_id) is None
        or not _is_javascript_safe_integer(view_revision) or view_revision < 0
        or not _is_javascript_safe_integer(highlight_revision) or highlight_revision < 0
        or not _is_javascript_safe_integer(selection_revision) or selection_revision < 0
        or type(selected) is not bool
    ):
        raise CommandPayloadError(
            "mutate_plan_highlighted_selection payload is invalid"
        )
    return _MutatePlanHighlightedSelectionPayload(
        task_id, command_id, view_revision, highlight_revision,
        selection_revision, selected,
    )


def _validate_start_execution(value: object) -> _StartExecutionPayload:
    if type(value) is not dict or set(value) != {
        "task_id",
        "request_id",
        "command_id",
        "expected_revision",
        "destructive_acknowledged",
    }:
        raise CommandPayloadError("start_execution payload is invalid")
    task_id = value["task_id"]
    request_id = value["request_id"]
    command_id = value["command_id"]
    expected_revision = value["expected_revision"]
    acknowledged = value["destructive_acknowledged"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or type(request_id) is not str
        or _OPAQUE_ID.fullmatch(request_id) is None
        or type(command_id) is not str
        or _OPAQUE_ID.fullmatch(command_id) is None
        or not _is_javascript_safe_integer(expected_revision)
        or expected_revision < 0
        or type(acknowledged) is not bool
    ):
        raise CommandPayloadError("start_execution payload is invalid")
    return _StartExecutionPayload(
        task_id, request_id, command_id, expected_revision, acknowledged
    )


def _validate_start_inventory_integrity(value: object) -> _StartInventoryIntegrityPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "request_id", "command_id", "expected_revision", "mode", "accept_current_evidence", "scope"
    }:
        raise CommandPayloadError("start_inventory_integrity payload is invalid")
    task_id, request_id, command_id = value["task_id"], value["request_id"], value["command_id"]
    revision, mode, accepted = value["expected_revision"], value["mode"], value["accept_current_evidence"]
    scope = value["scope"]
    if (type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None
            or type(request_id) is not str or _OPAQUE_ID.fullmatch(request_id) is None
            or type(command_id) is not str or _OPAQUE_ID.fullmatch(command_id) is None
            or not _is_javascript_safe_integer(revision) or revision < 0
            or type(mode) is not str or mode not in {"baseline", "verify", "rebaseline"}
            or type(accepted) is not bool or (mode == "rebaseline" and not accepted)
            or type(scope) is not str or scope not in {"selected", "copied"}
            or (scope == "copied" and mode != "verify")):
        raise CommandPayloadError("start_inventory_integrity payload is invalid")
    return _StartInventoryIntegrityPayload(task_id, request_id, command_id, revision, mode, accepted, scope)


def _validate_control_execution(value: object) -> _ControlExecutionPayload:
    if type(value) is not dict or set(value) != {
        "task_id", "session_id", "action"
    }:
        raise CommandPayloadError("control_execution payload is invalid")
    task_id = value["task_id"]
    session_id = value["session_id"]
    action = value["action"]
    if (
        type(task_id) is not str
        or _TASK_ID.fullmatch(task_id) is None
        or type(session_id) is not str
        or _OPAQUE_ID.fullmatch(session_id) is None
        or type(action) is not str
        or action not in {"pause", "resume", "cancel"}
    ):
        raise CommandPayloadError("control_execution payload is invalid")
    return _ControlExecutionPayload(task_id, session_id, action)


def _validate_cancel_task_session(value: object) -> _CancelTaskSessionPayload:
    if (
        type(value) is not dict or set(value) != {"task_id", "session_id"}
        or type(value["task_id"]) is not str or not _TASK_ID.fullmatch(value["task_id"])
        or type(value["session_id"]) is not str or not _OPAQUE_ID.fullmatch(value["session_id"])
    ):
        raise CommandPayloadError("cancel_task_session payload is invalid")
    return _CancelTaskSessionPayload(**value)


def _validate_control_all_tasks(value: object) -> _ControlAllTasksPayload:
    if type(value) is not dict or set(value) != {"action"}:
        raise CommandPayloadError("control_all_tasks payload is invalid")
    action = value["action"]
    if type(action) is not str or action not in _BULK_CONTROL_COUNTS:
        raise CommandPayloadError("control_all_tasks payload is invalid")
    return _ControlAllTasksPayload(action)


def _validate_create_task(value: object) -> _CreateTaskPayload:
    if not isinstance(value, dict) or set(value) != {"command_id"}:
        raise CommandPayloadError("create_task payload is invalid")
    command_id = value["command_id"]
    if type(command_id) is not str or _OPAQUE_ID.fullmatch(command_id) is None:
        raise CommandPayloadError("create_task payload is invalid")
    return _CreateTaskPayload(command_id)


def _validate_read_task_snapshot(value: object) -> _ReadTaskSnapshotPayload:
    if (
        type(value) is not dict or set(value) != {"task_id", "session_id", "after_revision"}
        or type(value["task_id"]) is not str or not _TASK_ID.fullmatch(value["task_id"])
        or type(value["session_id"]) is not str or not _OPAQUE_ID.fullmatch(value["session_id"])
        or (value["after_revision"] is not None and not _is_javascript_safe_integer(value["after_revision"]))
    ):
        raise CommandPayloadError("read_task_snapshot payload is invalid")
    return _ReadTaskSnapshotPayload(**value)


def _validate_close_task(value: object) -> _CloseTaskPayload:
    if not isinstance(value, dict) or set(value) != {"task_id", "session_id"}:
        raise CommandPayloadError("close_task payload is invalid")
    task_id = value["task_id"]
    session_id = value["session_id"]
    if type(task_id) is not str or _TASK_ID.fullmatch(task_id) is None:
        raise CommandPayloadError("close_task payload is invalid")
    if session_id is not None and (
        type(session_id) is not str or _OPAQUE_ID.fullmatch(session_id) is None
    ):
        raise CommandPayloadError("close_task payload is invalid")
    return _CloseTaskPayload(task_id, session_id)


def _validate_close_tasks(value: object) -> _CloseTasksPayload:
    if (
        type(value) is not dict or set(value) != {"tasks"}
        or type(value["tasks"]) is not list
        or not 1 <= len(value["tasks"]) <= TASK_EFFECT_CAPACITY
        or not all(
            type(item) is dict and set(item) == {"task_id", "session_id"}
            and type(item["task_id"]) is str and _TASK_ID.fullmatch(item["task_id"])
            and (item["session_id"] is None or (
                type(item["session_id"]) is str and _OPAQUE_ID.fullmatch(item["session_id"])))
            for item in value["tasks"]
        )
        or len({item["task_id"] for item in value["tasks"]}) != len(value["tasks"])
    ):
        raise CommandPayloadError("close_tasks payload is invalid")
    return _CloseTasksPayload(tuple(
        (item["task_id"], item["session_id"]) for item in value["tasks"]
    ))


def _validate_release_terminal_session(
    value: object,
) -> _ReleaseTerminalSessionPayload:
    if (
        type(value) is not dict or set(value) != {"task_id", "session_id", "terminal_revision"}
        or type(value["task_id"]) is not str or not _TASK_ID.fullmatch(value["task_id"])
        or type(value["session_id"]) is not str or not _OPAQUE_ID.fullmatch(value["session_id"])
        or not _is_javascript_safe_integer(value["terminal_revision"]) or not value["terminal_revision"]
    ):
        raise CommandPayloadError("release_terminal_session payload is invalid")
    return _ReleaseTerminalSessionPayload(**value)


def _validate_setup_defaults_patch(value: object) -> SemanticSettingsPatchView:
    command = "commit_setup_defaults"
    if type(value) is not dict or set(value) != {"patch"}:
        raise CommandPayloadError(f"{command} payload is invalid")
    patch = value["patch"]
    allowed = {
        "filters", "deletion_policy", "trash_on_update", "preserve_created",
        "preserve_acl", "propagate_source_casing", "verify_after_execute",
    }
    if type(patch) is not dict or not patch or not set(patch) <= allowed:
        raise CommandPayloadError(f"{command} payload is invalid")
    admitted = dict(patch)
    if "filters" in patch:
        filters = patch["filters"]
        if type(filters) is not list or len(filters) > 64:
            raise CommandPayloadError(f"{command} payload is invalid")
        try:
            sizes = [len(item.encode("utf-8")) for item in filters if type(item) is str]
        except UnicodeError as error:
            raise CommandPayloadError(f"{command} payload is invalid") from error
        if (len(sizes) != len(filters) or any(size == 0 or size > 1024 for size in sizes)
                or sum(sizes) > 16384):
            raise CommandPayloadError(f"{command} payload is invalid")
        admitted["filters"] = tuple(filters)
    if any(value is None for value in admitted.values()):
        raise CommandPayloadError(f"{command} payload is invalid")
    try:
        return SemanticSettingsPatchView(**admitted)
    except (TypeError, ValueError, UnicodeError) as error:
        raise CommandPayloadError(f"{command} payload is invalid") from error


def _validate_setup_options(value: object, command: str) -> SetupOptionsView:
    if type(value) is not dict or set(value) != {
        "filters",
        "deletion_policy",
        "trash_on_update",
        "preservation",
        "propagate_source_casing",
        "verify_after_execute",
    }:
        raise CommandPayloadError(f"{command} payload is invalid")
    filters = value["filters"]
    preservation = value["preservation"]
    if (
        type(filters) is not list
        or not all(type(pattern) is str for pattern in filters)
        or type(preservation) is not dict
        or set(preservation) != {
            "preserve_ads",
            "preserve_created",
            "preserve_acl",
        }
    ):
        raise CommandPayloadError(f"{command} payload is invalid")
    try:
        return SetupOptionsView(
            tuple(filters),
            value["deletion_policy"],
            value["trash_on_update"],
            PreservationSettingsView(
                preservation["preserve_ads"],
                preservation["preserve_created"],
                preservation["preserve_acl"],
            ),
            value["propagate_source_casing"],
            value["verify_after_execute"],
        )
    except (TypeError, ValueError, UnicodeError) as error:
        raise CommandPayloadError(f"{command} payload is invalid") from error


def _validate_location_candidate(value: object) -> LocationCandidate:
    if type(value) is not dict or "kind" not in value:
        raise CommandPayloadError("admit_location payload is invalid")
    kind = value["kind"]
    selected_mount = value.get("selected_mount")
    try:
        if kind == "literal_path" and set(value) == {
            "kind",
            "path",
            "selected_mount",
        }:
            return LocationCandidate.literal(
                value["path"],
                selected_mount=selected_mount,
            )
        if kind == "remembered_location" and set(value) == {
            "kind",
            "location_id",
            "selected_mount",
            "ledger_instance",
        }:
            location_id = value["location_id"]
            if (
                type(location_id) is not str
                or not location_id.isascii()
                or not location_id.isdecimal()
                or str(int(location_id)) != location_id
                or int(location_id) < 1
                or int(location_id) > (1 << 63) - 1
            ):
                raise ValueError("remembered location id is invalid")
            if value["ledger_instance"] is None:
                raise ValueError("remembered location names no ledger")
            return LocationCandidate.remembered(
                int(location_id),
                selected_mount=selected_mount,
                ledger_instance=value["ledger_instance"],
            )
    except (TypeError, ValueError, UnicodeError) as error:
        raise CommandPayloadError("admit_location payload is invalid") from error
    raise CommandPayloadError("admit_location payload is invalid")


@contextmanager
def _lapsed_choices(**candidates: LocationCandidate) -> Iterator[None]:
    """Ask for a new choice after a drive swap or replacement of a remembered ledger."""

    try:
        yield
    except LiteralLocationChanged as error:
        for purpose, candidate in candidates.items():
            if candidate == error.candidate:
                raise FolderChoiceChangedError(purpose) from error
        raise
    except RememberedLocationReplaced as error:
        raise SlotUnavailableError(purposes=tuple(
            purpose for purpose, candidate in candidates.items()
            if candidate.ledger_instance == error.ledger_instance
        )) from error


def _admit_candidate(
    service: CommandService, candidate: LocationCandidate,
) -> LocationCandidateResult:
    with _lapsed_choices():
        return service.admit_location_candidate(candidate)


def _admit_location_choice(
    purpose: str,
    candidate: LocationCandidate,
    service: CommandService,
    slots: FolderSlotAuthority,
    shell_rows: ShellRows,
    *,
    admitted: LocationCandidateResult | None = None,
    allow_continuation: bool = False,
) -> dict[str, object]:
    result = (
        _admit_candidate(service, candidate)
        if admitted is None
        else admitted
    )
    if type(result) is not LocationCandidateResult:
        raise RuntimeError("location service returned invalid data")
    choice_id = None
    continuation_id = None
    display = result.root_path
    if result.state is LocationCandidateState.RESOLVED:
        assert result.root_path is not None
        if candidate.path is not None:
            assert result.binding is not None
            candidate = replace(candidate, expected_location=(
                result.binding.volume_id, result.binding.volume_relative_path,
            ))
        stored = slots.store(
            candidate,
            purpose=purpose,
            display=result.root_path,
        )
        if (
            type(stored) is not tuple
            or len(stored) != 2
            or type(stored[0]) is not str
            or _SLOT_ID.fullmatch(stored[0]) is None
            or type(stored[1]) is not str
        ):
            raise RuntimeError("folder slot authority returned invalid data")
        choice_id, stored_display = stored
        if stored_display != result.root_path:
            raise RuntimeError("folder slot authority changed location display")
        if purpose in ("source", "target"):
            binding = result.binding
            shell_rows.remember({purpose: ShellPath(stored_display, binding.volume_id, binding.selected_mount)}, choice_id)
    elif result.state is LocationCandidateState.AMBIGUOUS and allow_continuation:
        display = candidate.path

        def admit_response(
            slot_id: str,
            retained: dict[str, object],
        ) -> object:
            from .bridge import snapshot_bridge_response_result

            admitted = snapshot_bridge_response_result(
                {
                    "continuation": retained,
                    "response": _location_choice_wire(
                        purpose, result, None, slot_id, display
                    ),
                },
                "0" * 32,
            )
            if type(admitted) is not dict or set(admitted) != {
                "continuation", "response",
            }:
                raise RuntimeError(
                    "bridge response admission returned invalid continuation state"
                )
            return admitted["continuation"]

        continuation_id = slots.store_continuation(
            candidate,
            result,
            purpose=purpose,
            admit=admit_response,
        )
    location_id = (
        result.binding.location_id
        if result.binding is not None
        else candidate.location_id
    )
    return _location_choice_wire(
        purpose, result, choice_id, continuation_id, display, location_id
    )


def _location_choice_wire(
    purpose: str,
    result: LocationCandidateResult,
    choice_id: str | None,
    continuation_id: str | None,
    display: str | None,
    location_id: int | None = None,
) -> dict[str, object]:
    return {
        "purpose": purpose,
        "state": result.state.value,
        "choice_id": choice_id,
        "continuation_id": continuation_id,
        "display": display,
        "location_id": None if location_id is None else str(location_id),
        "candidates": list(result.candidates),
        "detail": result.detail,
    }


def _changed_location_choice(
    purpose: str,
    result: LocationCandidateResult,
) -> dict[str, object]:
    return {
        "purpose": purpose,
        "state": "changed",
        "choice_id": None,
        "continuation_id": None,
        "display": result.root_path,
        "location_id": (
            None
            if result.binding is None or result.binding.location_id is None
            else str(result.binding.location_id)
        ),
        "candidates": list(result.candidates),
        "detail": result.detail or "The selected volume identity changed.",
    }


def _setup_options_to_wire(value: SetupOptionsView) -> dict[str, object]:
    if type(value) is not SetupOptionsView:
        raise RuntimeError("Setup authority returned invalid options")
    value.__post_init__()
    return {
        "filters": list(value.filters),
        "deletion_policy": value.deletion_policy,
        "trash_on_update": value.trash_on_update,
        "preservation": {
            "preserve_ads": value.preservation.preserve_ads,
            "preserve_created": value.preservation.preserve_created,
            "preserve_acl": value.preservation.preserve_acl,
        },
        "propagate_source_casing": value.propagate_source_casing,
        "verify_after_execute": value.verify_after_execute,
    }


def _setup_options_signature(value: SetupOptionsView) -> tuple[object, ...]:
    """Project complete Setup options into the domain-blind replay alphabet."""

    return (
        value.filters,
        value.deletion_policy,
        value.trash_on_update,
        (
            value.preservation.preserve_ads,
            value.preservation.preserve_created,
            value.preservation.preserve_acl,
        ),
        value.propagate_source_casing,
        value.verify_after_execute,
    )


def _setup_snapshot_to_wire(value: TaskSetupSnapshotView) -> dict[str, object]:
    if type(value) is not TaskSetupSnapshotView:
        raise RuntimeError("task authority returned invalid Setup snapshot")
    value.__post_init__()

    def location(item):
        return None if item is None else {"display": item.display}

    readiness = value.plan_again
    return {
        "setup_state": value.setup_state,
        **({"record": value.record} if value.task_kind == "comparison" else {}),
        "task_kind": value.task_kind,
        "source": location(value.source),
        "target": location(value.target),
        "root": location(value.root),
        "options": (
            None if value.options is None else _setup_options_to_wire(value.options)
        ),
        "plan_again": None if readiness is None else {
            "source_state": readiness.source_state,
            "source_candidates": list(readiness.source_candidates),
            "target_state": readiness.target_state,
            "target_candidates": list(readiness.target_candidates),
        },
        "can_edit": value.can_edit,
    }


def _remembered_locations_to_wire(value: RememberedLocations, shell_rows) -> dict[str, object]:
    if type(value) is not RememberedLocations:
        raise RuntimeError("location service returned invalid recents")

    def location(item, side="item"):
        if item.mount_hint is None:
            display = item.volume_relative_path or "Volume root"
        elif item.volume_relative_path:
            display = item.mount_hint.rstrip("\\/") + "\\" + item.volume_relative_path
        else:
            display = item.mount_hint
        return {
            "location_id": str(item.location_id),
            "ledger_instance": value.ledger_instance,
            "display": display,
            "shell_id": shell_rows.remember({side: ShellPath(
                display if item.mount_hint else item.volume_relative_path, item.volume_id, item.mount_hint,
            )}),
            "last_used_at": item.last_used_at.isoformat(),
        }

    return {
        "sources": [location(item) for item in value.sources],
        "targets": [location(item) for item in value.targets],
        "pairs": [
            {
                "mapping_id": str(item.mapping_id),
                "source": location(item.source, "source"),
                "target": location(item.target, "target"),
                "last_used_at": item.last_used_at.isoformat(),
            }
            for item in value.pairs
        ],
    }


def _validate_read_cosmetic_section(
    value: object,
) -> _ReadCosmeticSectionPayload:
    if type(value) is not dict or set(value) != {
        "section",
        "value_version",
        "applied_presentation_revision",
    }:
        raise CommandPayloadError("read_cosmetic_section payload is invalid")
    section = value["section"]
    value_version = value["value_version"]
    applied_revision = value["applied_presentation_revision"]
    if (
        type(section) is not str
        or section != "appearance"
        or type(value_version) is not int
        or value_version != APPEARANCE_VALUE_VERSION
        or (
            applied_revision is not None
            and not _is_javascript_safe_integer(applied_revision)
        )
    ):
        raise CommandPayloadError("read_cosmetic_section payload is invalid")
    return _ReadCosmeticSectionPayload(
        section,
        value_version,
        applied_revision,
    )


def _validate_replace_cosmetic_section(
    value: object,
) -> _ReplaceCosmeticSectionPayload:
    if type(value) is not dict or set(value) != {
        "section",
        "value_version",
        "expected_revision",
        "value",
    }:
        raise CommandPayloadError("replace_cosmetic_section payload is invalid")
    section = value["section"]
    value_version = value["value_version"]
    expected_revision = value["expected_revision"]
    appearance = value["value"]
    if (
        type(section) is not str
        or section != "appearance"
        or type(value_version) is not int
        or value_version != APPEARANCE_VALUE_VERSION
        or not _is_javascript_safe_integer(expected_revision)
        or type(appearance) is not dict
        or set(appearance) != {"theme"}
    ):
        raise CommandPayloadError("replace_cosmetic_section payload is invalid")
    theme = appearance["theme"]
    if type(theme) is not str:
        raise CommandPayloadError("replace_cosmetic_section payload is invalid")
    try:
        theme_mode = ThemeMode(theme)
    except ValueError as error:
        raise CommandPayloadError(
            "replace_cosmetic_section payload is invalid"
        ) from error
    return _ReplaceCosmeticSectionPayload(
        section,
        value_version,
        expected_revision,
        theme_mode,
    )


def _cosmetic_snapshot_to_wire(value: object) -> dict[str, object]:
    if not _is_valid_cosmetic_snapshot(value, CosmeticSectionSnapshot):
        raise RuntimeError("cosmetic state authority returned invalid data")
    assert type(value) is CosmeticSectionSnapshot
    return {
        "section": value.section,
        "value_version": value.value_version,
        "revision": value.revision,
        "dirty": value.dirty,
        "value": {"theme": value.value.theme.value},
    }


def _cosmetic_replace_result_to_wire(value: object) -> dict[str, object]:
    if (
        not _is_valid_cosmetic_snapshot(value, CosmeticReplaceResult)
        or type(value.disposition) is not CosmeticDisposition
    ):
        raise RuntimeError("cosmetic state authority returned invalid data")
    assert type(value) is CosmeticReplaceResult
    return {
        "section": value.section,
        "value_version": value.value_version,
        "revision": value.revision,
        "dirty": value.dirty,
        "value": {"theme": value.value.theme.value},
        "disposition": value.disposition.value,
    }


def _is_valid_cosmetic_snapshot(value: object, expected_type: type[object]) -> bool:
    return (
        type(value) is expected_type
        and type(value.section) is str
        and value.section == "appearance"
        and type(value.value_version) is int
        and value.value_version == APPEARANCE_VALUE_VERSION
        and _is_javascript_safe_integer(value.revision)
        and type(value.dirty) is bool
        and type(value.value) is AppearanceValue
        and type(value.value.theme) is ThemeMode
    )


def _is_javascript_safe_integer(value: object) -> bool:
    return (
        type(value) is int
        and 0 <= value <= MAX_JAVASCRIPT_SAFE_INTEGER
    )


def _finished_control(session_id: str) -> ControlView:
    """A control's answer once its task is closed, or a stop's once its session ended."""

    return ControlView(
        "not-found", session_id, None, None, "This task has already finished.", False,
    )


def _is_valid_task_start(value: object) -> bool:
    return (
        type(value) is TaskStartView
        and type(value.task_id) is str
        and _TASK_ID.fullmatch(value.task_id) is not None
        and type(value.request_id) is str
        and _OPAQUE_ID.fullmatch(value.request_id) is not None
        and type(value.session_id) is str
        and _OPAQUE_ID.fullmatch(value.session_id) is not None
    )
