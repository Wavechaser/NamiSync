"""Domain-blind session admission, scheduling, control, and custody."""

from __future__ import annotations

from collections import deque
from collections.abc import Hashable
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from threading import Condition, Event, Lock, Thread, current_thread
from time import monotonic
from typing import Callable
from uuid import uuid4

from namisync.core.exception_graph import (
    retire_exception_graph,
    retired_failure_detail,
)
from namisync.core.evidence import RecordingStatus
from namisync.core.events import StateChanged
from namisync.core.recovery import RecoveryRefused, RecoveryUncertain, ResumeBlocked
from namisync.core.session import (
    Canceled,
    Disposition,
    FailureDetail,
    OperationResult,
    PauseRequested,
    ResourceId,
    ResultItem,
    SessionAdmissionRefused,
    SessionId,
    SessionProgress,
    SessionRecord,
    SessionState,
    SessionStore,
    StoredSessionRecord,
    is_terminal,
    normalize_result_diagnostics,
    require_transition,
    result_terminal_state,
    run_session,
    session_progress,
)
from namisync.dispatcher.contracts import (
    AdmissionClosed,
    AuditObserverFactory,
    BulkControlResult,
    ControlCode,
    ControlAction,
    ControlResult,
    ExitSummary,
    Registry,
    SchedulingKeyReader,
    SessionCleanupPending,
    SessionNotFound,
    SessionNotTerminal,
    ShutdownResult,
    UnknownWorkflowKind,
    WorkflowInvocation,
    WorkflowRegistration,
    control_decision,
)
from namisync.dispatcher.custody import (
    ResourceLease,
    ResourceLockProvider,
    default_lock_provider,
)
from namisync.dispatcher.event_bus import (
    AuditCutoff,
    EventHub,
    EventHubCloseStatus,
    EventStream,
    UtcClock,
)


_AdmissionRollback = Callable[[], None]
_AdmissionAttach = Callable[[SessionId, EventStream], _AdmissionRollback]
_AdmissionCommit = Callable[[SessionRecord], bool]
_KeyRequests = tuple[tuple[SessionRecord, WorkflowRegistration], ...]
# A reading is fresh only while its session's record is the same object.
_KeyReadings = dict[SessionId, tuple[SessionRecord, frozenset[Hashable]]]
_WORKER_RETIRE_POLL_SECONDS = 0.01


class AdmissionAttachment:
    """Expose one retryable rollback even when attachment itself raises."""

    __slots__ = ("_callbacks", "commit")

    def __init__(
        self,
        attach: _AdmissionAttach,
        rollback: _AdmissionRollback,
        *,
        commit: _AdmissionCommit | None = None,
    ) -> None:
        if not callable(attach) or not callable(rollback):
            raise TypeError("admission attachment callbacks must be callable")
        self._callbacks = (attach, rollback)
        if commit is not None and not callable(commit):
            raise TypeError("admission commit must be callable")
        self.commit = commit

    def capture(self) -> tuple[_AdmissionAttach, _AdmissionRollback]:
        """Return one validated callback-pair snapshot."""

        if type(self) is not AdmissionAttachment:
            raise TypeError("admission attachment subclasses are not accepted")
        callbacks = self._callbacks
        if type(callbacks) is not tuple or len(callbacks) != 2:
            raise TypeError("admission attachment callbacks are invalid")
        attach, rollback = callbacks
        if not callable(attach) or not callable(rollback):
            raise TypeError("admission attachment callbacks must be callable")
        return attach, rollback

    def __call__(
        self,
        session_id: SessionId,
        stream: EventStream,
    ) -> _AdmissionRollback:
        attach, rollback = self.capture()
        attached_rollback = attach(session_id, stream)
        if attached_rollback is not rollback:
            raise TypeError(
                "admission attachment returned a different rollback callback"
            )
        return attached_rollback


def _project_worker_exception(
    error: Exception,
    disposition: Disposition,
) -> OperationResult | None:
    """Replace a raw pre-run failure with fixed terminal truth.

    ``None`` means cancellation. No pause can be accepted before ``RUNNING``,
    so a ``PauseRequested`` from custody, ``open`` or cancellation settlement
    is an adapter failure like any other exception, never a pause.
    """

    if isinstance(error, Canceled):
        retire_exception_graph(error)
        return None
    try:
        result = normalize_result_diagnostics(
            OperationResult(
                status=SessionState.FAILED,
                disposition=disposition,
                error=retired_failure_detail(error),
            )
        )
    except Exception as diagnostic_error:
        retire_exception_graph(diagnostic_error)
        result = OperationResult(
            status=SessionState.FAILED,
            disposition=disposition,
            omitted_detail_count=1,
        )
    except BaseException as diagnostic_fatal:
        retire_exception_graph(diagnostic_fatal)
        raise
    return result


class _Control:
    def __init__(self) -> None:
        self._pause = False
        self._cancel = False
        self._lock = Lock()

    def request_pause(self) -> None:
        with self._lock:
            self._pause = True

    def request_cancel(self) -> None:
        with self._lock:
            self._cancel = True

    def reset(self) -> None:
        with self._lock:
            self._pause = False
            self._cancel = False

    def cancel_requested(self) -> bool:
        with self._lock:
            return self._cancel

    def checkpoint(self) -> None:
        with self._lock:
            cancel = self._cancel
            pause = self._pause
        if cancel:
            raise Canceled()
        if pause:
            raise PauseRequested()


class _DegradedAuditObserver:
    """Sentinel that projects observer-construction failure onto audit status."""

    def on_event(self, envelope) -> RecordingStatus:
        raise RuntimeError("audit observer is unavailable") from None

    def flush(self) -> None:
        pass

    def finalize(self, result: OperationResult) -> RecordingStatus:
        raise RuntimeError("audit observer is unavailable") from None

    def close(self) -> None:
        pass


@dataclass(frozen=True, slots=True)
class _WorkerKey:
    session_id: SessionId
    generation: int


@dataclass(frozen=True, slots=True)
class _WorkerAttempt:
    key: _WorkerKey
    resources: tuple[ResourceId, ...]
    thread: Thread
    # Set under ``_condition`` when Pause all holds the session before this
    # attempt entered RUNNING. It belongs to the attempt, not ``_Control``:
    # a resume resets the control but must not revive this attempt.
    withdrawn: Event = field(default_factory=Event)
    # Set under ``_condition`` and the session's publication lock once a
    # pre-run failure of a started session commits to ``settle_failed``; Pause
    # all then leaves the still-PENDING session alone instead of holding it.
    settling: Event = field(default_factory=Event)


@dataclass(slots=True)
class _AdmissionCleanup:
    """Retained ownership for an unpublished admission that failed cleanup."""

    session_id: SessionId
    hub: EventHub | None
    stream: EventStream | None
    rollback: _AdmissionRollback | None
    store_pending: bool
    failure_seen: bool = False

    @property
    def complete(self) -> bool:
        return (
            self.rollback is None
            and self.stream is None
            and self.hub is None
            and not self.store_pending
        )


@dataclass(slots=True)
class _AdmissionLiability:
    transferred: bool = False


@dataclass(frozen=True, slots=True)
class _AdmissionCleanupAttempt:
    cleanup: _AdmissionCleanup
    thread: Thread
    start_complete: Event


class _StaleWorkerAttempt(BaseException):
    """Stop a superseded private worker without creating a second result."""


