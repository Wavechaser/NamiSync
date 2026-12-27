"""Public, domain-blind dispatcher collaborator contracts."""

from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass
from enum import StrEnum
from typing import Callable, Mapping, Protocol

from namisync.core.events import Envelope
from namisync.core.evidence import RecordingStatus
from namisync.core.session import (
    Disposition,
    FailureDetail,
    OperationResult,
    ResourceId,
    RunContext,
    SessionId,
    SessionRecord,
    SessionState,
    is_terminal,
)


@dataclass(frozen=True, slots=True)
class PreparedSession:
    """Detached opaque checkpoint plus generic resources required for custody.

    The registering adapter must detach request- and workflow-owned mutable
    state before construction; dispatcher deliberately cannot certify it.
    """

    checkpoint: object
    resources: frozenset[ResourceId] = frozenset()

    def __post_init__(self) -> None:
        if not all(isinstance(resource, ResourceId) for resource in self.resources):
            raise TypeError("prepared resources must contain ResourceId values")

    @classmethod
    def from_resource_keys(
        cls,
        checkpoint: object,
        resources: tuple[tuple[str, str], ...],
    ) -> PreparedSession:
        """Build generic custody ids without exposing core types to interfaces."""

        return cls(
            checkpoint,
            frozenset(ResourceId(namespace, key) for namespace, key in resources),
        )


class WorkflowInvocation(Protocol):
    """Fresh adapter-owned invocation materialized from a read-only checkpoint."""

    def run(self, context: RunContext) -> OperationResult: ...

    def snapshot(self) -> object:
        """Return continuation detached from invocation-owned mutable state."""


SchedulingKeyReader = Callable[[object], frozenset[Hashable]]


@dataclass(frozen=True, slots=True)
class WorkflowRegistration:
    """Detached-checkpoint adapter contract and capability metadata.

    ``prepare`` and invocation ``snapshot`` transfer detached checkpoints;
    ``open``, ``settle_canceled``, ``settle_failed`` and
    scheduling readers treat them as read-only, and ``open``
    materializes fresh invocation-owned state.

    ``settle_failed``, when present, finishes a session that has already run
    but failed before running again (custody, ``open`` or worker start), from
    its checkpoint and the failure, so the result keeps its completed work and
    its recording evidence. The failure is ``None`` when its diagnostic was
    omitted under the result bound; dispatcher adds that omission to the
    returned result's ``omitted_detail_count``. It must return a result
    projecting to ``FAILED`` with the given disposition; otherwise, or if it
    raises, the generic failure stands with the callback failure appended.

    Supply a direct ``read_scheduling_keys`` or an ``open_scheduling_reader``
    factory. The scheduler opens one fresh reader per distinct factory
    object each pass, outside all locks. A factory exception gives no keys
    for that session and the next session retries.

    The reader, when present, is called with the current
    checkpoint on the scheduler thread, outside every dispatcher lock, on
    every scheduler pass for every queued pending session of its kind; a pass
    follows each dispatcher state change of any session. It must therefore be
    cheap and must not block. It returns a ``frozenset`` of opaque hashable
    scheduling keys whose equality and hashing are plain values. Sessions
    sharing a key start one at a time in admission order, as for a shared
    resource, but keys are not custody: nothing is locked for them, and they
    are never stored, recorded or published. A reader that raises an
    ``Exception`` or answers with anything but a ``frozenset`` means no keys
    for that pass, never a refusal.
    """

    prepare: Callable[[object], PreparedSession]
    open: Callable[[object], WorkflowInvocation]
    supports_pause: bool = False
    settle_canceled: Callable[[object, Disposition], OperationResult] | None = None
    settle_failed: (
        Callable[[object, Disposition, FailureDetail | None], OperationResult]
        | None
    ) = None
    read_scheduling_keys: SchedulingKeyReader | None = None
    open_scheduling_reader: Callable[[], SchedulingKeyReader] | None = None

    def __post_init__(self) -> None:
        if (
            self.read_scheduling_keys is not None
            and self.open_scheduling_reader is not None
        ):
            raise ValueError("supply only one scheduling reader or factory")

    @property
    def has_scheduling_reader(self) -> bool:
        return (
            self.read_scheduling_keys is not None
            or self.open_scheduling_reader is not None
        )


