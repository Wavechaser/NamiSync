"""Typed workflow requests and interface-facing read models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Mapping, TypeAlias

from namisync.core.execution import (
    CommitToken,
    ExecutionSet,
    ExecutionSetCheckpoint,
    ExecutionSetAuthority,
)
from namisync.core.evidence import ContentEvidence, Outcome, RecordingStatus
from namisync.core.events import ItemOutcome
from namisync.core.integrity import (
    IntegrityOutcome,
    PostCopySelection,
    PostCopySelectionAuthority,
    snapshot_post_copy_selection_authority,
)
from namisync.core.models import DirRecord, ScanResult, ScanWarning, VolumeId
from namisync.core.planning import COPY_LIKE_KINDS, FilterSet, Plan, SyncOptions
from namisync.core.preflight import RefusalCode, Verdict
from namisync.core.scalars import bounded_utf8_text, require_safe_int
from namisync.core.session import OperationResult, PhaseResult, PhaseStatus, SessionState
from namisync.workflows.recall import RecallSummary, recall_paths, scan_recall_summary
from namisync.workflows.selection import ExclusionReason
from namisync.workflows.views import (
    IntegrityOutcomeView,
    OperationResultView,
    PhaseResultView,
    RecordingIssueView,
    ReviewFactLimitView,
    ResultItemView,
    SemanticSettingsView,
    operation_result_view,
)

if TYPE_CHECKING:
    from namisync.workflows.inventory import InventoryDetails, LocationBinding
    from namisync.workflows.inventory_projection import InventoryProjection


@dataclass(frozen=True, slots=True)
class InventoryPublication:
    """Current ledger rows with optional, independently identified scan provenance."""

    projection: InventoryProjection
    root_path: str | None
    scan_details: InventoryDetails | None
    # The ledger the projection's ids were read from.
    ledger_instance: str


@dataclass(frozen=True, slots=True)
class PlanRequest:
    request_id: str
    source_path: str
    target_path: str
    options: SyncOptions = SyncOptions()
    source_binding: LocationBinding | None = None
    target_binding: LocationBinding | None = None
    verify_after_execute: bool = False
    # Set by the runtime when it prepares planning: the ledger the plan reads,
    # or None when no ledger exists yet.
    ledger_instance_id: str | None = None


@dataclass(frozen=True, slots=True)
class PlanOptionOverrides:
    """Setup options given for one plan only, merged over the saved ones, never saved.

    ``exclude`` adds filter patterns to the saved filters; a switch left
    ``None`` keeps its saved value.
    """

    exclude: tuple[str, ...] = ()
    trash_on_update: bool | None = None
    preserve_created: bool | None = None
    preserve_acl: bool | None = None
    propagate_source_casing: bool | None = None

    def __post_init__(self) -> None:
        if type(self.exclude) is not tuple or not all(
            type(pattern) is str for pattern in self.exclude
        ):
            raise TypeError("exclude must be a tuple of text")
        # The filter bounds, checked alone before the saved filters are read.
        FilterSet(self.exclude)
        for name in (
            "trash_on_update", "preserve_created",
            "preserve_acl", "propagate_source_casing",
        ):
            value = getattr(self, name)
            if value is not None and type(value) is not bool:
                raise TypeError(f"{name} must be a bool or None")


class PlanFiltersRefused(ValueError):
    """The saved filters together with a plan's ``exclude`` patterns exceed the filter bounds.

    Each part may be within the bounds alone; patterns are counted before
    duplicates are merged. The message says how many patterns are saved.
    """


@dataclass(frozen=True, slots=True)
class MissingRowScope:
    """Whether a visibility change's scope holds a missing row, and the paths that name no row."""

    has_missing: bool
    unmatched_paths: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MissingVisibilityCounts:
    """How each missing row a visibility change read was settled, by disposition."""

    rows: int
    applied: int
    noop: int
    stale: int
    conflict: int


@dataclass(frozen=True, slots=True)
class LedgerLocationView:
    """One location the ledger holds, as it last recorded it; display grants no authority.

    ``recorded_root`` is the location's root where its volume was mounted
    when last recorded (``mount_hint`` joined to ``volume_relative_path``),
    or None when no mount was recorded. An operation finds the volume by its
    identity, wherever it is mounted now.
    """

    location_id: int
    volume_id: VolumeId
    volume_label: str | None
    volume_relative_path: str
    mount_hint: str | None
    recorded_root: str | None
    created_at: datetime
    last_seen_at: datetime

    @property
    def location_text(self) -> str:
        """The location as forget's and purge's reviews name it."""

        if self.recorded_root is not None:
            return self.recorded_root
        return unmounted_location_text(self.volume_relative_path, self.volume_id.serial)


def unmounted_location_text(volume_relative_path: str, serial: str) -> str:
    """How a location with no recorded mount is named: its path and volume serial."""

    if volume_relative_path:
        return f"{volume_relative_path} on volume {serial}"
    return f"the root of volume {serial}"


@dataclass(frozen=True, slots=True)
class LedgerLocationPageView:
    """One page of the ledger's locations in id order; ``next_after`` continues it, None at the end."""

    locations: tuple[LedgerLocationView, ...]
    next_after: int | None