class Dispatcher:
    """Schedule generic registered sessions by their required resources."""

    def __init__(
        self,
        registry: Registry,
        *,
        store: SessionStore | None = None,
        lock_provider: ResourceLockProvider | None = None,
        clock=None,
        audit_observer_factory: AuditObserverFactory | None = None,
        replay_capacity: int = 128,
        subscriber_capacity: int = 64,
        audit_capacity: int = 64,
        audit_timeout: float = 5.0,
        audit_offer_timeout: float = 5.0,
        audit_flush_interval: float = 1.0,
    ) -> None:
        self._registry = dict(registry)
        self._store = store
        self._lock_provider = (
            lock_provider if lock_provider is not None else default_lock_provider()
        )
        self._clock = clock if clock is not None else UtcClock()
        self._audit_factory = audit_observer_factory or (lambda record: None)
        self._replay_capacity = replay_capacity
        self._subscriber_capacity = subscriber_capacity
        self._audit_capacity = audit_capacity
        self._audit_timeout = audit_timeout
        self._audit_offer_timeout = audit_offer_timeout
        self._audit_flush_interval = audit_flush_interval
        self._exit_audit = AuditCutoff()

        self._condition = Condition()
        self._records: dict[SessionId, SessionRecord] = {}
        self._controls: dict[SessionId, _Control] = {}
        self._hubs: dict[SessionId, EventHub] = {}
        self._state_publication_locks: dict[SessionId, Lock] = {}
        # One bulk control at a time: only a bulk call holds several
        # publication locks, so their acquisition order needs no global rule.
        self._bulk_control_lock = Lock()
        self._closing: set[SessionId] = set()
        self._cleanup_irreversible: set[SessionId] = set()
        self._item_events: dict[SessionId, list[ResultItem]] = {}
        self._pending: deque[SessionId] = deque()
        self._blocked_by: dict[SessionId, SessionId] = {}
        self._worker_generation = 0
        self._reserved: dict[ResourceId, _WorkerKey] = {}
        # Scheduling keys are admission order only, never custody or records.
        self._reserved_keys: dict[Hashable, _WorkerKey] = {}
        self._leases: dict[_WorkerKey, ResourceLease] = {}
        self._workers: dict[_WorkerKey, _WorkerAttempt] = {}
        self._current_workers: dict[SessionId, _WorkerKey] = {}
        self._retiring_workers: set[_WorkerKey] = set()
        self._admitting = 0
        self._admission_order = 0
        self._queued: set[SessionId] = set()
        self._unopened: set[SessionId] = set()
        self._unsaved_pauses: set[SessionId] = set()
        self._preparing_exit = False
        self._resume_generation = 0
        self._quiescing = False
        self._save_queue = None
        self._save_pause = None
        self._clear_pause = None
        self._accepting = True
        self._admission_liability_claimed = False
        self._admission_cleanups: dict[SessionId, _AdmissionCleanup] = {}
        self._admission_cleanup_attempt: _AdmissionCleanupAttempt | None = None
        self._custody_failed = False
        self._scheduler = Thread(
            target=self._schedule,
            name="namisync-dispatcher",
            daemon=True,
        )
        self._scheduler.start()

    def bind_queue(self, save: Callable[[tuple[SessionId, ...], str], None], *,
                   next_order: int = 0, save_pause=None, clear_pause=None) -> None:
        self._admission_order = max(self._admission_order, next_order)
        self._save_queue = save
        self._save_pause = save_pause
        self._clear_pause = clear_pause

    def _change_queue_locked(self, ids, action: str) -> None:
        if action == "exit":
            # Admission already guarantees a hold on restart. The live
            # hold survives Stay and requires no second recovery write.
            return
        queued = tuple(key for key in ids if key in self._queued)
        if not queued:
            return
        if self._quiescing:
            raise RecoveryRefused("The saved queue is closing.")
        if action == "release" and self._unopened.intersection(queued):
            raise RecoveryRefused("Open the saved task before resuming it.")
        self._save_queue(queued, action)
        if action == "consume":
            self._queued.difference_update(queued)
            self._unopened.difference_update(queued)

    def restore_held(self, record: SessionRecord, last_sequence: int, degraded: bool) -> None:
        """Adopt one existing admission, with no preparation, event or scheduler entry."""
        key = record.session_id
        with self._condition:
            if self._quiescing or key in self._records or not self._accepting:
                raise AdmissionClosed("cannot restore this session")
            if (record.state is not SessionState.PAUSED
                    or not self._registry[record.kind].supports_pause or self._save_queue is None):
                raise ValueError("expected a saved hold")
            hub = self._open_hub(record, last_sequence, degraded)
            if self._store is not None:
                self._store.put(record.stored)
            self._admission_order = max(self._admission_order, record.admission_order + 1)
            self._records[key] = record
            self._controls[key] = _Control()
            self._hubs[key] = hub
            self._state_publication_locks[key] = Lock()
            self._item_events[key] = []
            self._queued.add(key)
            self._unopened.add(key)

    def open_held(self, key: SessionId, load: Callable[[object], object], *,
                  publish: Callable[[], None] = lambda: None) -> None:
        # The adapter owns one loader per task. A never-started admission
        # can still be withdrawn while its private input is being built.
        with self._condition:
            if key not in self._unopened or self._quiescing:
                raise RecoveryRefused("Saved work is no longer available.")
            record = self._records[key]
            lock = self._state_publication_locks[key]
        checkpoint, items = load(record.checkpoint)
        restored = SessionRecord._from_stored(record.stored, checkpoint)
        events = list(items)
        with lock:
            with self._condition:
                if (self._records.get(key) is not record or key not in self._unopened
                        or self._quiescing):
                    raise RecoveryRefused("Saved work is no longer available.")
            publish()
            with self._condition:
                self._item_events[key] = events
                self._records[key] = restored
                self._unopened.remove(key)

    def limit_exit_audit(self, deadline: float) -> None:
        """One irreversible cutoff shared by existing and in-flight admissions."""
        self._exit_audit.deadline = min(self._exit_audit.deadline, deadline)

    def prepare_exit(self) -> ExitSummary:
        """Fence starts and pause now, then account for any admission in flight."""
        with self._condition:
            self._preparing_exit = True
            existing = set(self._records)
            active = sum(
                not is_terminal(record.state)
                and not self._user_may_release(record, self._controls[key])
                for key, record in self._records.items()
            )
            # Fence workers that have already left the scheduler. Like
            # Pause all, leave a committed pre-run settlement alone.
            for key, worker in self._current_workers.items():
                attempt = self._workers[worker]
                if self._records[key].state is SessionState.PENDING and not attempt.settling.is_set():
                    attempt.withdrawn.set()
        self._pause_all("exit")
        with self._condition:
            self._condition.wait_for(lambda: not self._admitting)
            late = len(self._records.keys() - existing)
        if late:
            # These started admission before the fence. The scheduler
            # cannot start them even if they published after Pause all.
            self._pause_all("exit")
        with self._condition:
            self._condition.wait_for(lambda: all(
                record.state is not SessionState.PAUSING for record in self._records.values()
            ))
            return self._exit_summary_locked(active + late)

    def stay_open(self) -> None:
        """Lift the reversible fence only. Resume remains an explicit control."""
        with self._condition:
            # A command opening saved inputs before or during the decision
            # cannot release work that the user just chose to leave paused.
            self._resume_generation += 1
            self._preparing_exit = False
            self._condition.notify_all()

    def resume_generation(self) -> int:
        """Capture at the start of a Resume command, before loading any inputs."""
        with self._condition:
            return self._resume_generation

    def stopping_count(self) -> int:
        with self._condition:
            return self._exit_summary_locked(0).stopping

    def _exit_summary_locked(self, active: int) -> ExitSummary:
        paused = held = unsaved = stopping = uncertain = 0
        for key, record in self._records.items():
            if self._is_settled(record):
                continue
            if not self._user_may_release(record, self._controls[key]):
                stopping += 1
            elif record.stored.resume_notice == "recovery-uncertain":
                uncertain += 1
            elif key in self._unsaved_pauses:
                unsaved += 1
            elif key not in self._queued:
                # A hold on non-resumable work lasts only through Stay.
                stopping += 1
            elif record.started_at is None:
                held += 1
            else:
                paused += 1
        return ExitSummary(active, paused, held, unsaved, stopping, uncertain)

    def quiesce_queue(self) -> None:
        """Fence new starts first, including workers already waiting for custody."""
        with self._condition:
            self._quiescing = True
            # A live-only pause ends as an interruption on desktop exit.
            # Shutdown must not turn it into an explicit cancellation.
            self._queued.update(
                key for key in self._unsaved_pauses
                if self._records[key].state in (SessionState.PAUSED, SessionState.PENDING)
                and not self._controls[key].cancel_requested()
            )
            for session_id in self._queued:
                self._withdraw_locked(session_id)
            self._condition.notify_all()

    def submit(
        self,
        kind: str,
        request: object,
        *,
        attach: _AdmissionAttach | AdmissionAttachment | None = None,
    ) -> SessionId:
        with self._condition:
            if not self._accepting or self._preparing_exit:
                raise AdmissionClosed("dispatcher is no longer accepting sessions")
            registration = self._registry.get(kind)
            if registration is not None:
                self._admitting += 1
        if registration is None:
            raise UnknownWorkflowKind(kind)
        try:
            attachment_rollback: _AdmissionRollback | None = None
            if isinstance(attach, AdmissionAttachment):
                captured_attach, attachment_rollback = attach.capture()
            else:
                captured_attach = attach
                if captured_attach is not None and not callable(captured_attach):
                    raise TypeError("admission attach callback must be callable")
            return self._admit(
                kind,
                request,
                registration,
                attach=captured_attach,
                attachment_rollback=attachment_rollback,
                commit=attach.commit if isinstance(attach, AdmissionAttachment) else None,
            )
        finally:
            with self._condition:
                self._admitting -= 1
                self._condition.notify_all()

    def _admit(
        self,
        kind: str,
        request: object,
        registration: WorkflowRegistration,
        *,
        attach: _AdmissionAttach | None,
        attachment_rollback: _AdmissionRollback | None,
        commit: _AdmissionCommit | None,
    ) -> SessionId:
        if not self._claim_admission_liability():
            self._start_admission_cleanup_worker(self._audit_timeout)
            raise self._admission_cleanup_pending()
        liability = _AdmissionLiability()
        try:
            prepared = registration.prepare(request)
            resources = tuple(sorted(prepared.resources))
            return self._admit_owned(
                kind,
                prepared.checkpoint,
                resources,
                registration,
                attach=attach,
                attachment_rollback=attachment_rollback,
                commit=commit,
                liability=liability,
            )
        finally:
            if not liability.transferred:
                self._release_admission_liability()

    def _claim_admission_liability(self) -> bool:
        with self._condition:
            if not self._accepting:
                raise AdmissionClosed("dispatcher stopped during admission")
            self._reap_admission_cleanup_attempt_locked()
            if (
                self._admission_liability_claimed
                or self._admission_cleanup_attempt is not None
            ):
                return False
            self._admission_liability_claimed = True
            return True

    def _release_admission_liability(self) -> None:
        with self._condition:
            assert self._admission_liability_claimed
            self._admission_liability_claimed = False
            self._condition.notify_all()

    def _admit_owned(
        self,
        kind: str,
        checkpoint: object,
        resources: tuple[ResourceId, ...],
        registration: WorkflowRegistration,
        *,
        attach: _AdmissionAttach | None,
        attachment_rollback: _AdmissionRollback | None,
        commit: _AdmissionCommit | None,
        liability: _AdmissionLiability,
    ) -> SessionId:
        session_id = SessionId(uuid4().hex)
        created_at = self._now()
        with self._condition:
            if not self._accepting:
                raise AdmissionClosed("dispatcher stopped during admission")
            admission_order = self._admission_order
            self._admission_order += 1
        stored = StoredSessionRecord(
            session_id=session_id,
            kind=kind,
            state=SessionState.PENDING,
            resources=resources,
            supports_pause=registration.supports_pause,
            admission_order=admission_order,
            created_at=created_at,
        )
        record = SessionRecord._from_stored(stored, checkpoint)
        hub = self._open_hub(record)
        stream: EventStream | None = None
        rollback: _AdmissionRollback | None = None
        attachment_started = False
        publication_lock = Lock()
        committed = queued = False
        try:
            if self._store is not None:
                self._store.put(stored)
            if attach is not None:
                stream = hub.subscribe()
                attachment_started = True
                attached_rollback = attach(session_id, stream)
                if not callable(attached_rollback):
                    raise TypeError(
                        "admission attach callback must return a rollback callback"
                    )
                if (
                    attachment_rollback is not None
                    and attached_rollback is not attachment_rollback
                ):
                    raise TypeError(
                        "admission attachment returned a different rollback callback"
                    )
                rollback = attached_rollback
            if commit is not None:
                # Reserve final acceptance against shutdown. No storage or
                # attachment callback runs under the scheduler condition.
                with self._condition:
                    if not self._accepting:
                        raise AdmissionClosed("dispatcher stopped during admission")
                queued = commit(record)
                committed = True
            with publication_lock:
                with self._condition:
                    if not committed and not self._accepting:
                        raise AdmissionClosed(
                            "dispatcher stopped during admission"
                        )
                    self._publish_admission(record, hub, publication_lock, committed, queued)
        except BaseException as error:
            if committed:
                raise
            retire_exception_graph(error)
            if rollback is None and attachment_started:
                rollback = attachment_rollback
            cleanup = _AdmissionCleanup(
                session_id=session_id,
                hub=hub,
                stream=stream,
                rollback=rollback,
                store_pending=self._store is not None,
            )
            with self._condition:
                assert self._admission_liability_claimed
                assert not self._admission_cleanups
                self._admission_cleanups[session_id] = cleanup
                liability.transferred = True
                self._condition.notify_all()
            attempt = self._start_admission_cleanup_worker(self._audit_timeout)
            if attempt is not None:
                try:
                    self._join_admission_cleanup_worker(
                        attempt,
                        monotonic() + max(0.0, self._audit_timeout),
                    )
                except BaseException as cleanup_error:
                    retire_exception_graph(cleanup_error)
            raise
        return session_id

    def _open_hub(self, record, last_sequence=0, degraded=False):
        session_id = record.session_id
        try:
            observer = self._audit_factory(record)
        except SessionAdmissionRefused:
            # Before store, hub, attachment or publication: the caller's
            # liability release leaves nothing admitted.
            raise
        except BaseException as error:
            retire_exception_graph(error)
            if record.state is SessionState.PAUSED:
                raise RecoveryRefused("Could not reopen the saved History prefix.") from None
            observer = _DegradedAuditObserver()
        try:
            return EventHub(
                last_sequence=last_sequence, degraded=degraded,
                session_id=session_id,
                initial_state=record.state,
                clock=self._clock,
                observer=observer,
                replay_capacity=self._replay_capacity,
                subscriber_capacity=self._subscriber_capacity,
                audit_capacity=self._audit_capacity,
                audit_timeout=self._audit_timeout,
                audit_offer_timeout=self._audit_offer_timeout,
                audit_flush_interval=self._audit_flush_interval,
                exit_audit=self._exit_audit,
            )
        except ValueError:
            # A capacity or interval this dispatcher was configured with was
            # refused before the hub took the observer, so it is closed here.
            if observer is not None:
                observer.close()
            raise

    def _publish_admission(self, record, hub, publication_lock, committed, queued):
        session_id = record.session_id
        # Keep the acceptance decision, first observable event,
        # and map/pending publication in one transaction.  An
        # adopted sink may react to PENDING immediately; any
        # dispatcher lookup it makes must wait until publication
        # completes instead of observing an unpublished session.
        try:
            hub.emit(StateChanged(SessionState.PENDING))
        except BaseException as error:
            if not committed:
                raise
            # The accepted record remains the authoritative
            # observation even when the first delivery fails.
            retire_exception_graph(error)
        try:
            self._records[session_id] = record
            self._controls[session_id] = _Control()
            self._hubs[session_id] = hub
            self._state_publication_locks[session_id] = publication_lock
            self._item_events[session_id] = []
            if queued:
                self._queued.add(session_id)
            if not queued or not self._quiescing:
                self._pending.append(session_id)
        except BaseException:
            self._pending = deque(
                item for item in self._pending if item != session_id
            )
            self._item_events.pop(session_id, None)
            self._state_publication_locks.pop(session_id, None)
            self._hubs.pop(session_id, None)
            self._controls.pop(session_id, None)
            self._records.pop(session_id, None)
            raise
        if not self._accepting and not queued:
            # Shutdown took its candidate snapshot during commit.
            # It waits for this submit and the scheduler is still
            # here to settle the cancellation without running it.
            self._cancel_with_publication_lock(session_id)
        self._condition.notify_all()

    def _attempt_admission_cleanup(
        self,
        cleanup: _AdmissionCleanup,
        timeout: float,
    ) -> None:
        if cleanup.rollback is not None:
            try:
                cleanup.rollback()
            except BaseException as error:
                cleanup.failure_seen = True
                retire_exception_graph(error)
            else:
                cleanup.rollback = None
        if cleanup.stream is not None:
            try:
                cleanup.stream.close()
            except BaseException as error:
                cleanup.failure_seen = True
                retire_exception_graph(error)
            else:
                cleanup.stream = None
        if cleanup.hub is not None:
            try:
                close_status = cleanup.hub.close(timeout)
            except BaseException as error:
                cleanup.failure_seen = True
                retire_exception_graph(error)
            else:
                if close_status is EventHubCloseStatus.COMPLETE:
                    cleanup.hub = None
                else:
                    cleanup.failure_seen = True
        if cleanup.store_pending and self._store is not None:
            try:
                self._store.drop(cleanup.session_id)
            except BaseException as error:
                cleanup.failure_seen = True
                retire_exception_graph(error)
            else:
                cleanup.store_pending = False

    def _start_admission_cleanup_worker(
        self,
        timeout: float,
    ) -> _AdmissionCleanupAttempt | None:
        start_complete = Event()
        with self._condition:
            self._reap_admission_cleanup_attempt_locked()
            current = self._admission_cleanup_attempt
            if current is not None:
                return current
            pending = tuple(self._admission_cleanups.values())
            assert len(pending) <= 1
            if not pending:
                return None
            cleanup = pending[0]
            thread = Thread(
                target=self._run_admission_cleanup_worker,
                args=(cleanup, max(0.0, timeout), start_complete),
                name=f"namisync-admission-cleanup-{cleanup.session_id}",
                daemon=True,
            )
            attempt = _AdmissionCleanupAttempt(cleanup, thread, start_complete)
            self._admission_cleanup_attempt = attempt
        try:
            thread.start()
        except BaseException as error:
            cleanup.failure_seen = True
            started = thread.ident is not None
            retire_exception_graph(error)
            with self._condition:
                if not started and self._admission_cleanup_attempt is attempt:
                    self._admission_cleanup_attempt = None
                self._condition.notify_all()
            start_complete.set()
            return attempt if started else None
        start_complete.set()
        return attempt

    def _run_admission_cleanup_worker(
        self,
        cleanup: _AdmissionCleanup,
        timeout: float,
        start_complete: Event,
    ) -> None:
        start_complete.wait()
        try:
            self._attempt_admission_cleanup(cleanup, timeout)
        finally:
            with self._condition:
                attempt = self._admission_cleanup_attempt
                assert attempt is not None
                assert attempt.thread is current_thread()
                assert attempt.cleanup is cleanup
                if (
                    cleanup.complete
                    and self._admission_cleanups.get(cleanup.session_id) is cleanup
                ):
                    self._admission_cleanups.pop(cleanup.session_id, None)
                    assert self._admission_liability_claimed
                    self._admission_liability_claimed = False
                self._condition.notify_all()

    def _join_admission_cleanup_worker(
        self,
        attempt: _AdmissionCleanupAttempt,
        deadline: float,
    ) -> None:
        if attempt.thread is current_thread():
            return
        remaining = max(0.0, deadline - monotonic())
        if not attempt.start_complete.wait(remaining):
            return
        if attempt.thread.ident is None:
            return
        attempt.thread.join(max(0.0, deadline - monotonic()))
        with self._condition:
            self._reap_admission_cleanup_attempt_locked()

    def _reap_admission_cleanup_attempt_locked(self) -> None:
        attempt = self._admission_cleanup_attempt
        if (
            attempt is None
            or not attempt.start_complete.is_set()
            or attempt.thread.ident is None
            or attempt.thread.is_alive()
        ):
            return
        self._admission_cleanup_attempt = None
        self._condition.notify_all()

    def _retry_admission_cleanups(self, deadline: float) -> None:
        attempt = self._start_admission_cleanup_worker(
            max(0.0, deadline - monotonic())
        )
        if attempt is not None:
            self._join_admission_cleanup_worker(attempt, deadline)

    def local_blocker(self, session_id: SessionId) -> SessionId | None:
        """One local owner from the last scheduling pass, while both still wait or run."""
        with self._condition:
            owner = self._blocked_by.get(session_id)
            if session_id in self._pending and (owner in self._pending or owner in self._current_workers):
                return owner
            return None

    def get(self, session_id: SessionId) -> SessionRecord:
        with self._condition:
            record = self._records.get(session_id)
        if record is None:
            raise SessionNotFound(str(session_id))
        return record

    def list(
        self, query: Callable[[SessionRecord], bool] | None = None
    ) -> tuple[SessionRecord, ...]:
        with self._condition:
            records = tuple(
                sorted(self._records.values(), key=lambda item: item.admission_order)
            )
        if query is None:
            return records
        return tuple(record for record in records if query(record))

    def subscribe(
        self, session_id: SessionId, from_seq: int | None = None
    ) -> EventStream:
        with self._condition:
            while (
                session_id in self._closing
                and self._accepting
                and session_id not in self._cleanup_irreversible
            ):
                self._condition.wait()
            if session_id in self._closing:
                raise self._cleanup_pending(session_id)
            publication_lock = self._state_publication_locks.get(session_id)
            if publication_lock is None:
                raise SessionNotFound(str(session_id))
        with publication_lock:
            with self._condition:
                if session_id in self._closing:
                    raise self._cleanup_pending(session_id)
                hub = self._hubs.get(session_id)
                if hub is None:
                    raise SessionNotFound(str(session_id))
            try:
                return hub.subscribe(from_seq)
            except RuntimeError as error:
                retire_exception_graph(error)
            raise SessionNotFound(str(session_id)) from None

    def pause(self, session_id: SessionId) -> ControlResult:
        publication_lock = self._publication_lock_for(session_id)
        if publication_lock is None:
            return self._missing_control(session_id)
        with publication_lock:
            with self._condition:
                record = self._records.get(session_id)
                if record is None:
                    return self._missing_control(session_id)
                decision = control_decision(
                    ControlAction.PAUSE, record.state, record.supports_pause
                )
                if decision is ControlCode.UNSUPPORTED:
                    return ControlResult(
                        ControlCode.UNSUPPORTED,
                        session_id,
                        record.state,
                        record.state,
                        "this registered session kind does not support pause",
                    )
                if decision is not ControlCode.ACCEPTED:
                    return self._illegal_control(record, "pause")
                self._controls[session_id].request_pause()
                updated, hub = self._transition_locked(
                    session_id, SessionState.PAUSING
                )
            hub.emit(StateChanged(updated.state))
        return ControlResult(
            ControlCode.ACCEPTED,
            session_id,
            record.state,
            updated.state,
            "pause requested; custody releases after the next checkpoint",
        )

    def resume(self, session_id: SessionId, *, generation: int | None = None) -> ControlResult:
        if generation is None:
            generation = self.resume_generation()
        publication_lock = self._publication_lock_for(session_id)
        if publication_lock is None:
            return self._missing_control(session_id)
        with publication_lock:
            with self._condition:
                record = self._records.get(session_id)
                if record is None:
                    return self._missing_control(session_id)
                if self._preparing_exit or generation != self._resume_generation:
                    return ControlResult(
                        ControlCode.ILLEGAL_STATE, session_id, record.state, record.state,
                        "Close interrupted Resume. Select Resume again to continue.",
                    )
                if control_decision(
                    ControlAction.RESUME, record.state, record.supports_pause
                ) is not ControlCode.ACCEPTED:
                    return self._illegal_control(record, "resume")
                if record.state is SessionState.PAUSED and not (
                    self._user_may_release(record, self._controls[session_id])
                ):
                    return ControlResult(
                        ControlCode.ILLEGAL_STATE,
                        session_id,
                        record.state,
                        record.state,
                        "cancel already accepted; the session settles as canceled",
                    )
                self._change_queue_locked((session_id,), "release")
                updated, hub = self._release_locked(session_id)
                self._condition.notify_all()
            hub.emit(StateChanged(updated.state))
        return ControlResult(
            ControlCode.ACCEPTED,
            session_id,
            record.state,
            updated.state,
            "session returned to the back of resource admission",
        )

    def pause_all(self) -> BulkControlResult:
        """Pause what can pause and hold what has not started, atomically.

        Point in time, not a mode: sessions admitted afterwards run normally.
        """

        return self._pause_all("hold")

    def _pause_all(self, action: str) -> BulkControlResult:
        counts = dict.fromkeys(
            ("paused", "held", "already_pausing", "still_running"), 0
        )

        def act(record: SessionRecord) -> tuple[SessionRecord, EventHub] | None:
            session_id = record.session_id
            if record.state is SessionState.RUNNING:
                if not record.supports_pause:
                    counts["still_running"] += 1
                    return None
                self._controls[session_id].request_pause()
                counts["paused"] += 1
                return self._transition_locked(session_id, SessionState.PAUSING)
            if record.state is SessionState.PENDING:
                key = self._current_workers.get(session_id)
                attempt = None if key is None else self._workers.get(key)
                if attempt is not None and attempt.settling.is_set():
                    # Already failing before it could run again: its
                    # settlement has begun, so it ends FAILED, not held.
                    return None
                if session_progress(record) is SessionProgress.CONTINUATION:
                    counts["paused"] += 1
                else:
                    counts["held"] += 1
                return self._hold_locked(session_id)
            if record.state is SessionState.PAUSING:
                counts["already_pausing"] += 1
            return None

        self._bulk_control(act, action)
        return BulkControlResult(**counts)

    def resume_all(self, *, generation: int | None = None) -> BulkControlResult:
        """Release every paused session the user may release, in admission order.

        Each joins the back of resource admission, behind sessions admitted
        while it was paused. ``INTERRUPTED`` sessions are left for single resume.
        """

        if generation is None:
            generation = self.resume_generation()
        resumed = 0

        def act(record: SessionRecord) -> tuple[SessionRecord, EventHub] | None:
            nonlocal resumed
            control = self._controls[record.session_id]
            if record.session_id in self._unopened or not self._user_may_release(record, control):
                return None
            resumed += 1
            return self._release_locked(record.session_id)

        self._bulk_control(act, "release", generation=generation)
        return BulkControlResult(resumed=resumed)

    def cancel_all(self, *, skipped=None) -> BulkControlResult:
        """Request cancellation of every session that can still take it, atomically.

        Each session is canceled exactly as single cancel does it. A session
        whose cancel was already accepted is left alone and not counted.
        Point in time, not a mode: sessions admitted afterwards run normally.
        """

        canceling = 0

        def act(record: SessionRecord) -> tuple[SessionRecord, EventHub] | None:
            nonlocal canceling
            # Every accepted cancel sets this request, so CANCELING has it too.
            if self._controls[record.session_id].cancel_requested():
                return None
            canceling += 1
            return self._request_cancel_locked(record)

        self._bulk_control(act, "consume", skipped)
        return BulkControlResult(canceling=canceling)

    def _bulk_control(
        self,
        act: Callable[[SessionRecord], tuple[SessionRecord, EventHub] | None],
        action: str,
        skipped=None,
        *,
        generation: int | None = None,
    ) -> None:
        """Apply ``act`` to every nonterminal session in one atomic section.

        The call takes the publication lock of every nonterminal session,
        taking those of sessions admitted meanwhile until none is missing, and
        then reads and acts on every nonterminal session in the same
        ``_condition`` section. No session can start, be controlled or settle
        without its lock, so membership and state come from that one moment;
        a session admitted after it is not acted on. Bulk control is the only
        holder of more than one publication lock, and bulk calls run one at a
        time. It takes them without holding ``_condition``, as every
        single-session holder does, so it cannot deadlock with another bulk
        call or with a single-session control, settlement, close or shutdown.
        Pending sessions' locks come first, in admission order; one that starts
        before its lock is taken is acted on as running. Each lock is released
        once its session's event is published.
        """

        with self._bulk_control_lock:
            self._bulk_control_serialized(act, action, skipped, generation)

    def _bulk_control_serialized(
        self,
        act: Callable[[SessionRecord], tuple[SessionRecord, EventHub] | None],
        action: str,
        skipped,
        generation: int | None,
    ) -> None:
        held: dict[SessionId, Lock] = {}
        try:
            changes: list[tuple[SessionId, EventHub, StateChanged]] = []
            acted = False
            while not acted:
                with self._condition:
                    missing = sorted(
                        (
                            record
                            for record in self._records.values()
                            if not is_terminal(record.state)
                            and record.session_id not in held
                        ),
                        key=lambda record: (
                            record.state is not SessionState.PENDING,
                            record.admission_order,
                        ),
                    )
                    if missing:
                        locks = {
                            record.session_id: self._state_publication_locks[
                                record.session_id
                            ]
                            for record in missing
                        }
                    else:
                        # Every nonterminal session's lock is held, so no
                        # session can start, be controlled or settle: this is
                        # the call's one moment for membership and state.
                        locks = {}
                        if action == "release" and (
                            self._preparing_exit or generation != self._resume_generation
                        ):
                            return
                        current = sorted(
                            (
                                record
                                for record in self._records.values()
                                if not is_terminal(record.state)
                            ),
                            key=lambda record: record.admission_order,
                        )
                        if action == "consume":
                            unopened = [record for record in current if record.session_id in self._unopened
                                        and record.started_at is not None]
                            if skipped is not None:
                                skipped.extend(record.session_id for record in unopened)
                            current = [record for record in current if record not in unopened]
                        self._change_queue_locked((
                            record.session_id for record in current
                            if action == "consume"
                            or action == "hold" and record.state is SessionState.PENDING
                            or action == "release" and record.session_id not in self._unopened and self._user_may_release(
                                record, self._controls[record.session_id]
                            )
                        ), action)
                        for record in current:
                            transition = act(record)
                            if transition is not None:
                                updated, hub = transition
                                changes.append(
                                    (
                                        record.session_id,
                                        hub,
                                        StateChanged(updated.state),
                                    )
                                )
                        record = None
                        current = None
                        acted = True
                        self._condition.notify_all()
                    missing = None
                for session_id, lock in locks.items():
                    lock.acquire()
                    held[session_id] = lock
                locks = None
            changed = {session_id for session_id, _, _ in changes}
            for session_id in tuple(held):
                if session_id not in changed:
                    held.pop(session_id).release()
            for session_id, hub, body in changes:
                hub.emit(body)
                held.pop(session_id).release()
        finally:
            for lock in reversed(tuple(held.values())):
                lock.release()

    def _hold_locked(
        self,
        session_id: SessionId,
        notice: str | None = None,
    ) -> tuple[SessionRecord, EventHub]:
        """Move a pending session to PAUSED and withdraw its current attempt."""

        if session_id in self._unsaved_pauses:
            notice = self._unsaved_notice(notice)
        transition = self._transition_locked(session_id, SessionState.PAUSED, notice=notice)
        self._withdraw_locked(session_id)
        return transition

    def _withdraw_locked(self, session_id: SessionId) -> None:
        key = self._current_workers.get(session_id)
        if key is not None:
            self._workers[key].withdrawn.set()
        if session_id in self._pending:
            self._pending.remove(session_id)

    def _release_locked(
        self,
        session_id: SessionId,
    ) -> tuple[SessionRecord, EventHub]:
        self._controls[session_id].reset()
        transition = self._transition_locked(session_id, SessionState.PENDING)
        self._enqueue_once_locked(session_id)
        return transition

    @staticmethod
    def _user_may_release(record: SessionRecord, control: _Control) -> bool:
        """Whether a user's resume may release this session's pause or hold.

        Every ``PAUSED`` session was paused or held by the user, but a cancel
        accepted while it was ``PAUSING`` moves it to ``CANCELING`` only when
        its paused worker retires. Releasing it first would reset that cancel
        and run the session again, so it is not released. A hold that only a
        predecessor's settlement ends narrows this one predicate, which single
        resume and Resume all share.
        """

        return (
            record.state is SessionState.PAUSED
            and not control.cancel_requested()
        )

    def cancel(self, session_id: SessionId) -> ControlResult:
        publication_lock = self._publication_lock_for(session_id)
        if publication_lock is None:
            return self._missing_control(session_id)
        with publication_lock:
            return self._cancel_with_publication_lock(session_id)

    def _cancel_with_publication_lock(
        self,
        session_id: SessionId,
    ) -> ControlResult:
        with self._condition:
            record = self._records.get(session_id)
            if record is None:
                return self._missing_control(session_id)
            if control_decision(
                ControlAction.CANCEL, record.state, record.supports_pause
            ) is not ControlCode.ACCEPTED:
                return self._illegal_control(record, "cancel")
            if session_id in self._unopened and record.started_at is not None:
                raise RecoveryRefused("Open the saved task before stopping it.")
            self._change_queue_locked((session_id,), "consume")
            transition = self._request_cancel_locked(record)
            if transition is None:
                return ControlResult(
                    ControlCode.ACCEPTED,
                    session_id,
                    record.state,
                    record.state,
                    "cancel will settle after the in-progress pause drain",
                )
            updated, hub = transition
            self._condition.notify_all()
        hub.emit(StateChanged(updated.state))
        return ControlResult(
            ControlCode.ACCEPTED,
            session_id,
            record.state,
            updated.state,
            "cancellation requested",
        )

    def _request_cancel_locked(
        self,
        record: SessionRecord,
    ) -> tuple[SessionRecord, EventHub] | None:
        """Request a cancel that ``control_decision`` accepts for ``record``.

        Single cancel and Cancel all share this step. It returns the change to
        publish, or ``None`` for a ``PAUSING`` session: that one changes state
        only when its pause drain ends.
        """

        session_id = record.session_id
        self._controls[session_id].request_cancel()
        if record.state is SessionState.PAUSING:
            return None
        transition = self._transition_locked(session_id, SessionState.CANCELING)
        if record.state in (
            SessionState.PENDING,
            SessionState.PAUSED,
            SessionState.INTERRUPTED,
        ):
            self._enqueue_once_locked(session_id)
        return transition

    def _cancel_before_deadline(
        self,
        session_id: SessionId,
        deadline: float,
        *,
        wait: bool,
    ) -> bool:
        """Cancel while the caller owns the session publication lock.

        Shutdown cannot first persist ``CANCELING`` and then wait without a
        bound for the hub lock needed to publish its matching reliable event.
        Reserve both sides before changing state so expiry leaves the session
        unchanged and retryable.
        """

        hub = None
        publication_reserved = False
        changed: StateChanged | None = None
        try:
            remaining = deadline - monotonic()
            if wait:
                condition_acquired = (
                    remaining > 0
                    and self._condition.acquire(timeout=remaining)
                )
            else:
                condition_acquired = self._condition.acquire(blocking=False)
            if not condition_acquired:
                return False
            try:
                record = self._records.get(session_id)
                if record is None or session_id in self._queued:
                    return True
                if control_decision(
                    ControlAction.CANCEL, record.state, record.supports_pause
                ) is not ControlCode.ACCEPTED:
                    return True
                hub = self._hubs.get(session_id)
                if hub is None:
                    return True
            finally:
                self._condition.release()

            remaining = deadline - monotonic()
            hub_timeout = max(0.0, remaining) if wait else 0.0
            if (wait and remaining <= 0) or not hub._reserve_publication(
                hub_timeout
            ):
                return False
            publication_reserved = True

            remaining = deadline - monotonic()
            if wait:
                condition_acquired = (
                    remaining > 0
                    and self._condition.acquire(timeout=remaining)
                )
            else:
                condition_acquired = self._condition.acquire(blocking=False)
            if not condition_acquired:
                return False
            try:
                record = self._records.get(session_id)
                if record is None or self._hubs.get(session_id) is not hub:
                    return True
                if control_decision(
                    ControlAction.CANCEL, record.state, record.supports_pause
                ) is not ControlCode.ACCEPTED:
                    return True
                control = self._controls[session_id]
                control.request_cancel()
                if record.state is SessionState.PAUSING:
                    return True
                updated, _ = self._transition_locked(
                    session_id, SessionState.CANCELING
                )
                if record.state in (
                    SessionState.PENDING,
                    SessionState.PAUSED,
                    SessionState.INTERRUPTED,
                ):
                    self._enqueue_once_locked(session_id)
                self._condition.notify_all()
                changed = StateChanged(updated.state)
            finally:
                self._condition.release()
            if changed is not None:
                hub._emit_reserved(changed, audit_offer_timeout=0.0)
            return True
        finally:
            if publication_reserved:
                assert hub is not None
                hub._release_publication()

    def wait_settlement(self, session_id: SessionId) -> None:
        with self._condition:
            self._condition.wait_for(lambda: session_id not in self._records
                                     or self._is_settled(self._records[session_id]))

    def close(self, session_id: SessionId, *, invalid_pause=False) -> None:
        deadline = monotonic() + self._audit_timeout
        if not self._condition.acquire(timeout=max(0.0, deadline - monotonic())):
            raise TimeoutError(
                "dispatcher state did not quiesce; "
                f"cleanup did not start: {session_id}"
            )
        try:
            record = self._records.get(session_id)
            if record is None:
                raise SessionNotFound(str(session_id))
            if not self._is_settled(record) and not (invalid_pause and session_id in self._unopened):
                raise SessionNotTerminal(str(session_id))
            key = self._current_workers.get(session_id)
            attempt = self._workers.get(key) if key is not None else None
            publication_lock = self._state_publication_locks[session_id]
        finally:
            self._condition.release()
        if attempt is not None:
            if attempt.thread is current_thread():
                raise TimeoutError(
                    "session cannot close from its own worker; "
                    f"retry after retirement: {session_id}"
                )
            if attempt.thread.ident is None:
                with self._condition:
                    while self._workers.get(key) is attempt:
                        remaining = deadline - monotonic()
                        if remaining <= 0:
                            raise TimeoutError(
                                "session worker retirement is pending; "
                                f"cleanup did not start: {session_id}"
                            )
                        self._condition.wait(remaining)
            else:
                attempt.thread.join(max(0.0, deadline - monotonic()))
            if attempt.thread.ident is not None and attempt.thread.is_alive():
                raise TimeoutError(
                    "session worker retirement is pending; "
                    f"cleanup did not start: {session_id}"
                )
        if not publication_lock.acquire(timeout=max(0.0, deadline - monotonic())):
            raise TimeoutError(
                f"session publication did not quiesce; cleanup did not start: {session_id}"
            )
        try:
            if not self._condition.acquire(timeout=max(0.0, deadline - monotonic())):
                raise TimeoutError(
                    "dispatcher state did not quiesce; "
                    f"cleanup did not start: {session_id}"
                )
            try:
                self._reap_retired_workers_locked()
                record = self._records.get(session_id)
                if record is None:
                    raise SessionNotFound(str(session_id))
                if not self._is_settled(record) and not (invalid_pause and session_id in self._unopened):
                    raise SessionNotTerminal(str(session_id))
                self._closing.add(session_id)
                hub = self._hubs[session_id]
            finally:
                self._condition.release()
            close_status = hub.close(max(0.0, deadline - monotonic()))
            if close_status is EventHubCloseStatus.PUBLICATION_TIMEOUT:
                with self._condition:
                    # Shutdown owns its close claim once admission stops.
                    if self._accepting:
                        self._closing.discard(session_id)
                        self._cleanup_irreversible.discard(session_id)
                    self._condition.notify_all()
                raise TimeoutError(
                    "session terminal settlement is complete; event "
                    "publication did not quiesce, so cleanup did not "
                    f"start: {session_id}"
                )
            if close_status is EventHubCloseStatus.AUDIT_CLEANUP_PENDING:
                with self._condition:
                    self._cleanup_irreversible.add(session_id)
                    self._condition.notify_all()
                raise TimeoutError(
                    "session terminal settlement is complete; subscriptions "
                    f"are closed and only cleanup remains pending: {session_id}"
                )
            with self._condition:
                self._cleanup_irreversible.add(session_id)
                self._condition.notify_all()
            if self._store is not None:
                self._store.drop(session_id)
            with self._condition:
                self._hubs.pop(session_id)
                self._queued.discard(session_id)
                self._unopened.discard(session_id)
                self._records.pop(session_id, None)
                self._controls.pop(session_id, None)
                self._state_publication_locks.pop(session_id, None)
                self._closing.discard(session_id)
                self._cleanup_irreversible.discard(session_id)
                self._item_events.pop(session_id, None)
                self._condition.notify_all()
        finally:
            publication_lock.release()

    def shutdown(self, timeout: float = 10.0) -> ShutdownResult:
        if timeout < 0:
            raise ValueError("shutdown timeout cannot be negative")
        deadline = monotonic() + timeout
        with self._condition:
            self.quiesce_queue()
            self._accepting = False
            candidates = tuple(
                (
                    record.session_id,
                    self._state_publication_locks.get(record.session_id),
                )
                for record in self._records.values()
                if not is_terminal(record.state) and record.session_id not in self._queued
            )
            self._condition.notify_all()
        blocked: list[tuple[SessionId, Lock]] = []
        for session_id, publication_lock in candidates:
            if monotonic() >= deadline:
                break
            if publication_lock is None:
                continue
            if not publication_lock.acquire(blocking=False):
                blocked.append((session_id, publication_lock))
                continue
            try:
                canceled = self._cancel_before_deadline(
                    session_id,
                    deadline,
                    wait=False,
                )
            finally:
                publication_lock.release()
            if not canceled:
                blocked.append((session_id, publication_lock))
        for session_id, publication_lock in blocked:
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            if not publication_lock.acquire(timeout=remaining):
                break
            try:
                self._cancel_before_deadline(
                    session_id,
                    deadline,
                    wait=True,
                )
            finally:
                publication_lock.release()

        with self._condition:
            while True:
                unfinished = tuple(
                    record.session_id
                    for record in self._records.values()
                    if not self._shutdown_ready(record)
                )
                if not unfinished and not self._workers and self._admitting == 0:
                    break
                remaining = deadline - monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(remaining)

        self._retry_admission_cleanups(deadline)

        with self._condition:
            unfinished = tuple(
                dict.fromkeys(
                    (
                        record.session_id
                        for record in self._records.values()
                        if not self._shutdown_ready(record)
                    ),
                )
            )
            worker_unfinished = tuple(
                dict.fromkeys(key.session_id for key in self._workers)
            )
            admission_cleanup_unfinished = tuple(self._admission_cleanups)
            unfinished = tuple(
                dict.fromkeys(
                    (
                        *unfinished,
                        *worker_unfinished,
                        *admission_cleanup_unfinished,
                    )
                )
            )
            custody_released = not self._leases and not self._reserved

        remaining = max(0.0, deadline - monotonic())
        self._scheduler.join(remaining)
        observer_incomplete: list[SessionId] = []
        with self._condition:
            terminal_hubs = tuple(
                (
                    session_id,
                    self._hubs.get(session_id),
                    self._state_publication_locks.get(session_id),
                )
                for session_id, record in self._records.items()
                if self._shutdown_ready(record)
            )
            self._closing.update(session_id for session_id, _, _ in terminal_hubs)
        for session_id, hub, publication_lock in terminal_hubs:
            if hub is None or publication_lock is None:
                observer_incomplete.append(session_id)
                continue
            remaining = max(0.0, deadline - monotonic())
            if not publication_lock.acquire(timeout=remaining):
                observer_incomplete.append(session_id)
                continue
            try:
                with self._condition:
                    still_owned = (
                        self._hubs.get(session_id) is hub
                        and self._records.get(session_id) is not None
                    )
                if not still_owned:
                    continue
                remaining = max(0.0, deadline - monotonic())
                if hub.close(remaining) is not EventHubCloseStatus.COMPLETE:
                    observer_incomplete.append(session_id)
            finally:
                publication_lock.release()
        all_unfinished = tuple(dict.fromkeys((*unfinished, *observer_incomplete)))
        with self._condition:
            self._reap_admission_cleanup_attempt_locked()
            admitting = self._admitting
            workers_retired = not self._workers and not self._current_workers
            custody_released = not self._leases and not self._reserved
            admissions_clean = (
                not self._admission_cleanups
                and self._admission_cleanup_attempt is None
                and not self._admission_liability_claimed
            )
        complete = (
            not all_unfinished
            and custody_released
            and workers_retired
            and not self._scheduler.is_alive()
            and admitting == 0
            and admissions_clean
        )
        return ShutdownResult(complete, all_unfinished, custody_released)

    def _enqueue_once_locked(self, session_id: SessionId) -> None:
        if self._quiescing and session_id in self._queued:
            return
        if session_id not in self._pending:
            self._pending.append(session_id)

    def _is_current_worker_locked(self, key: _WorkerKey) -> bool:
        return self._current_workers.get(key.session_id) == key

    def _require_current_worker_locked(self, key: _WorkerKey) -> SessionRecord:
        if not self._is_current_worker_locked(key):
            raise _StaleWorkerAttempt()
        record = self._records.get(key.session_id)
        if record is None:
            raise _StaleWorkerAttempt()
        return record

    def _require_acting_worker_locked(self, key: _WorkerKey) -> SessionRecord:
        """Require a current attempt that Pause all has not withdrawn.

        A withdrawn attempt never changes its session's state: it releases
        what it holds and retires, and the generation handoff lets a later
        attempt act for a session since resumed or canceled.
        """

        record = self._require_current_worker_locked(key)
        if self._workers[key].withdrawn.is_set():
            raise _StaleWorkerAttempt()
        return record

    def _register_attempt_locked(
        self,
        record: SessionRecord,
        *,
        reserve: bool,
        scheduling_keys: frozenset[Hashable] = frozenset(),
    ) -> _WorkerAttempt:
        session_id = record.session_id
        if session_id in self._current_workers:
            raise RuntimeError("session already has a current worker generation")
        self._worker_generation += 1
        key = _WorkerKey(session_id, self._worker_generation)
        thread = Thread(
            target=self._run_worker,
            args=(key, record.resources),
            name=f"namisync-session-{session_id}-{key.generation}",
            daemon=True,
        )
        attempt = _WorkerAttempt(key, record.resources, thread)
        self._workers[key] = attempt
        self._current_workers[session_id] = key
        if reserve:
            for resource in record.resources:
                if resource in self._reserved:
                    raise RuntimeError("dispatcher resource was reserved twice")
                self._reserved[resource] = key
            for scheduling_key in scheduling_keys:
                if scheduling_key in self._reserved_keys:
                    raise RuntimeError("dispatcher scheduling key was reserved twice")
                self._reserved_keys[scheduling_key] = key
        return attempt

    def _schedule(self) -> None:
        readings: _KeyReadings | None = None
        while True:
            launches: list[_WorkerAttempt] = []
            requests: _KeyRequests = ()
            with self._condition:
                while not launches:
                    self._reap_retired_workers_locked()
                    if readings is None:
                        requests = self._key_requests_locked()
                        if requests:
                            # Read outside the condition, then select anew.
                            break
                        readings = {}
                    launches, selected, unread = self._select_locked(readings)
                    readings = None
                    if launches:
                        break
                    # An idle paused session is in neither collection, but the
                    # cancel that shutdown still owes it needs this thread.
                    if (
                        not self._accepting
                        and self._admitting == 0
                        and not self._pending
                        and not self._workers
                        and all(
                            is_terminal(record.state) or record.session_id in self._queued
                            for record in self._records.values()
                        )
                    ):
                        return
                    if not selected and not unread:
                        self._condition.wait(
                            _WORKER_RETIRE_POLL_SECONDS
                            if self._retiring_workers else None
                        )
            if requests:
                readings = self._read_scheduling_keys(requests)
                requests = ()
                continue
            for attempt in launches:
                unstarted = False
                try:
                    attempt.thread.start()
                except BaseException as error:
                    started = attempt.thread.ident is not None
                    retire_exception_graph(error)
                    unstarted = not started
                if unstarted:
                    self._complete_unstarted_attempt(attempt)
            del attempt

    def _key_requests_locked(self) -> _KeyRequests:
        """Return each queued pending session whose registration reads keys."""

        requests = []
        for session_id in self._pending:
            record = self._records.get(session_id)
            if record is None or record.state is not SessionState.PENDING:
                continue
            registration = self._registry[record.kind]
            if registration.has_scheduling_reader:
                requests.append((record, registration))
        return tuple(requests)

    @staticmethod
    def _read_scheduling_keys(requests: _KeyRequests) -> _KeyReadings:
        """Call each reader with no dispatcher lock held.

        A reader that raises or returns anything but a ``frozenset`` gives no
        keys for this attempt; it never refuses or fails the session.
        """

        readings: _KeyReadings = {}
        readers: dict[int, SchedulingKeyReader] = {}
        for record, registration in requests:
            try:
                reader = registration.read_scheduling_keys
                factory = registration.open_scheduling_reader
                if factory is not None:
                    reader = readers.get(id(factory))
                    if reader is None:
                        reader = readers[id(factory)] = factory()
                assert reader is not None
                keys = reader(record.checkpoint)
            except Exception as error:
                retire_exception_graph(error)
                keys = frozenset()
            if type(keys) is not frozenset:
                keys = frozenset()
            readings[record.session_id] = (record, keys)
        return readings

    def _fresh_keys_locked(
        self,
        record: SessionRecord,
        readings: _KeyReadings,
    ) -> frozenset[Hashable] | None:
        """Keys read this pass for this exact record, or ``None`` if unknown."""

        if not self._registry[record.kind].has_scheduling_reader:
            return frozenset()
        reading = readings.get(record.session_id)
        if reading is None or reading[0] is not record:
            return None
        return reading[1]

    def _select_locked(
        self,
        readings: _KeyReadings,
    ) -> tuple[list[_WorkerAttempt], bool, bool]:
        """Register this pass's launches in admission order.

        Returns the launches, whether stale entries left the queue, and
        whether a pending session lacked a fresh key reading. Such a session
        waits for the next pass. It was queued after the reading began, or it
        was held and released meanwhile; a hold removes it from the queue and
        a release appends it. Either way it is queued behind every session
        read in this pass, so none of those can overtake it.
        """

        launches: list[_WorkerAttempt] = []
        selected: list[SessionId] = []
        self._blocked_by.clear()
        waiting_resources: dict[ResourceId, SessionId] = {}
        waiting_keys: dict[Hashable, SessionId] = {}
        unread = False
        for session_id in tuple(self._pending):
            record = self._records.get(session_id)
            if record is None or record.state not in {
                SessionState.PENDING,
                SessionState.CANCELING,
            }:
                selected.append(session_id)
                continue
            if record.state is SessionState.CANCELING:
                if session_id not in self._current_workers:
                    launches.append(
                        self._register_attempt_locked(record, reserve=False)
                    )
                    selected.append(session_id)
                continue
            if self._preparing_exit:
                continue
            keys = self._fresh_keys_locked(record, readings)
            if keys is None:
                unread = True
            owner = next((
                reserved[key].session_id if key in reserved else waiting[key]
                for required, reserved, waiting in (
                    (record.resources, self._reserved, waiting_resources),
                    (keys or (), self._reserved_keys, waiting_keys),
                )
                for key in required if key in reserved or key in waiting
            ), None)
            if session_id in self._current_workers or keys is None or owner is not None:
                if owner is not None and owner != session_id:
                    self._blocked_by[session_id] = owner
                waiting_resources.update(dict.fromkeys(record.resources, session_id))
                waiting_keys.update(dict.fromkeys(keys or (), session_id))
                continue
            launches.append(
                self._register_attempt_locked(
                    record,
                    reserve=True,
                    scheduling_keys=keys,
                )
            )
            selected.append(session_id)
        record = None
        if selected:
            selected_set = set(selected)
            self._pending = deque(
                item for item in self._pending if item not in selected_set
            )
        return launches, bool(selected), unread

    def _complete_unstarted_attempt(
        self,
        attempt: _WorkerAttempt,
    ) -> None:
        with self._condition:
            record = self._require_current_worker_locked(attempt.key)
            registration = self._registry[record.kind]
            withdrawn = attempt.withdrawn.is_set()
        try:
            if withdrawn:
                # Held before it could start: nothing to settle. The handoff
                # below re-queues a session since resumed or canceled.
                pass
            elif record.state is SessionState.CANCELING:
                self._run_canceled(attempt.key, registration, record)
            else:
                result = self._settled_failure(
                    attempt.key,
                    registration,
                    record,
                    OperationResult(
                        status=SessionState.FAILED,
                        disposition=self._disposition(record),
                        error=FailureDetail(
                            "RuntimeError",
                            "session worker could not start",
                        ),
                    ),
                )
                assert result is not None
                self._run_core(
                    attempt.key,
                    attempt.resources,
                    registration,
                    invocation=None,
                    disposition=result.disposition,
                    fixed_result=result,
                )
        except _StaleWorkerAttempt:
            return
        finally:
            self._release_custody(attempt.key, attempt.resources)
            self._worker_done(attempt.key)

    def _run_worker(
        self,
        key: _WorkerKey,
        resources: tuple[ResourceId, ...],
    ) -> None:
        session_id = key.session_id
        try:
            with self._condition:
                record = self._require_acting_worker_locked(key)
                registration = self._registry[record.kind]
                control = self._controls[session_id]
                publication_lock = self._state_publication_locks[session_id]
                withdrawn = self._workers[key].withdrawn
                hub = self._hubs[session_id]
            if record.state is SessionState.CANCELING:
                self._run_canceled(key, registration, record)
                return
            pre_run_failed = False
            fixed_result = None
            # A resumed attempt that fails before running again has still run:
            # its earlier attempts may already have changed the filesystem.
            pre_run_disposition = self._disposition(record)

            def report_wait() -> None:
                # A hold and release can have reset control while this worker
                # was polling. Never attribute its wait to the next attempt.
                with publication_lock:
                    if not withdrawn.is_set() and not control.cancel_requested():
                        hub.set_external_wait(True)

            try:
                try:
                    lease = self._lock_provider.acquire(
                        resources,
                        lambda: control.cancel_requested() or withdrawn.is_set(),
                        report_wait,
                    )
                finally:
                    hub.set_external_wait(False)
            except Canceled as error:
                retire_exception_graph(error)
                with self._condition:
                    current = self._require_acting_worker_locked(key)
                self._run_canceled(key, registration, current)
                return
            except Exception as error:
                pre_run_failed = True
                fixed_result = self._settled_failure(
                    key,
                    registration,
                    record,
                    _project_worker_exception(error, pre_run_disposition),
                )
            if pre_run_failed:
                self._run_core(
                    key,
                    resources,
                    registration,
                    invocation=None,
                    disposition=pre_run_disposition,
                    fixed_result=fixed_result,
                )
                return
            with self._condition:
                if self._is_current_worker_locked(key):
                    self._leases[key] = lease
                    current = self._require_acting_worker_locked(key)
                    stale = False
                else:
                    stale = True
                    current = None
            if stale:
                try:
                    lease.release()
                except BaseException as error:
                    retire_exception_graph(error)
                    with self._condition:
                        self._custody_failed = True
                return
            assert current is not None
            if current.state is SessionState.CANCELING:
                self._run_canceled(key, registration, current)
                return
            try:
                if current.checkpoint is None:
                    raise RuntimeError(
                        "nonterminal session lost its continuation checkpoint"
                    )
                invocation = registration.open(current.checkpoint)
            except ResumeBlocked as error:
                with publication_lock:
                    with self._condition:
                        current = self._require_acting_worker_locked(key)
                        if current.state is SessionState.PENDING:
                            updated, hub = self._hold_locked(session_id, str(error))
                        else:
                            updated = None
                    if updated is not None:
                        hub.emit(StateChanged(updated.state))
                        return
                self._run_canceled(key, registration, current)
                return
            except Exception as error:
                pre_run_failed = True
                fixed_result = self._settled_failure(
                    key,
                    registration,
                    current,
                    _project_worker_exception(error, pre_run_disposition),
                )
            if pre_run_failed:
                self._run_core(
                    key,
                    resources,
                    registration,
                    invocation=None,
                    disposition=pre_run_disposition,
                    fixed_result=fixed_result,
                )
                return
            resumed_attempt = current.started_at is not None
            with publication_lock:
                with self._condition:
                    # Only a PENDING session may start. A held one is PAUSED
                    # with this attempt withdrawn, so the opened invocation is
                    # dropped unrun, as it already is when a cancel lands here.
                    current = self._require_acting_worker_locked(key)
                    if current.state is SessionState.PENDING:
                        updated, hub = self._consume_and_transition_locked(session_id, SessionState.RUNNING)
                    else:
                        updated = None
                        hub = None
                if updated is not None and hub is not None:
                    hub.emit(StateChanged(updated.state))
                    if updated.state is SessionState.PAUSED:
                        return
            if updated is None:
                self._run_canceled(key, registration, current)
                return
            self._run_core(
                key,
                resources,
                registration,
                invocation=invocation,
                disposition=Disposition.RAN,
                settle_pre_run_canceled=resumed_attempt,
            )
        except _StaleWorkerAttempt:
            return
        finally:
            self._release_custody(key, resources)
            self._worker_done(key)

    def _run_canceled(
        self,
        key: _WorkerKey,
        registration: WorkflowRegistration,
        record: SessionRecord,
    ) -> None:
        session_id = key.session_id
        with self._condition:
            self._require_current_worker_locked(key)
        disposition = self._disposition(record)
        try:
            fixed_result = self._settled_cancellation(
                registration,
                record,
                disposition,
            )
        except Exception as error:
            fixed_result = _project_worker_exception(error, disposition)
        self._run_core(
            key,
            record.resources,
            registration,
            invocation=None,
            disposition=disposition,
            fixed_result=fixed_result,
        )

    def _run_core(
        self,
        key: _WorkerKey,
        resources: tuple[ResourceId, ...],
        registration: WorkflowRegistration,
        *,
        invocation: WorkflowInvocation | None,
        disposition: Disposition,
        fixed_result: OperationResult | None = None,
        settle_pre_run_canceled: bool = False,
    ) -> None:
        session_id = key.session_id
        with self._condition:
            self._require_current_worker_locked(key)
            control = self._controls[session_id]
            hub = self._hubs[session_id]

        def work(context):
            if fixed_result is not None:
                return fixed_result
            try:
                try:
                    context.checkpoint()
                except Canceled:
                    if not settle_pre_run_canceled:
                        raise
                    with self._condition:
                        current = self._require_current_worker_locked(key)
                    settled = self._settled_cancellation(
                        registration,
                        current,
                        disposition,
                    )
                    if settled is None:
                        raise
                    return settled
                if invocation is None:
                    raise Canceled()
                return invocation.run(context)
            except PauseRequested:
                if invocation is None:
                    raise
                if not registration.supports_pause:
                    raise RuntimeError("registered invocation paused without capability")
                self._replace_checkpoint(key, invocation.snapshot())
                raise

        try:
            outcome = run_session(
                work,
                emit=hub.emit,
                checkpoint=control.checkpoint,
                settle=lambda state, result: self._settle(
                    key, resources, state, result
                ),
                finalize_audit=hub.finalize_audit,
                publish_result=lambda result: self._publish_result(key, result),
                disposition=disposition,
                item_accumulator=self._item_events[session_id],
            )
        except _StaleWorkerAttempt:
            return
        if not outcome.paused:
            with self._condition:
                self._item_events.pop(session_id, None)

    def _settled_failure(
        self,
        key: _WorkerKey,
        registration: WorkflowRegistration,
        record: SessionRecord,
        result: OperationResult | None,
    ) -> OperationResult | None:
        """Let a started session's registration keep its work in a pre-run failure.

        Without a start time, a callback or a checkpoint, and for cancellation
        (``None``), ``result`` stands. So it does when Pause all has already
        held the session: that attempt settles nothing. Otherwise the attempt
        is marked settling under the session's publication lock, so a later
        Pause all leaves it alone, before the callback runs. Eligibility is the
        failure itself, not its diagnostic: one omitted under the result bound
        is passed as ``None`` and its omission counted in the settled result.
        A callback that raises or answers out of contract leaves ``result``
        with the callback failure appended.
        """

        if (
            result is None
            or record.started_at is None
            or record.checkpoint is None
            or registration.settle_failed is None
        ):
            return result
        publication_lock = self._publication_lock_for(key.session_id)
        if publication_lock is None:
            return result
        with publication_lock:
            with self._condition:
                attempt = self._workers.get(key)
                if (
                    attempt is None
                    or attempt.withdrawn.is_set()
                    or not self._is_current_worker_locked(key)
                ):
                    return result
                hold = self._consume_or_hold_locked(key.session_id)
                if hold is None:
                    attempt.settling.set()
            if hold is not None:
                held, hub = hold
                hub.emit(StateChanged(held.state))
                raise _StaleWorkerAttempt()
        try:
            settled = registration.settle_failed(
                record.checkpoint, result.disposition, result.error
            )
            if (
                result_terminal_state(settled) is not SessionState.FAILED
                or settled.disposition is not result.disposition
            ):
                raise ValueError(
                    "failed settlement must project to FAILED with its disposition"
                )
            if result.omitted_detail_count:
                settled = replace(
                    settled,
                    omitted_detail_count=settled.omitted_detail_count
                    + result.omitted_detail_count,
                )
        except Exception as error:
            detail = retired_failure_detail(error)
            message = f"settlement also failed: {detail.type_name}: {detail.message}"
            type_name = detail.type_name
            if result.error is not None:
                type_name = result.error.type_name
                message = f"{result.error.message}; {message}"
            try:
                return normalize_result_diagnostics(
                    replace(result, error=FailureDetail(type_name, message))
                )
            except Exception as diagnostic_error:
                retire_exception_graph(diagnostic_error)
                return result
        return settled

    @staticmethod
    def _settled_cancellation(
        registration: WorkflowRegistration,
        record: SessionRecord,
        disposition: Disposition,
    ) -> OperationResult | None:
        if record.started_at is None or registration.settle_canceled is None:
            return None
        if record.checkpoint is None:
            raise RuntimeError(
                "nonterminal canceled session lost its continuation checkpoint"
            )
        result = registration.settle_canceled(record.checkpoint, disposition)
        if result_terminal_state(result) is not SessionState.CANCELED:
            raise ValueError("canceled settlement must project to CANCELED")
        return result

    def _settle(
        self,
        key: _WorkerKey,
        resources: tuple[ResourceId, ...],
        state: SessionState,
        result: OperationResult | None,
    ) -> None:
        session_id = key.session_id
        self._release_custody(key, resources)
        # The audit axis is not settled yet. A terminal record may be visible
        # briefly without a result, but it must never expose provisional
        # ``audit=OK`` before the observer acknowledges finalization.
        transition_result = None if is_terminal(state) else result
        publication_lock = self._publication_lock_for(session_id)
        if publication_lock is None:
            raise _StaleWorkerAttempt()
        with publication_lock:
            with self._condition:
                # A pre-run failure or cancellation racing a hold settles
                # nothing: the held session stays PAUSED.
                record = self._require_acting_worker_locked(key)
                hub = self._hubs[session_id]
                save = (state is SessionState.PAUSED and self._save_pause is not None
                        and not self._controls[session_id].cancel_requested())
            if save:
                def publish_pause():
                    notice = None
                    try:
                        saved = self._save_pause(record, tuple(self._item_events[session_id]), hub.audit_degraded)
                    except RecoveryUncertain:
                        # A pause might have committed. Keep it behind the
                        # same durable withdrawal gate as a confirmed save.
                        saved = True
                        notice = "recovery-uncertain"
                    except Exception as error:
                        retire_exception_graph(error)
                        saved = False
                        notice = self._unsaved_notice()
                    with self._condition:
                        if saved:
                            self._queued.add(session_id)
                            self._unsaved_pauses.discard(session_id)
                        elif notice:
                            self._unsaved_pauses.add(session_id)
                            if self._quiescing:
                                self._queued.add(session_id)
                        self._transition_locked(session_id, state, notice=notice)

                hub.emit(StateChanged(state), after_pause_flush=publish_pause)
                return
            with self._condition:
                self._require_acting_worker_locked(key)
                updated, hub = self._consume_and_transition_locked(
                    session_id, state, transition_result
                )
            hub.emit(StateChanged(updated.state))
            if state is not updated.state:
                raise _StaleWorkerAttempt()

    @staticmethod
    def _unsaved_notice(notice=None):
        return (notice or "Could not save this pause.") + " You can resume only while NamiSync stays open."

    def _consume_or_hold_locked(self, session_id):
        # First start and every failure before it consume the same admission.
        # On refusal no terminal may be finalized over a still releasable hold.
        try:
            self._change_queue_locked((session_id,), "consume")
        except RecoveryUncertain:
            return self._hold_locked(session_id, "recovery-uncertain")
        except RecoveryRefused:
            return self._hold_locked(session_id, "Could not save the start. Select Resume to try again.")
        return None

    def _consume_and_transition_locked(self, session_id, state, result=None):
        return self._consume_or_hold_locked(session_id) or self._transition_locked(session_id, state, result)

    def _publish_result(self, key: _WorkerKey, result: OperationResult) -> None:
        if self._clear_pause is not None:
            try:
                self._clear_pause(key.session_id)
            except (RecoveryRefused, RecoveryUncertain):
                # A resuming mark already prevents replay. Preserve the actual result.
                pass
        with self._condition:
            record = self._require_current_worker_locked(key)
            self._unsaved_pauses.discard(key.session_id)
            stored = replace(record.stored, result=result)
            updated = SessionRecord._from_stored(stored, record.checkpoint)
            self._records[key.session_id] = updated
            self._persist_locked(updated)
            self._condition.notify_all()

    def _replace_checkpoint(self, key: _WorkerKey, checkpoint: object) -> None:
        with self._condition:
            record = self._require_current_worker_locked(key)
            updated = SessionRecord._from_stored(record.stored, checkpoint)
            self._records[key.session_id] = updated
            self._persist_locked(updated)

    def _transition_locked(
        self,
        session_id: SessionId,
        state: SessionState,
        result: OperationResult | None = None,
        notice: str | None = None,
    ) -> tuple[SessionRecord, EventHub]:
        record = self._records[session_id]
        require_transition(record.state, state)
        now = self._now()
        started_at = record.started_at
        if state is SessionState.RUNNING and started_at is None:
            started_at = now
        ended_at = now if is_terminal(state) else None
        stored = replace(
            record.stored,
            state=state,
            started_at=started_at,
            ended_at=ended_at,
            result=result,
            resume_notice=notice,
        )
        updated = SessionRecord._from_stored(
            stored,
            None if is_terminal(state) else record.checkpoint,
        )
        self._records[session_id] = updated
        self._persist_locked(updated)
        self._condition.notify_all()
        return updated, self._hubs[session_id]

    def _persist_locked(self, record: SessionRecord) -> None:
        if self._store is None:
            return
        try:
            self._store.put(record.stored)
        except BaseException as error:
            retire_exception_graph(error)

    def _release_custody(
        self,
        key: _WorkerKey,
        resources: tuple[ResourceId, ...],
    ) -> None:
        with self._condition:
            lease = self._leases.pop(key, None)
        try:
            if lease is not None:
                lease.release()
        except BaseException as error:
            retire_exception_graph(error)
            with self._condition:
                self._custody_failed = True
        finally:
            with self._condition:
                for resource in resources:
                    if self._reserved.get(resource) == key:
                        del self._reserved[resource]
                for scheduling_key in [
                    scheduling_key
                    for scheduling_key, owner in self._reserved_keys.items()
                    if owner == key
                ]:
                    del self._reserved_keys[scheduling_key]
                self._condition.notify_all()

    def _worker_done(self, key: _WorkerKey) -> None:
        session_id = key.session_id
        publication_lock = self._publication_lock_for(session_id)
        if publication_lock is None:
            with self._condition:
                self._mark_worker_done_locked(key)
                self._condition.notify_all()
            return
        transition: tuple[SessionRecord, EventHub] | None = None
        with publication_lock:
            try:
                with self._condition:
                    if not self._is_current_worker_locked(key):
                        return
                    record = self._records.get(session_id)
                    control = self._controls.get(session_id)
                    if (
                        record is not None
                        and control is not None
                        and record.state is SessionState.PAUSED
                        and control.cancel_requested()
                    ):
                        transition = self._transition_locked(
                            session_id, SessionState.CANCELING
                        )
                        record = transition[0]
                    if record is not None and record.state in {
                        SessionState.PENDING,
                        SessionState.CANCELING,
                    }:
                        self._enqueue_once_locked(session_id)
                    self._condition.notify_all()
                if transition is not None:
                    updated, hub = transition
                    hub.emit(StateChanged(updated.state))
            finally:
                with self._condition:
                    self._mark_worker_done_locked(key)
                    self._condition.notify_all()

    def _mark_worker_done_locked(self, key: _WorkerKey) -> None:
        attempt = self._workers.get(key)
        if attempt is None:
            return
        if attempt.thread.ident is None:
            if self._current_workers.get(key.session_id) == key:
                self._current_workers.pop(key.session_id)
            self._workers.pop(key)
            self._retiring_workers.discard(key)
            return
        self._retiring_workers.add(key)

    def _reap_retired_workers_locked(self) -> None:
        for key in tuple(self._retiring_workers):
            attempt = self._workers[key]
            # Registered-but-unstarted threads are retired synchronously.
            if attempt.thread.ident is None or attempt.thread.is_alive():
                continue
            if self._current_workers.get(key.session_id) == key:
                self._current_workers.pop(key.session_id)
            self._workers.pop(key)
            self._retiring_workers.remove(key)
            self._condition.notify_all()

    def _publication_lock_for(self, session_id: SessionId):
        # Never wait for a publication lock while holding ``_condition``.
        # Each lock spans one persisted lifecycle transition and its matching
        # reliable event without blocking unrelated sessions.
        with self._condition:
            return self._state_publication_locks.get(session_id)

    @staticmethod
    def _disposition(record: SessionRecord) -> Disposition:
        return Disposition.RAN if record.started_at is not None else Disposition.UNRUN

    def _shutdown_ready(self, record: SessionRecord) -> bool:
        return record.session_id in self._queued or self._is_settled(record)

    @staticmethod
    def _is_settled(record: SessionRecord) -> bool:
        return is_terminal(record.state) and record.result is not None

    @staticmethod
    def _missing_control(session_id: SessionId) -> ControlResult:
        return ControlResult(
            ControlCode.NOT_FOUND,
            session_id,
            None,
            None,
            "session does not exist",
        )

    @staticmethod
    def _cleanup_pending(session_id: SessionId) -> SessionCleanupPending:
        return SessionCleanupPending(
            "session terminal settlement is complete; only cleanup remains "
            f"pending: {session_id}"
        )

    @staticmethod
    def _admission_cleanup_pending() -> SessionCleanupPending:
        return SessionCleanupPending(
            "another admission or failed-admission cleanup is in progress; "
            "retry admission later"
        )

    @staticmethod
    def _illegal_control(record: SessionRecord, operation: str) -> ControlResult:
        return ControlResult(
            ControlCode.ILLEGAL_STATE,
            record.session_id,
            record.state,
            record.state,
            f"cannot {operation} a session in {record.state.value}",
        )

    def _now(self) -> datetime:
        value = self._clock.now()
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime")
        if value.utcoffset() != timezone.utc.utcoffset(value):
            raise ValueError("clock must return UTC")
        return value
