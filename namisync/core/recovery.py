"""Light desktop recovery records, independent of dispatcher metadata and History."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Iterable, Iterator, Protocol

from .execution import Commitment
from .models import VolumeId


MAX_RECOVERY_TASKS = 128
MAX_RECOVERY_FRAME = 1024 * 1024


@dataclass(frozen=True, slots=True)
class RecoveryFolder:
    volume_id: VolumeId
    relative_path: str


@dataclass(frozen=True, slots=True)
class RecoveryBrowse:
    """Literal submitted text only. A new scan admits its own roots."""

    paths: tuple[str, ...]
    record: bool


@dataclass(frozen=True, slots=True)
class RecoveryExecution:
    """The decision consumed by this attempt. It cannot reconstruct a plan."""

    plan_request_id: str
    revision: int
    commitment: Commitment
    verify_after_execute: bool


@dataclass(frozen=True, slots=True)
class RecoveryQueue:
    """An admission or deliberate pause. Never release a resuming record."""

    order: int
    created_at: datetime
    host_key: str
    source: str | None
    target: str | None
    location_id: int | None
    held: bool = False
    opening: bool = False
    audit_gap: bool = False
    started_at: datetime | None = None
    resuming: bool = False


@dataclass(frozen=True, slots=True)
class RecoveryTask:
    """One admitted Setup and the identity of its latest attempt, never permission to run."""

    task_id: str
    folders: tuple[RecoveryFolder, ...]
    options: str | None
    kind: str
    request_id: str
    session_id: str
    unresolved: bool
    predecessor_id: str | None = None
    predecessor_session: str | None = None
    predecessor_run: str | None = None
    close_only: bool = False
    last_run: str | None = None
    degraded: bool = False
    lost_inventory_audit: str | None = None
    ledger_instance_id: str | None = None
    execution_ran: bool = False
    execution: RecoveryExecution | None = None
    queue: RecoveryQueue | None = None
    family_id: str | None = None
    browse: RecoveryBrowse | None = None

    @property
    def history_family(self) -> str:
        """An older saved task starts its own History family."""
        return self.family_id or self.task_id


class RecoveryRefused(RuntimeError):
    """The expected state is still current. No change was made."""


class ResumeBlocked(RuntimeError):
    """Temporary obstacle found before restarting a paused workflow."""


class RecoveryUncertain(RuntimeError):
    """The commit could not be reconciled. No protected action may follow."""


class RecoveryStore(Protocol):
    def read(self) -> tuple[RecoveryTask, ...]: ...

    def commit(
        self, expected: tuple[RecoveryTask, ...], desired: tuple[RecoveryTask, ...],
        body: Iterable[bytes] | None = None,
    ) -> None: ...

    def load(self, task: RecoveryTask) -> Iterator[bytes]: ...

    def close(self) -> None: ...