@dataclass(frozen=True, slots=True)
class LocationCountsView:
    """One location's inventory rows by Inventory's states, and its mappings.

    ``verified``, ``unverified``, ``modified`` and ``mismatched`` add up to
    ``total``; ``missing`` (not acknowledged) and ``acknowledged`` (missing
    rows purge may remove) overlap them, as Inventory's facets do.
    ``mappings`` counts the active sync pairings naming the location and
    ``removed_mappings`` the removed (soft-deleted) ones.
    """

    location_id: int
    total: int
    verified: int
    unverified: int
    modified: int
    mismatched: int
    missing: int
    acknowledged: int
    mappings: int
    removed_mappings: int


@dataclass(frozen=True, slots=True)
class ForgetReviewView:
    """What forgetting one location removes from the ledger, and its token.

    ``location_text`` is where the location's volume was mounted when last
    recorded, or its root-relative path and volume serial when no mount was
    recorded (display only). ``inventory_rows`` are its rows; ``mappings`` and
    ``removed_mappings`` the active and removed sync pairings naming it, which
    go with it; ``correspondence_pairs`` the file pairs those pairings hold;
    ``run_rows`` the ledger runs that keep their other side with this location
    cleared. ``token`` (32 hex digits) authorizes exactly this population in
    this ledger. ``history_problem`` says why History cannot record the
    forget now, or None when it can; a forget still proceeds without it.
    """

    location_id: int
    volume_id: VolumeId
    volume_relative_path: str
    mount_hint: str | None
    location_text: str
    inventory_rows: int
    mappings: int
    removed_mappings: int
    correspondence_pairs: int
    run_rows: int
    token: str
    history_problem: str | None


class ForgetRefusal(StrEnum):
    """Why a forget or a purge deleted nothing."""

    # The ledger holds no location with this id.
    UNKNOWN_LOCATION = "unknown-location"
    # The location's rows, pairings or runs changed since review, or the
    # ledger was restored or replaced meanwhile.
    CHANGED = "changed"
    # Other NamiSync work holds the ledger: a session queued, held, running
    # or paused, or a writer, in this or another process.
    LEDGER_IN_USE = "ledger-in-use"
    # A task in this window is bound to the location (reviewed plan,
    # Inventory view or integrity result).
    TASKS = "tasks"


@dataclass(frozen=True, slots=True)
class ForgetTaskReference:
    """A task in this process bound to a location, or to the ledger: its id and what holds it.

    ``task_id`` is None for work this process is starting or keeps that no
    open task shows (started outside a task, or not yet attached to one).
    """

    task_id: str | None
    # "plan", "inventory" or the integrity mode ("baseline", "verify",
    # "rebaseline"); "sync" for a run a ledger restore meets.
    kind: str


class ForgetRefused(Exception):
    """A forget was refused before or inside its transaction; nothing was deleted."""

    def __init__(
        self,
        refusal: ForgetRefusal,
        location_id: int,
        message: str,
        tasks: tuple[ForgetTaskReference, ...] = (),
    ) -> None:
        super().__init__(message)
        self.refusal = refusal
        self.location_id = location_id
        self.tasks = tasks


class HistoryRemedyKind(StrEnum):
    """What would let History record maintenance again; each interface words it."""

    # Other work ends by itself.
    WAIT = "wait"
    # Only a check of the databases says what History needs.
    CHECK = "check"
    # History is missing: created, or its path corrected.
    CREATE = "create"
    # An earlier version wrote it.
    UPDATE = "update"
    # Windows denies creating files in its folder, or writing ``file``.
    ALLOW_FOLDER = "allow-folder"
    ALLOW_FILE = "allow-file"
    # A directory occupies a path needed for a file.
    FILE_REQUIRED = "file-required"
    # Another program holds ``file``, or may have held or filled its disk.
    RELEASE_FILE = "release-file"
    FREE = "free"


@dataclass(frozen=True, slots=True)
class HistoryRemedy:
    kind: HistoryRemedyKind
    # The name of the History file concerned, where one is.
    file: str | None = None


@dataclass(frozen=True, slots=True)
class MaintenanceRecord:
    """Advisory History result. A partial run has a durable start and no recorded end."""

    state: str
    run: str | None
    problem: str | None
    remedy: HistoryRemedy | None


@dataclass(frozen=True, slots=True)
class ForgetResultView:
    """A committed forget stands whatever History recorded."""

    location_id: int
    location_text: str
    inventory_rows: int
    mappings: int
    removed_mappings: int
    correspondence_pairs: int
    run_rows: int
    history: MaintenanceRecord


