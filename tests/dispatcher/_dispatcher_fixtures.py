from __future__ import annotations

from dataclasses import dataclass
from threading import Event, Lock
from time import monotonic, sleep
from uuid import uuid4

from namisync.core.session import (
    Canceled,
    OperationResult,
    ResourceId,
    SessionRecord,
    SessionState,
    StoredSessionRecord,
)
from namisync.dispatcher import Dispatcher, PreparedSession, WorkflowRegistration
from namisync.dispatcher.store import InMemorySessionStore


def wait_for(dispatcher: Dispatcher, session_id, state: SessionState, timeout=2.0):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        record = dispatcher.get(session_id)
        if record.state is state and (
            state not in (
                SessionState.COMPLETED,
                SessionState.FAILED,
                SessionState.CANCELED,
                SessionState.REFUSED,
            )
            or record.result is not None
        ):
            return record
        sleep(0.005)
    raise AssertionError(f"session did not reach {state}: {dispatcher.get(session_id)}")


@dataclass
class Invocation:
    run_fn: object
    snapshot_checkpoint: object = b"continued"

    def run(self, context):
        return self.run_fn(context)

    def snapshot(self) -> object:
        return self.snapshot_checkpoint


def registration(
    run_for_checkpoint,
    *,
    supports_pause=False,
    resources=(),
    settle_canceled=None,
):
    def prepare(request):
        return PreparedSession(request, frozenset(resources))

    return WorkflowRegistration(
        prepare=prepare,
        open=lambda checkpoint: Invocation(run_for_checkpoint(checkpoint)),
        supports_pause=supports_pause,
        settle_canceled=settle_canceled,
    )


def completed(context):
    return OperationResult(SessionState.COMPLETED)


class RecordingSessionStore(InMemorySessionStore):
    def __init__(self) -> None:
        super().__init__()
        self.attempted: list[StoredSessionRecord] = []

    def put(self, record: StoredSessionRecord) -> None:
        self.attempted.append(record)
        super().put(record)


def assert_stored_record_matches(
    stored: StoredSessionRecord, live: SessionRecord
) -> None:
    assert type(stored) is StoredSessionRecord
    assert stored is live.stored
    assert not hasattr(stored, "checkpoint")
    assert stored.session_id == live.session_id
    assert stored.kind == live.kind
    assert stored.state is live.state
    assert stored.resources is live.resources
    assert stored.supports_pause is live.supports_pause
    assert stored.admission_order == live.admission_order
    assert stored.created_at == live.created_at
    assert stored.started_at == live.started_at
    assert stored.ended_at == live.ended_at
    assert stored.result is live.result


class GatedAcquireProvider:
    def __init__(self, gated_attempt: int = 1) -> None:
        self._gated_attempt = gated_attempt
        self.entered = Event()
        self.release = Event()
        self._lock = Lock()
        self._acquire_count = 0

    @property
    def acquire_count(self) -> int:
        with self._lock:
            return self._acquire_count

    def acquire(self, resources, canceled, on_external_wait=None):
        with self._lock:
            self._acquire_count += 1
            attempt = self._acquire_count
        if attempt == self._gated_attempt:
            self.entered.set()
            assert self.release.wait(2)
            if canceled():
                raise Canceled()

        class Lease:
            def release(self) -> None:
                return None

        return Lease()


HANG_GUARD = 10.0


def unique_resource(name: str) -> ResourceId:
    return ResourceId("volume", f"bulk-{name}-{uuid4().hex}")


def checkpoint_loop(entered: Event):
    def pauseable(context):
        entered.set()
        while True:
            context.checkpoint()
            sleep(0.005)

    return pauseable
