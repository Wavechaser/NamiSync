"""Domain-blind session dispatch and control."""

from namisync.core.exception_graph import retire_exception_graph
from namisync.core.session import SessionAdmissionRefused
from namisync.dispatcher.contracts import (
    AdmissionClosed,
    AuditObserver,
    BulkControlResult,
    ControlAction,
    ControlCode,
    ControlResult,
    ExitSummary,
    PreparedSession,
    SessionCleanupPending,
    SessionNotFound,
    SessionNotTerminal,
    ShutdownResult,
    UnknownWorkflowKind,
    WorkflowInvocation,
    WorkflowRegistration,
)
from namisync.dispatcher.custody import (
    InProcessResourceLockProvider,
    ResourceLease,
    ResourceLockProvider,
    WindowsNamedMutexProvider,
)
from namisync.dispatcher.dispatcher import AdmissionAttachment, Dispatcher
from namisync.dispatcher.event_bus import EventStream, UtcClock
from namisync.dispatcher.store import InMemorySessionStore

__all__ = [
    "AdmissionClosed",
    "AdmissionAttachment",
    "AuditObserver",
    "BulkControlResult",
    "ControlAction",
    "ControlCode",
    "ControlResult",
    "Dispatcher",
    "EventStream",
    "ExitSummary",
    "InMemorySessionStore",
    "InProcessResourceLockProvider",
    "PreparedSession",
    "ResourceLease",
    "ResourceLockProvider",
    "retire_exception_graph",
    "SessionAdmissionRefused",
    "SessionCleanupPending",
    "SessionNotFound",
    "SessionNotTerminal",
    "ShutdownResult",
    "UnknownWorkflowKind",
    "UtcClock",
    "WindowsNamedMutexProvider",
    "WorkflowInvocation",
    "WorkflowRegistration",
]