@dataclass(frozen=True, slots=True)
class PurgeReviewView:
    """What purging one location's acknowledged-missing rows removes, and its token.

    ``rows`` are the location's rows Inventory shows as acknowledged missing;
    ``correspondence_pairs`` the file pairs naming them, which go with them;
    ``source_paired_rows`` those rows that are still a pair's source side,
    and ``paired_warning`` the text saying that purging removes that
    correspondence and what a later sync may then do, or None when no row
    is. The location, its other rows
    and its sync pairings stay. ``token`` (32 hex digits) authorizes exactly
    these rows in this ledger; ``history_problem`` is as forget's.
    """

    location_id: int
    volume_id: VolumeId
    volume_relative_path: str
    mount_hint: str | None
    location_text: str
    rows: int
    correspondence_pairs: int
    source_paired_rows: int
    paired_warning: str | None
    token: str
    history_problem: str | None


class PurgeRefused(Exception):
    """A purge was refused before or inside its transaction; nothing was deleted.

    ``refusal`` is one of forget's reasons (``ForgetRefusal``), which purge
    shares: an unknown location, a change since review, the ledger in use,
    or this window's tasks.
    """

    def __init__(
        self,
        refusal: ForgetRefusal,
        location_id: int,
        message: str,
        tasks: tuple[ForgetTaskReference, ...] = (),
    ) -> None:
        super().__init__(message)
        self.refusal = refusal
        self.location_id = location_id
        self.tasks = tasks


@dataclass(frozen=True, slots=True)
class PurgeResultView:
    """A committed purge stands whatever History recorded."""

    location_id: int
    location_text: str
    rows: int
    correspondence_pairs: int
    history: MaintenanceRecord


@dataclass(frozen=True, slots=True)
class LedgerReferences:
    """What this process retains bound to one location, or to any, under the runtime lock.

    ``plan_request_ids`` are plans being made whose request may name the
    location, then retained plans whose source or target is the
    location's volume and path key; ``inventory_request_ids`` retained
    Inventory views of its id; ``integrity_tasks`` retained integrity
    results of its id, with their mode. ``sessions`` are the other sessions
    not yet terminal, with their kind, read only for the whole ledger: one
    location's readers hold the ledger's claim, which refuses them.
    """

    plan_request_ids: tuple[str, ...]
    inventory_request_ids: tuple[str, ...]
    integrity_tasks: tuple[tuple[str, str], ...]
    sessions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class ExecuteContinuation:
    """Execution-phase continuation retained by the workflow checkpoint."""

    phase: ClassVar[str] = "execute"

    execution_set: ExecutionSet
    verify_after_execute: bool = False
    reported_exclusion_count: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.execution_set, ExecutionSet):
            raise TypeError("execute continuation requires an ExecutionSet")
        if not isinstance(self.verify_after_execute, bool):
            raise TypeError("verify_after_execute must be a bool")
        require_safe_int(
            self.reported_exclusion_count,
            "reported exclusion count",
        )