Registry = Mapping[str, WorkflowRegistration]


class AuditObserver(Protocol):
    """Admission-time reliable observer implemented outside dispatcher."""

    def on_event(self, envelope: Envelope) -> RecordingStatus: ...

    def flush(self) -> None:
        """Idempotently publish the currently buffered reliable-event prefix."""
        ...

    def finalize(self, result: OperationResult) -> RecordingStatus: ...

    def close(self) -> None: ...


AuditObserverFactory = Callable[[SessionRecord], AuditObserver | None]


class ControlCode(StrEnum):
    ACCEPTED = "accepted"
    NOT_FOUND = "not-found"
    ILLEGAL_STATE = "illegal-state"
    UNSUPPORTED = "unsupported"


class ControlAction(StrEnum):
    PAUSE = "pause"
    RESUME = "resume"
    CANCEL = "cancel"


def control_decision(
    action: ControlAction, state: SessionState, supports_pause: bool
) -> ControlCode:
    """Return the state-preserving control decision for the frozen matrix."""

    if action is ControlAction.PAUSE:
        if not supports_pause:
            return ControlCode.UNSUPPORTED
        return (
            ControlCode.ACCEPTED
            if state is SessionState.RUNNING
            else ControlCode.ILLEGAL_STATE
        )
    if action is ControlAction.RESUME:
        return (
            ControlCode.ACCEPTED
            if state in (SessionState.PAUSED, SessionState.INTERRUPTED)
            else ControlCode.ILLEGAL_STATE
        )
    if action is ControlAction.CANCEL:
        return (
            ControlCode.ACCEPTED
            if not is_terminal(state) and state is not SessionState.CANCELING
            else ControlCode.ILLEGAL_STATE
        )
    raise ValueError(f"unknown control action: {action!r}")


@dataclass(frozen=True, slots=True)
class ControlResult:
    code: ControlCode
    session_id: SessionId
    before: SessionState | None
    after: SessionState | None
    detail: str

    @property
    def accepted(self) -> bool:
        return self.code is ControlCode.ACCEPTED


@dataclass(frozen=True, slots=True)
class BulkControlResult:
    """Counts from one point-in-time Pause all, Resume all or Cancel all.

    Pause all counts ``paused`` (running sessions asked to pause, and resumed
    runs returned from pending to paused with their continuation), ``held``
    (pending sessions that never started, now paused), ``already_pausing``,
    and ``still_running`` (running sessions whose kind cannot pause); it
    counts no canceling, paused or terminal session. Resume all counts
    ``resumed``. Cancel all counts ``canceling``: sessions whose cancellation
    this call requested, not ones already asked to cancel.
    """

    paused: int = 0
    held: int = 0
    already_pausing: int = 0
    still_running: int = 0
    resumed: int = 0
    canceling: int = 0


@dataclass(frozen=True, slots=True)
class ExitSummary:
    """Activity at the exit request and outcomes once requested pauses settle."""

    active: int = 0
    paused: int = 0
    held: int = 0
    unsaved: int = 0
    stopping: int = 0
    uncertain: int = 0


@dataclass(frozen=True, slots=True)
class ShutdownResult:
    complete: bool
    unfinished: tuple[SessionId, ...]
    custody_released: bool


class UnknownWorkflowKind(KeyError):
    pass


class AdmissionClosed(RuntimeError):
    pass


class SessionNotFound(KeyError):
    pass


class SessionNotTerminal(RuntimeError):
    pass


class SessionCleanupPending(RuntimeError):
    """A terminal session is settled but its owned cleanup is unfinished."""