@dataclass(frozen=True, slots=True)
class VerifyContinuation:
    """Verification-phase continuation with frozen handoff and phase truth."""

    phase: ClassVar[str] = "verify"

    execution_set: ExecutionSet
    candidates: PostCopySelection
    filesystem_status: SessionState
    recording: RecordingStatus
    execute_phase: PhaseResult
    missing_evidence_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.execution_set, ExecutionSet):
            raise TypeError("verify continuation requires an ExecutionSet")
        if not isinstance(self.candidates, PostCopySelection):
            raise TypeError("verify continuation requires a PostCopySelection")
        if not isinstance(self.filesystem_status, SessionState):
            raise TypeError("verify filesystem status has the wrong type")
        if not isinstance(self.recording, RecordingStatus):
            raise TypeError("verify recording status has the wrong type")
        source_phase = self.execute_phase
        if not isinstance(source_phase, PhaseResult):
            raise TypeError("verify continuation requires an execute PhaseResult")
        phase_name = source_phase.phase
        if type(phase_name) is not str:
            raise TypeError("verify continuation execute phase name must be text")
        execute_phase = PhaseResult(
            phase=phase_name,
            status=source_phase.status,
            items_done=source_phase.items_done,
            items_total=source_phase.items_total,
            bytes_done=source_phase.bytes_done,
            bytes_total=source_phase.bytes_total,
            error=source_phase.error,
        )
        if execute_phase.phase != ExecuteContinuation.phase:
            raise ValueError("verify continuation phase result must describe execute")
        execute_error = execute_phase.error
        bounded_error = bounded_utf8_text(
            execute_error,
            "verify continuation execute phase error",
        )
        if execute_error is not None and bounded_error is None:
            raise ValueError(
                "verify continuation execute phase error exceeds its bound"
            )
        if self.filesystem_status is SessionState.CANCELED:
            raise ValueError(
                "canceled execution is terminal and cannot continue to verify"
            )
        try:
            expected_phase_status = PhaseStatus(self.filesystem_status.value)
        except ValueError as error:
            raise ValueError(
                "verify continuation requires settled execute filesystem truth"
            ) from error
        if execute_phase.status is not expected_phase_status:
            raise ValueError(
                "verify filesystem status disagrees with its execute phase"
            )
        if (
            self.execution_set.recording is RecordingStatus.DEGRADED
            and self.recording is RecordingStatus.OK
        ):
            raise ValueError(
                "compound recording cannot recover degraded execution recording"
            )
        if not isinstance(self.missing_evidence_ids, tuple):
            raise TypeError("missing evidence ids must be a tuple")
        if any(
            not isinstance(item_id, str) or not item_id
            for item_id in self.missing_evidence_ids
        ):
            raise ValueError("missing evidence ids must be non-empty strings")
        if len(self.missing_evidence_ids) != len(set(self.missing_evidence_ids)):
            raise ValueError("missing evidence ids must be unique")

        successful_ids = tuple(
            str(operation.op_id)
            for operation in self.execution_set.plan.operations
            if operation.op_id in self.execution_set.selection
            and operation.kind in COPY_LIKE_KINDS
            and self.execution_set.status.get(operation.op_id) is Outcome.SUCCEEDED
        )
        candidate_ids = tuple(
            candidate.item_id for candidate in self.candidates.candidates
        )
        candidate_set = set(candidate_ids)
        missing_set = set(self.missing_evidence_ids)
        if candidate_set & missing_set:
            raise ValueError("candidate and missing evidence ids must be disjoint")
        if candidate_set | missing_set != set(successful_ids):
            raise ValueError(
                "candidate and missing evidence ids must equal successful publishes"
            )
        if candidate_ids != tuple(
            item_id for item_id in successful_ids if item_id in candidate_set
        ):
            raise ValueError("post-copy candidates must retain plan order")
        if self.missing_evidence_ids != tuple(
            item_id for item_id in successful_ids if item_id in missing_set
        ):
            raise ValueError("missing evidence ids must retain plan order")

        evidence_by_id = {
            str(op_id): evidence
            for op_id, evidence in self.execution_set.published_evidence.items()
        }
        if set(evidence_by_id) != candidate_set:
            raise ValueError(
                "post-copy candidates must exactly match published evidence"
            )
        operations = {
            str(operation.op_id): operation
            for operation in self.execution_set.plan.operations
        }
        target_root = Path(self.execution_set.plan.target_root.path)
        for candidate in self.candidates.candidates:
            operation = operations[candidate.item_id]
            evidence = evidence_by_id[candidate.item_id]
            if candidate.root != target_root:
                raise ValueError("post-copy candidate root differs from the plan")
            if candidate.display_path != operation.target_rel_path:
                raise ValueError("post-copy candidate path differs from the plan")
            if (
                candidate.expected_stat != evidence.attestation.subject
                or candidate.copy_attestation != evidence.attestation
            ):
                raise ValueError(
                    "post-copy candidate differs from its published evidence"
                )
            published_identity = evidence.recorded_identity
            candidate_identity = candidate.recorded_identity
            if (published_identity is None) != (candidate_identity is None):
                raise ValueError(
                    "post-copy candidate recording identity is contradictory"
                )
            if published_identity is not None and candidate_identity is not None:
                if (
                    published_identity.row_id,
                    published_identity.location_id,
                    published_identity.scope_token,
                    published_identity.rel_path_key,
                ) != (
                    candidate_identity.row_id,
                    candidate_identity.location_id,
                    candidate_identity.scope_token,
                    candidate_identity.rel_path_key,
                ):
                    raise ValueError(
                        "post-copy candidate recording identity changed at handoff"
                    )
        object.__setattr__(self, "execute_phase", execute_phase)


def _exact_verify_continuation(
    value: VerifyContinuation,
) -> VerifyContinuation:
    if not isinstance(value, VerifyContinuation):
        raise TypeError("verify continuation has the wrong type")
    return VerifyContinuation(
        execution_set=value.execution_set,
        candidates=value.candidates,
        filesystem_status=value.filesystem_status,
        recording=value.recording,
        execute_phase=value.execute_phase,
        missing_evidence_ids=value.missing_evidence_ids,
    )


ExecutionContinuation: TypeAlias = ExecuteContinuation | VerifyContinuation


@dataclass(frozen=True, slots=True, init=False)
class ExecutionRequest:
    """Initial or resumed execution request with a stable facade projection."""

    continuation: ExecutionContinuation
    started_at: datetime | None = None

    def __init__(
        self,
        continuation: ExecutionContinuation | ExecutionSet | None = None,
        started_at: datetime | None = None,
        *,
        execution_set: ExecutionSet | None = None,
    ) -> None:
        if continuation is not None and execution_set is not None:
            raise TypeError(
                "execution request accepts either continuation or execution_set"
            )
        if execution_set is not None:
            continuation = execution_set
        value = (
            ExecuteContinuation(continuation)
            if isinstance(continuation, ExecutionSet)
            else continuation
        )
        if not isinstance(value, (ExecuteContinuation, VerifyContinuation)):
            raise TypeError("execution request requires a typed continuation")
        if started_at is not None:
            if not isinstance(started_at, datetime):
                raise TypeError("execution start must be a datetime")
            if started_at.tzinfo is None or started_at.utcoffset() is None:
                raise ValueError("execution start must be timezone-aware")
            if started_at.utcoffset() != timezone.utc.utcoffset(started_at):
                raise ValueError("execution start must be UTC")
        object.__setattr__(self, "continuation", value)
        object.__setattr__(self, "started_at", started_at)

    @property
    def execution_set(self) -> ExecutionSet:
        return self.continuation.execution_set


@dataclass(frozen=True, slots=True)
class _ExecuteDelta:
    phase: ClassVar[str] = ExecuteContinuation.phase
    verify_after_execute: bool
    reported_exclusion_count: int


@dataclass(frozen=True, slots=True)
class _VerifyDelta:
    phase: ClassVar[str] = VerifyContinuation.phase
    candidates: PostCopySelectionAuthority
    filesystem_status: SessionState
    recording: RecordingStatus
    execute_phase: PhaseResult
    missing_evidence_ids: tuple[str, ...]


_ExecutionDelta: TypeAlias = _ExecuteDelta | _VerifyDelta


@dataclass(frozen=True, slots=True, init=False)
class ExecutionCheckpoint:
    """Detached semantic state retained while an execution is not running."""

    _execution: ExecutionSetCheckpoint
    _started_at: datetime | None
    _delta: _ExecutionDelta

    def __init__(self, request: ExecutionRequest) -> None:
        if type(request) is not ExecutionRequest:
            raise TypeError(
                "execution checkpoint requires an exact ExecutionRequest"
            )
        continuation = request.continuation
        execution = ExecutionSetCheckpoint(continuation.execution_set)
        if isinstance(continuation, VerifyContinuation):
            continuation = _exact_verify_continuation(continuation)
        if isinstance(continuation, ExecuteContinuation):
            delta: _ExecutionDelta = _ExecuteDelta(
                continuation.verify_after_execute,
                continuation.reported_exclusion_count,
            )
        else:
            delta = _VerifyDelta(
                snapshot_post_copy_selection_authority(continuation.candidates),
                continuation.filesystem_status,
                continuation.recording,
                continuation.execute_phase,
                continuation.missing_evidence_ids,
            )
        object.__setattr__(self, "_execution", execution)
        object.__setattr__(self, "_started_at", request.started_at)
        object.__setattr__(self, "_delta", delta)

    @property
    def plan(self) -> Plan:
        """The reviewed plan, read without materializing the continuation."""

        return self._execution.plan

    def saved_state(self) -> tuple[ExecutionSetAuthority, datetime | None, _ExecutionDelta]:
        """Read the detached checkpoint for persistence without starting a continuation."""
        return self._execution.authority, self._started_at, self._delta

    def materialize(self) -> ExecutionRequest:
        """Create fresh mutable continuation state for one invocation."""

        execution_set = self._execution.materialize()
        delta = self._delta
        if isinstance(delta, _ExecuteDelta):
            continuation: ExecutionContinuation = ExecuteContinuation(
                execution_set,
                verify_after_execute=delta.verify_after_execute,
                reported_exclusion_count=delta.reported_exclusion_count,
            )
        else:
            candidates = delta.candidates
            continuation = VerifyContinuation(
                execution_set=execution_set,
                candidates=PostCopySelection(
                    candidates.candidates,
                    dict(candidates.completed_bytes),
                    candidates.processed_bytes,
                ),
                filesystem_status=delta.filesystem_status,
                recording=delta.recording,
                execute_phase=delta.execute_phase,
                missing_evidence_ids=delta.missing_evidence_ids,
            )
        return ExecutionRequest(continuation, self._started_at)


@dataclass(frozen=True, slots=True)
class WorkflowPreparation:
    checkpoint: object
    resources: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class RefusalView:
    code: str
    path: str | None
    detail: str


@dataclass(frozen=True, slots=True)
class PlanOperationView:
    operation_id: str
    kind: str
    source_path: str | None
    target_path: str
    prior_target_path: str | None
    reason: str
    blocked_reason: str | None
    selection_outcome: str | None
    selection_reason: str | None
    content_bytes: str


class PlanReadiness(StrEnum):
    """What a reviewed plan allows next, from its refusals and selection."""

    READY = "ready"
    REFUSED = "refused"
    NOTHING_TO_DO = "nothing-to-do"
    NOTHING_CAN_RUN = "nothing-can-run"
    # The user's selection left out every operation that could run.
    NOTHING_SELECTED = "nothing-selected"


class CommitMismatch(StrEnum):
    """The first commit-token field that differs, in comparison order."""

    LEDGER_INSTANCE = "ledger-instance"
    PLAN_FINGERPRINT = "plan-fingerprint"
    SELECTION_DIGEST = "selection-digest"


class CommitTokenMismatch(Exception):
    """The reviewed token does not name the plan and selection made now.

    Raised before any execution request exists. ``reviewed`` is the token
    given; ``current`` is the same shape for this command's plan, so a
    caller can name the difference without reading text.
    """

    def __init__(
        self,
        difference: CommitMismatch,
        reviewed: CommitToken,
        current: CommitToken,
    ) -> None:
        super().__init__(f"commit token does not match: {difference.value}")
        self.difference = difference
        self.reviewed = reviewed
        self.current = current


@dataclass(frozen=True, slots=True)
class PlanReview:
    request_id: str
    source_path: str
    target_path: str
    source_volume: str
    target_volume: str
    deletion_policy: str
    trash_on_update: bool
    semantic_settings: SemanticSettingsView
    fingerprint: str
    selection_digest_hex: str
    required_bytes: str
    free_bytes: str | None
    reclaimable_temp_bytes: str
    warnings: tuple[str, ...]
    refusals: tuple[RefusalView, ...]
    operations: tuple[PlanOperationView, ...]

    @property
    def selected_count(self) -> int:
        return sum(
            operation.selection_outcome is None for operation in self.operations
        )

    @property
    def readiness(self) -> PlanReadiness:
        # An all-noop plan is ready: running it records the correspondence.
        if self.refusals:
            return PlanReadiness.REFUSED
        if not self.operations:
            return PlanReadiness.NOTHING_TO_DO
        if not self.selected_count:
            if any(
                operation.selection_reason == ExclusionReason.USER_DESELECTED
                for operation in self.operations
            ):
                return PlanReadiness.NOTHING_SELECTED
            return PlanReadiness.NOTHING_CAN_RUN
        return PlanReadiness.READY

    @property
    def can_commit(self) -> bool:
        return self.readiness is PlanReadiness.READY


@dataclass(frozen=True, slots=True)
class ExecutionDetails:
    run_id: str
    refusals: tuple[RefusalView, ...] = ()
    commitment_error: str | None = None
    # The commitment was refused because the ledger is not the one the plan
    # was made against.
    ledger_replaced: bool = False


@dataclass(frozen=True, slots=True)
class ExecutionRefusalView:
    """Finite refusal disclosure without private paths or diagnostic text."""

    origin: str
    codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.origin not in {"preflight", "commitment", "ledger-replaced", "other"}:
            raise ValueError("execution refusal origin is invalid")
        if type(self.codes) is not tuple or len(self.codes) > len(RefusalCode):
            raise ValueError("execution refusal codes are invalid")
        if any(type(code) is not str or code not in RefusalCode for code in self.codes):
            raise ValueError("execution refusal code is invalid")
        if len(set(self.codes)) != len(self.codes):
            raise ValueError("execution refusal codes must be distinct")
        if bool(self.codes) != (self.origin == "preflight"):
            raise ValueError("execution refusal codes disagree with origin")

    @classmethod
    def from_details(cls, details: ExecutionDetails) -> ExecutionRefusalView:
        if details.ledger_replaced:
            return cls("ledger-replaced")
        if details.commitment_error is not None:
            return cls("commitment")
        if details.refusals:
            return cls("preflight", tuple(dict.fromkeys(
                refusal.code for refusal in details.refusals
            )))
        return cls("other")


class ExecutionEvidenceState(StrEnum):
    RECORDED_COPY = "recorded-copy"
    ALREADY_VERIFIED = "already-verified"
    UNRECORDED = "unrecorded"
    SUPERSEDED = "superseded"
    NOT_APPLICABLE = "not-applicable"


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceSubject:
    item: ItemOutcome
    target_owner_unique: bool

    def __post_init__(self) -> None:
        if type(self.item) is not ItemOutcome:
            raise TypeError("execution evidence item must be an exact ItemOutcome")
        if type(self.target_owner_unique) is not bool:
            raise TypeError("execution evidence target ownership must be a bool")


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceResult:
    operation_id: str
    state: ExecutionEvidenceState
    content: ContentEvidence | None = None

    def __post_init__(self) -> None:
        if type(self.operation_id) is not str or not self.operation_id:
            raise ValueError("execution evidence operation id is required")
        if type(self.state) is not ExecutionEvidenceState:
            raise TypeError("execution evidence state has the wrong type")
        if self.content is not None and type(self.content) is not ContentEvidence:
            raise TypeError("execution evidence content has the wrong type")
        exposes_content = self.state in {
            ExecutionEvidenceState.RECORDED_COPY,
            ExecutionEvidenceState.ALREADY_VERIFIED,
        }
        if exposes_content != (type(self.content) is ContentEvidence):
            raise ValueError("only coherent execution evidence may expose content")


@dataclass(frozen=True, slots=True)
class ExecutionEvidenceWindow:
    run_token: str
    results: tuple[ExecutionEvidenceResult, ...]


@dataclass(frozen=True, slots=True)
class RetainedExecutionBinding:
    task_id: str
    request_id: str
    plan_identity: int
    session_id: str
    run_id: str

    def __post_init__(self) -> None:
        for name, value in (
            ("task_id", self.task_id),
            ("request_id", self.request_id),
            ("session_id", self.session_id),
            ("run_id", self.run_id),
        ):
            if type(value) is not str or not value:
                raise ValueError(f"retained execution {name} is required")
        if type(self.plan_identity) is not int or self.plan_identity < 1:
            raise ValueError("retained execution Plan identity is invalid")


@dataclass(frozen=True, slots=True)
class RetainedExecutionSummary:
    task_id: str
    run_id: str
    result: OperationResultView
    failed_operation_count: int
    disk_capacity_failure_count: int
    trash_location: str
    has_successful_copied_files: bool
    refusal: ExecutionRefusalView | None = None

    @classmethod
    def from_result(
        cls,
        binding: RetainedExecutionBinding,
        result: OperationResult,
        *,
        failed_operation_count: int,
        disk_capacity_failure_count: int,
        trash_location: str,
        has_successful_copied_files: bool,
        refusal: ExecutionRefusalView | None = None,
    ) -> RetainedExecutionSummary:
        return cls(
            binding.task_id,
            binding.run_id,
            operation_result_view(result),
            failed_operation_count,
            disk_capacity_failure_count,
            trash_location,
            has_successful_copied_files,
            refusal,
        )


@dataclass(frozen=True, slots=True)
class RetainedExecutionItemWindow:
    task_id: str
    run_id: str
    items: tuple[ItemOutcome, ...]


@dataclass(frozen=True, slots=True)
class RetainedIntegrityItemWindow:
    task_id: str
    run_id: str
    items: tuple[IntegrityOutcome, ...]


@dataclass(frozen=True, slots=True)
class RetainedInventoryIntegrity:
    task_id: str
    request_id: str
    session_id: str
    mode: str
    location_id: int
    result: OperationResultView
    items: tuple[IntegrityOutcomeView, ...]


@dataclass(frozen=True, slots=True)
class HistoryLocationView:
    """Where a run's ledger location was last mounted, for display only.

    ``state`` is "resolved" with ``text`` set; "recorded" with ``text`` the
    place the run itself recorded, whatever the ledger holds or whether it was
    read, and never a claim the folder exists now: for a purge or forget the
    path it recorded (``source_context``), for a volume-key subject (not a
    ledger id) the root-relative path and volume serial read from it;
    "forgotten" for another kind's current run whose location the
    ledger no longer holds because a forget run of the current ledger lineage
    (completed, or with no recorded end) removed it, with ``text`` the path
    that forget recorded, or None; or "unavailable" with
    ``reason``: "no-id" (the subject is neither a ledger id nor a decodable
    volume key and path), "ledger-unavailable" (no ledger was read),
    "earlier-ledger" (the run belongs to another ledger), "not-in-ledger",
    "location-unreadable" (its ledger row does not decode), or "no-path" (no
    mount was ever recorded); "not-in-ledger" means no such forget run was
    found. ``location_id`` is the subject's id, or None for a subject that is
    none. Display grants no authority: an operation admits the location
    afresh.
    """

    state: str
    location_id: str | None
    text: str | None
    reason: str | None


@dataclass(frozen=True, slots=True)
class UnfinishedRunView:
    """What is known of a purge, forget or restore whose end History does not hold.

    Only a restore is confirmed before its run starts. A purge or forget
    with no recorded end has an unknown outcome.
    """

    outcome: str
    text: str


@dataclass(frozen=True, slots=True)
class HistoryRunSummaryView:
    run_token: str
    session_id: str
    activity_kind: str
    subject_kind: str | None
    subject_id: str | None
    source_context: str | None
    target_context: str | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    completion_status: str
    current_state: str
    current_phase: str | None
    last_committed_seq: int
    item_count: int
    held_item_count: int
    removed_item_count: int
    prune_stage: int | None
    pruned_at: datetime | None
    duplicate_item_count: int
    rejected_event_count: int
    last_committed_at: datetime | None
    filesystem_status: str | None
    recording_status: str | None
    audit_status: str | None
    disposition: str | None
    canceled: bool | None
    integrity_status: str
    headline: str
    bytes_done: str | None
    bytes_total: str | None
    recording_degraded_items: int | None
    recording_issues: tuple[RecordingIssueView, ...]
    omitted_detail_count: int | None
    review_refusal: ReviewFactLimitView | None
    succeeded_count: int
    skipped_count: int
    failed_count: int
    canceled_count: int
    deferred_count: int
    blocked_count: int
    phases: tuple[PhaseResultView, ...]
    error: str | None
    # "current", "earlier" (recorded against an earlier ledger; its ids are
    # not looked up), "unrecorded" (a prune or a restore/reset without a
    # ledger stamp) or "unknown" (no usable ledger was read).
    ledger_membership: str
    # Audit completeness before any pruning, by the run-scope rule:
    # "whole" (finalized, audit ok), "prefix" (finalized, audit degraded) or
    # "unfinished" (not finalized; never a claim the run was interrupted).
    history_holds: str
    # A location subject's display, looked up in the ledger snapshot that
    # judged membership; None when the run's subject is not a location.
    subject_location: HistoryLocationView | None
    # What is known of a purge, forget or restore with no recorded end; None
    # for a finalized run and for every other kind.
    unfinished: UnfinishedRunView | None
    # The user's note on the run, or None.
    note: str | None
    # Nearest run tokens in recording order, on detail only.
    earlier_related_run: str | None = None
    later_related_run: str | None = None


@dataclass(frozen=True, slots=True)
class HistoryNoteSaveView:
    """What saving a run's note did.

    ``state`` is "saved"; "changed" (the stored note was not the one the
    editor loaded, so nothing was written); "unknown-run"; or "refused" with
    ``reason``: "note-invalid" (``problem`` says what the text breaks), or a
    prune's "history-in-use" and "history-unavailable", with History's problem
    and remedy. ``note`` is the note stored now, None for no note and whenever
    no stored note was read.
    """

    state: str
    note: str | None
    reason: str | None = None
    problem: str | None = None
    remedy: HistoryRemedy | None = None


class HistoryCursorError(ValueError):
    """A run-list cursor of the wrong form."""


@dataclass(frozen=True, slots=True)
class HistoryRunPageView:
    """Run summaries newest first; ``next_cursor`` continues them, or None at the end."""

    runs: tuple[HistoryRunSummaryView, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class HistoryItemView:
    item_order: int
    event_seq: int
    item: ResultItemView


@dataclass(frozen=True, slots=True)
class HistoryItemPageView:
    run_token: str
    through_order: int
    removed_item_count: int
    next_after_order: int
    has_more: bool
    items: tuple[HistoryItemView, ...]


@dataclass(frozen=True, slots=True)
class HistoryEventView:
    session_id: str
    sequence: int
    at: str
    schema_version: int
    body_type: str
    disposition: str
    body: Mapping[str, object] | None
    payload_hash: str
    receipt_hash: str
    duplicate_of_seq: int | None
    rejection_reason: str | None


@dataclass(frozen=True, slots=True)
class HistoryEventPageView:
    run_token: str
    through_seq: int
    next_after_seq: int
    has_more: bool
    events: tuple[HistoryEventView, ...]


class RunScopeRefusal(StrEnum):
    """Why History cannot define the files one run copied.

    A command scoped to a run refuses on any of these rather than widen or
    narrow its scope.
    """

    UNKNOWN_RUN = "unknown-run"
    NOT_A_SYNC = "not-a-sync"
    EARLIER_LEDGER = "earlier-ledger"
    UNFINISHED = "unfinished"
    DEGRADED_AUDIT = "degraded-audit"
    PRUNED = "pruned"
    TARGET_UNRECORDED = "target-unrecorded"
    TOO_MANY_COPIES = "too-many-copies"


@dataclass(frozen=True, slots=True)
class RunScope:
    """The files one sync run copied into its target, or why History cannot say.

    ``location_id`` is the ledger location the run wrote, known only for a
    run of the current ledger that recorded it; work on the run binds to it.
    ``target_root`` is the target's path as History recorded it, for display
    only, since that path may name another volume now. ``copied_paths`` are
    the run's successful copy-like targets, one per path, when ``refusal`` is
    None; none means the run copied nothing, never a whole location.

    A degraded audit carries the copies History holds (``history_copies``),
    how many the ledger recorded when it recorded the whole run
    (``run_copies``), and whether History has finished the run at all
    (``history_finished``). Too many copies carries their count
    (``history_copies``) and the bound (``copy_limit``).
    """

    run_token: str
    refusal: RunScopeRefusal | None
    activity_kind: str | None = None
    target_root: str | None = None
    location_id: int | None = None
    copied_paths: tuple[str, ...] = ()
    history_copies: int | None = None
    run_copies: int | None = None
    history_finished: bool = True
    copy_limit: int | None = None
    pruned_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.refusal is not None and self.copied_paths:
            raise ValueError("a refused run scope carries no paths")
        if self.refusal is None and (
            self.activity_kind != "sync"
            or self.target_root is None
            or type(self.location_id) is not int
        ):
            raise ValueError("a run scope needs a sync run and its ledger location")
        degraded = self.refusal is RunScopeRefusal.DEGRADED_AUDIT
        too_many = self.refusal is RunScopeRefusal.TOO_MANY_COPIES
        if (
            (self.refusal is RunScopeRefusal.PRUNED) != (self.pruned_at is not None)
            or (degraded or too_many) != (self.history_copies is not None)
            or too_many != (self.copy_limit is not None)
            or (self.run_copies is not None and not degraded)
            or (not self.history_finished and not degraded)
        ):
            raise ValueError("run scope counts do not match its refusal")

    @property
    def history_holds_every_copy(self) -> bool:
        """Whether History holds as many copies as the ledger's whole count."""

        return self.run_copies is not None and self.history_copies == self.run_copies


@dataclass(frozen=True, slots=True)
class PlanScan:
    """Scan facts still needed for review after planning and admission."""

    directories: tuple[DirRecord, ...]
    warnings: tuple[ScanWarning, ...]
    recall: RecallSummary
    recall_keys: frozenset[str]

    @classmethod
    def from_scan(cls, scan: ScanResult) -> PlanScan:
        return cls(scan.directories, scan.warnings, scan_recall_summary(scan), recall_paths(scan))


@dataclass(frozen=True, slots=True)
class PlanArtifact:
    request: PlanRequest
    source_scan: PlanScan
    target_scan: PlanScan
    plan: Plan
    verdict: Verdict

    @classmethod
    def from_scans(
        cls, request: PlanRequest, source: ScanResult, target: ScanResult,
        plan: Plan, verdict: Verdict,
    ) -> PlanArtifact:
        return cls(request, PlanScan.from_scan(source), PlanScan.from_scan(target), plan, verdict)
