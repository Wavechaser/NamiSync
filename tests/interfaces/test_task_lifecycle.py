"""Baseline lifecycle stop detectors and observation barriers."""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from datetime import datetime, timezone
import gc
import io
from threading import Event, Lock, Thread, current_thread
from time import monotonic
from weakref import ref

import pytest

from namisync.core.evidence import RecordingStatus
from namisync.core.events import (
    CORE_EVENT_SCHEMA_VERSION,
    DeliveryClass,
    Envelope,
    PhaseChanged,
    delivery_class,
)
from namisync.core.session import OperationResult, ResourceId, SessionState
from namisync.dispatcher import (
    Dispatcher,
    InMemorySessionStore,
    PreparedSession,
    SessionCleanupPending,
    WorkflowRegistration,
)
from namisync.interfaces import service as service_module
from namisync.interfaces import task_lifecycle as lifecycle_module
from namisync.interfaces.cli import EXIT_CANCELED, _exit_for_record, _wait_for_result
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.task_lifecycle import (
    LifecycleAssociationError,
    LifecycleReceiptConflictError,
    LifecycleTaskCapacityError,
    LifecycleTaskSlotReservedError,
    LifecycleTaskStartPendingError,
    TASK_EFFECT_CAPACITY,
    TaskLifecycle,
)
from namisync.interfaces.task_port import TaskLifecyclePort
from namisync.interfaces.web.commands import CommandService
from namisync.interfaces.web.drain import TaskRegistry
from namisync.workflows import PLAN_KIND, LocationCandidate
from namisync.workflows.views import (
    SessionEventView,
    SessionRecordView,
    session_event_view,
)

from _service_fixtures import make_service


_SESSION = "2" * 32


def test_idle_maintenance_requires_all_backend_sessions_released() -> None:
    lifecycle = TaskLifecycle()
    service = object.__new__(NamiSyncService)
    service._lifecycle = lifecycle
    collected = []
    first, _, _ = _publish_lifecycle_task(lifecycle, "1" * 32, "2" * 32)
    second, _, _ = _publish_lifecycle_task(lifecycle, "3" * 32, "4" * 32)
    assert not service.run_when_idle(lambda: collected.append("active"))
    _release_lifecycle_task(lifecycle, first.task_id, "2" * 32)
    assert not service.run_when_idle(lambda: collected.append("one released"))
    _release_lifecycle_task(lifecycle, second.task_id, "4" * 32)
    assert service.run_when_idle(lambda: collected.append("all released"))
    pending = lifecycle.begin_admission("inventory", None, ("pending",))
    assert not service.run_when_idle(lambda: collected.append("pending admission"))
    rollback = lifecycle.begin_admission_rollback(pending)
    lifecycle.complete_admission_rollback(rollback)
    assert service.run_when_idle(lambda: collected.append("rolled back"))
    assert collected == ["all released", "rolled back"]


def test_idle_maintenance_admission_deadline_survives_spurious_wakes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    assert lifecycle.begin_idle_maintenance()
    ticks = iter((10.0, 10.0, 12.0, 14.0, 15.0))
    monkeypatch.setattr(lifecycle_module, "monotonic", lambda: next(ticks))
    waits = []

    def wake_without_settlement(timeout=None):
        waits.append(timeout)

    monkeypatch.setattr(lifecycle._condition, "wait", wake_without_settlement)
    with pytest.raises(lifecycle_module.LifecycleMaintenanceTimeoutError):
        lifecycle.begin_admission("inventory", None, ("new",))
    assert waits == [5.0, 3.0, 1.0]
    assert lifecycle._admissions == {} and lifecycle._sessions == {}
    assert lifecycle._start_receipts == {}
    assert not lifecycle.begin_idle_maintenance()
    lifecycle.end_idle_maintenance()
    monkeypatch.setattr(lifecycle_module, "monotonic", lambda: 16.0)
    assert lifecycle.begin_admission("inventory", None, ("retry",))


@pytest.mark.parametrize("fail_collection", [False, True])
def test_idle_maintenance_holds_new_admission_until_actual_completion(
    monkeypatch: pytest.MonkeyPatch, fail_collection: bool,
) -> None:
    lifecycle = TaskLifecycle()
    service = object.__new__(NamiSyncService)
    service._lifecycle = lifecycle
    collecting = Event()
    complete = Event()
    admission_waiting = Event()
    admitted = []
    failures = []
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if condition is lifecycle._condition and current_thread().name == "idle-admission":
            admission_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)

    def collect():
        collecting.set()
        assert complete.wait(2)
        if fail_collection:
            raise RuntimeError("collection failed")

    def maintain():
        try:
            service.run_when_idle(collect)
        except RuntimeError as error:
            failures.append(str(error))

    collector = Thread(target=maintain)
    starter = Thread(target=lambda: admitted.append(
        lifecycle.begin_admission("inventory", None, ("new",)),
    ), name="idle-admission")
    collector.start()
    try:
        assert collecting.wait(1)
        assert not service.run_when_idle(lambda: pytest.fail("overlapping collection"))
        starter.start()
        assert admission_waiting.wait(1)
        assert admitted == []
    finally:
        complete.set()
        collector.join(2)
        if starter.ident is not None:
            starter.join(2)
    assert not collector.is_alive() and not starter.is_alive()
    assert len(admitted) == 1
    assert failures == (["collection failed"] if fail_collection else [])


def test_service_close_wakes_admission_waiting_for_idle_maintenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    assert lifecycle.begin_idle_maintenance()
    waiting = Event()
    failures = []
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if condition is lifecycle._condition:
            waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)

    def admit():
        try:
            lifecycle.begin_admission("inventory", None, ("new",))
        except RuntimeError as error:
            failures.append(str(error))

    starter = Thread(target=admit)
    starter.start()
    try:
        assert waiting.wait(1)
        lifecycle.close()
        starter.join(2)
        assert not starter.is_alive()
        assert failures == ["service is closed"]
        assert not lifecycle.begin_idle_maintenance()
    finally:
        lifecycle.end_idle_maintenance()
        starter.join(2)


@dataclass
class _Invocation:
    run_action: object
    checkpoint: object

    def run(self, context):
        return self.run_action(context)

    def snapshot(self) -> object:
        return self.checkpoint


def _registration(
    run_for_checkpoint,
    *,
    supports_pause: bool = False,
    resources_for_checkpoint=lambda _checkpoint: frozenset(),
) -> WorkflowRegistration:
    def prepare(request: object) -> PreparedSession:
        checkpoint = getattr(request, "request_id", request)
        return PreparedSession(
            checkpoint,
            frozenset(resources_for_checkpoint(checkpoint)),
        )

    return WorkflowRegistration(
        prepare=prepare,
        open=lambda checkpoint: _Invocation(
            run_for_checkpoint(checkpoint),
            checkpoint,
        ),
        supports_pause=supports_pause,
    )


def _wait_for_state(
    dispatcher: Dispatcher,
    session_id: str,
    state: SessionState,
    *,
    timeout: float = 2.0,
):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        record = dispatcher.get(session_id)
        if record.state is state and (
            state
            not in {
                SessionState.COMPLETED,
                SessionState.FAILED,
                SessionState.CANCELED,
                SessionState.REFUSED,
            }
            or record.result is not None
        ):
            return record
        Event().wait(0.002)
    raise AssertionError(
        f"session did not reach {state.value}: {dispatcher.get(session_id)}"
    )


def _service_for_dispatcher(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
    dispatcher: Dispatcher,
) -> NamiSyncService:
    monkeypatch.setattr(service_module, "_dispatcher", lambda _runtime: dispatcher)
    return NamiSyncService(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )


class _BlockingOutput(io.StringIO):
    def __init__(self, entered: Event, release: Event) -> None:
        super().__init__()
        self._entered = entered
        self._release = release
        self._blocked = False

    def write(self, value: str) -> int:
        written = super().write(value)
        if "Phase: running" in value and not self._blocked:
            self._blocked = True
            self._entered.set()
            assert self._release.wait(2)
        return written


def test_disc_b1_blocked_cli_callback_preserves_cancel_responsiveness(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    callback_entered = Event()
    release_callback = Event()
    cancel_issued = Event()
    workflow_entered = Event()

    def run(_checkpoint):
        def action(context):
            workflow_entered.set()
            context.emit(PhaseChanged("running"))
            assert cancel_issued.wait(2)
            context.checkpoint()
            raise AssertionError("cancellation checkpoint unexpectedly returned")

        return action

    dispatcher = Dispatcher({PLAN_KIND: _registration(run)})
    service = _service_for_dispatcher(tmp_path, monkeypatch, dispatcher)
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    session = service.start_plan(str(source), str(target))
    assert workflow_entered.wait(1)
    deliveries: list[str] = []
    controls = []

    class InterruptingService:
        interrupted = False

        def observe(self, session_id, sink):
            def receive(update):
                if type(update) is SessionEventView:
                    deliveries.append(f"event:{update.body_type}")
                else:
                    deliveries.append("record")
                sink(update)

            return service.observe(session_id, receive)

        def wait(self, session_id):
            if not self.interrupted:
                self.interrupted = True
                assert callback_entered.wait(1)
                raise KeyboardInterrupt
            return service.wait(session_id)

        def cancel(self, session_id):
            result = service.cancel(session_id)
            controls.append(result)
            cancel_issued.set()
            return result

        def unsubscribe(self, session_id):
            service.unsubscribe(session_id)

    stdout = _BlockingOutput(callback_entered, release_callback)
    stderr = io.StringIO()
    records: list[SessionRecordView] = []
    failures: list[BaseException] = []

    def wait_for_result() -> None:
        try:
            record, interrupted = _wait_for_result(
                InterruptingService(),
                session.session_id,
                stdout,
                stderr,
            )
            assert interrupted
            records.append(record)
        except BaseException as error:
            failures.append(error)

    worker = Thread(target=wait_for_result)
    worker.start()
    try:
        assert callback_entered.wait(1)
        assert cancel_issued.wait(1)
        terminal = _wait_for_state(
            dispatcher,
            session.session_id,
            SessionState.CANCELED,
        )
        assert worker.is_alive()
        assert terminal.result is not None and terminal.result.canceled
        assert len(controls) == 1 and controls[0].accepted
    finally:
        cancel_issued.set()
        release_callback.set()
        worker.join(2)

    assert not worker.is_alive()
    assert failures == []
    assert len(records) == 1
    assert _exit_for_record(records[0]) == EXIT_CANCELED
    assert deliveries.count("event:Terminal") == 1
    assert deliveries.count("record") == 1
    assert deliveries.index("event:PhaseChanged") < deliveries.index("event:Terminal")
    assert stdout.getvalue() == "Phase: running\n"
    assert stderr.getvalue() == (
        "Cancellation requested; waiting for cleanup and custody release.\n"
    )
    service.close_session(session.session_id)
    assert service.close(timeout=2).complete


def _task_event(session_id: str, sequence: int) -> SessionEventView:
    return SessionEventView(
        session_id,
        sequence,
        "2026-01-01T00:00:00+00:00",
        CORE_EVENT_SCHEMA_VERSION,
        "PhaseChanged",
        {"phase": f"blocked-{sequence}"},
    )


def _gap_event(
    session_id: str,
    sequence: int,
    first_missed_seq: int,
) -> SessionEventView:
    return SessionEventView(
        session_id,
        sequence,
        "2026-01-01T00:00:00+00:00",
        CORE_EVENT_SCHEMA_VERSION,
        "Gap",
        {"first_missed_seq": first_missed_seq},
    )


def test_disc_b2_adapter_reduces_without_browser_before_shutdown_and_observer_release(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workflow_entered = Event()
    finish_workflow = Event()

    def run(_checkpoint):
        def action(_context):
            workflow_entered.set()
            assert finish_workflow.wait(2)
            return OperationResult(SessionState.COMPLETED)

        return action

    dispatcher = Dispatcher({PLAN_KIND: _registration(run)})
    service = _service_for_dispatcher(
        tmp_path,
        monkeypatch,
        dispatcher,
    )
    shutdown_order: list[str] = []
    registry = TaskRegistry(service, snapshot_wait=0.05)
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    shell = registry.create_task_shell("d" * 32)
    start = registry.start_setup_plan(
        shell.task_id,
        LocationCandidate.literal(str(source)),
        LocationCandidate.literal(str(target)),
        service.read_setup_options(),
        command_id="b" * 32,
        wire_intent=("start-plan", shell.task_id, str(source), str(target)),
    )
    assert workflow_entered.wait(1)
    task = registry._tasks[start.task_id]
    sink = task.sink(task.generation)
    for sequence in range(100, 164):
        sink(_task_event(start.session_id, sequence))
    offer_entered = Event()
    offer_returned = Event()

    def offer() -> None:
        offer_entered.set()
        sink(_task_event(start.session_id, 164))
        offer_returned.set()

    producer = Thread(target=offer)
    producer.start()
    try:
        assert offer_entered.wait(1)
        assert offer_returned.wait(1)
        assert task.presentation_state.last_reduced_sequence == 164
        generation = task.generation
        registry.begin_close()
        shutdown_order.append("adapter.closed")
        producer.join(1)
        with task.condition:
            assert task.closing
            assert task.generation == generation + 1
        assert service._observer._subscriptions != {}
    finally:
        registry.begin_close()
        finish_workflow.set()
        producer.join(1)

    _wait_for_state(
        dispatcher,
        start.session_id,
        SessionState.COMPLETED,
    )
    assert service.close(timeout=2).complete
    shutdown_order.append("service.close.complete")
    assert service._observer._subscriptions == {}
    assert shutdown_order == [
        "adapter.closed",
        "service.close.complete",
    ]


class _TraceAudit:
    def __init__(self) -> None:
        self._lock = Lock()
        self._events: list[Envelope] = []

    def on_event(self, envelope: Envelope) -> RecordingStatus:
        with self._lock:
            self._events.append(envelope)
        return RecordingStatus.OK

    def flush(self) -> None:
        pass

    def finalize(self, _result: OperationResult) -> RecordingStatus:
        return RecordingStatus.OK

    def close(self) -> None:
        pass

    def snapshot(self) -> tuple[Envelope, ...]:
        with self._lock:
            return tuple(self._events)


def _assert_ls_1_reliable_delivery(
    producer_by_sequence: dict[int, SessionEventView],
    events: list[SessionEventView],
) -> None:
    delivered_producer_events = [
        event for event in events if event.body_type != "Gap"
    ]
    delivered_sequences = [
        event.sequence for event in delivered_producer_events
    ]
    assert len(delivered_sequences) == len(set(delivered_sequences))
    for delivered in delivered_producer_events:
        produced = producer_by_sequence[delivered.sequence]
        assert (delivered.body_type, delivered.body) == (
            produced.body_type,
            produced.body,
        )

    missing = sorted(set(producer_by_sequence) - set(delivered_sequences))
    assert missing
    coverage: list[tuple[int, int]] = []
    for index, event in enumerate(events):
        if event.body_type != "Gap":
            continue
        following = next(
            (
                candidate.sequence
                for candidate in events[index + 1 :]
                if candidate.body_type != "Gap"
            ),
            None,
        )
        assert following is not None
        first = event.body["first_missed_seq"]
        # Gap.sequence is a synthetic marker. The next producer event closes
        # the finite interval whose unavailable prefix this Gap announced.
        last = following - 1
        if first <= last:
            coverage.append((first, last))
    assert all(
        any(first <= sequence <= last for first, last in coverage)
        for sequence in missing
    )


def test_ls_1_detector_rejects_duplicate_and_unannounced_loss() -> None:
    producer = {
        sequence: _task_event(_SESSION, sequence)
        for sequence in range(1, 4)
    }
    with pytest.raises(AssertionError):
        _assert_ls_1_reliable_delivery(
            producer,
            [
                producer[1],
                producer[1],
                _gap_event(_SESSION, 2, 2),
                producer[3],
            ],
        )
    with pytest.raises(AssertionError):
        _assert_ls_1_reliable_delivery(
            producer,
            [producer[1], producer[3]],
        )


def test_ls_1_delivery_has_no_silent_loss_or_duplicate(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    callback_entered = Event()
    release_callback = Event()
    allow_workflow = Event()
    allow_flood = Event()
    flood_done = Event()
    allow_terminal = Event()
    recovery_subscribed = Event()
    recovery_tail_delivered = Event()
    recovery_from: list[int] = []
    audit = _TraceAudit()

    def run(_checkpoint):
        def action(context):
            assert allow_workflow.wait(10)
            context.emit(PhaseChanged("phase-0"))
            assert callback_entered.wait(10)
            assert allow_flood.wait(10)
            for index in range(1, 200):
                context.emit(PhaseChanged(f"phase-{index}"))
            flood_done.set()
            assert allow_terminal.wait(10)
            return OperationResult(SessionState.COMPLETED)

        return action

    dispatcher = Dispatcher(
        {PLAN_KIND: _registration(run)},
        audit_observer_factory=lambda _record: audit,
        audit_capacity=512,
    )
    service = _service_for_dispatcher(tmp_path, monkeypatch, dispatcher)
    subscribe = dispatcher.subscribe
    subscriptions = []

    def record_recovery_subscription(session_id, from_seq=None):
        stream = subscribe(session_id, from_seq)
        subscriptions.append((from_seq, stream))
        if from_seq is not None:
            recovery_from.append(from_seq)
            recovery_subscribed.set()
        return stream

    monkeypatch.setattr(dispatcher, "subscribe", record_recovery_subscription)
    deliveries: list[SessionEventView | SessionRecordView] = []

    def receive(update: SessionEventView | SessionRecordView) -> None:
        deliveries.append(update)
        if (
            type(update) is SessionEventView
            and update.body_type == "PhaseChanged"
            and update.body == {"phase": "phase-0"}
        ):
            callback_entered.set()
            assert release_callback.wait(10)
        if (
            type(update) is SessionEventView
            and update.body_type == "PhaseChanged"
            and update.body == {"phase": "phase-199"}
        ):
            recovery_tail_delivered.set()

    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    session = service.start_plan(str(source), str(target))
    service.observe(session.session_id, receive)
    try:
        assert len(subscriptions) == 1 and subscriptions[0][0] is None
        initial_stream = subscriptions[0][1]
        allow_workflow.set()
        assert callback_entered.wait(10)
        allow_flood.set()
        assert flood_done.wait(10)
        assert initial_stream.ejected
        release_callback.set()
        assert recovery_subscribed.wait(10)
        assert recovery_tail_delivered.wait(10)
        allow_terminal.set()
    finally:
        allow_workflow.set()
        allow_flood.set()
        release_callback.set()
        allow_terminal.set()

    terminal = service.wait(session.session_id)
    assert terminal.result is not None
    hub = dispatcher._hubs[session.session_id]
    reliable_producer_by_sequence = {
        envelope.seq: session_event_view(envelope)
        for envelope in (*audit.snapshot(), *tuple(hub._replay))
        if delivery_class(envelope.body) is DeliveryClass.RELIABLE
    }
    events = [
        update for update in deliveries if type(update) is SessionEventView
    ]
    records = [
        update for update in deliveries if type(update) is SessionRecordView
    ]
    gaps = [event for event in events if event.body_type == "Gap"]

    assert gaps
    assert recovery_from == [gaps[0].body["first_missed_seq"]]
    assert any(
        gap.body["first_missed_seq"] == recovery_from[0]
        for gap in gaps[1:]
    )
    assert len(records) == 1 and records[0] == terminal
    assert deliveries[-1] == records[0]
    assert [event.body_type for event in events].count("Terminal") == 1
    assert events[-1].body_type == "Terminal"
    _assert_ls_1_reliable_delivery(
        reliable_producer_by_sequence,
        events,
    )

    service.unsubscribe(session.session_id)
    service.close_session(session.session_id)
    assert service.close(timeout=2).complete


def test_ls_2_session_control_reaches_only_corresponding_dispatcher_record() -> None:
    entered: dict[str, Event] = {}

    def run(checkpoint):
        def action(context):
            entered.setdefault(str(checkpoint), Event()).set()
            while True:
                context.checkpoint()
                Event().wait(0.002)

        return action

    dispatcher = Dispatcher(
        {
            "control": _registration(
                run,
                supports_pause=True,
                resources_for_checkpoint=lambda checkpoint: {
                    ResourceId("test", str(checkpoint))
                },
            )
        }
    )
    service = make_service(dispatcher=dispatcher)
    first = str(dispatcher.submit("control", "first"))
    second = str(dispatcher.submit("control", "second"))
    _publish_lifecycle_session(service._lifecycle, first)
    _publish_lifecycle_session(service._lifecycle, second)
    assert entered.setdefault("first", Event()).wait(3)
    assert entered.setdefault("second", Event()).wait(3)
    _wait_for_state(dispatcher, first, SessionState.RUNNING)
    _wait_for_state(dispatcher, second, SessionState.RUNNING)

    assert service.pause(first).accepted
    _wait_for_state(dispatcher, first, SessionState.PAUSED)
    assert dispatcher.get(second).state is SessionState.RUNNING
    assert service.resume(first).accepted
    _wait_for_state(dispatcher, first, SessionState.RUNNING)
    assert dispatcher.get(second).state is SessionState.RUNNING
    assert service.cancel(first).accepted
    _wait_for_state(dispatcher, first, SessionState.CANCELED)
    assert dispatcher.get(second).state is SessionState.RUNNING

    unknown = "f" * 32
    for operation in (service.pause, service.resume, service.cancel):
        result = operation(unknown)
        assert not result.accepted and result.code == "not-found"
        assert dispatcher.get(second).state is SessionState.RUNNING

    dispatcher.close(first)
    retirement = service._lifecycle.begin_settlement(
        first,
        close_task=False,
    )
    retirement_work = service._lifecycle.confirm_settlement(retirement)
    assert (
        retirement_work.session_id,
        retirement_work.detail_owner,
        retirement_work.plan_token,
        retirement_work.replay,
    ) == (
        first,
        None,
        None,
        False,
    )
    service._lifecycle.complete_settlement(retirement_work)
    for operation in (service.pause, service.resume, service.cancel):
        result = operation(first)
        assert not result.accepted and result.code == "not-found"
        assert dispatcher.get(second).state is SessionState.RUNNING

    assert service.cancel(second).accepted
    _wait_for_state(dispatcher, second, SessionState.CANCELED)
    dispatcher.close(second)
    assert dispatcher.shutdown().complete


@dataclass
class _DispatcherCleanupCounts:
    rollback_attempts: int = 0
    rollback_successes: int = 0
    stream_attempts: int = 0
    stream_successes: int = 0
    hub_attempts: int = 0
    hub_successes: int = 0
    store_attempts: int = 0
    store_successes: int = 0


class _CleanupStore(InMemorySessionStore):
    def __init__(
        self,
        stage: str,
        counts: _DispatcherCleanupCounts,
        retry_entered: Event,
        release_retry: Event,
    ) -> None:
        super().__init__()
        self.stage = stage
        self.counts = counts
        self.retry_entered = retry_entered
        self.release_retry = release_retry
        self.failed_session_id = None

    def drop(self, session_id) -> None:
        if session_id != self.failed_session_id:
            super().drop(session_id)
            return
        self.counts.store_attempts += 1
        attempt = self.counts.store_attempts
        if self.stage == "D4" and attempt == 1:
            raise OSError("dispatcher store retirement failed")
        if self.stage == "D4" and attempt == 2:
            self.retry_entered.set()
            assert self.release_retry.wait(3)
        super().drop(session_id)
        self.counts.store_successes += 1


def _concurrent_cleanup_stimuli(
    dispatcher: Dispatcher,
    retry_entered: Event,
) -> tuple[BaseException, BaseException]:
    start_retry = Event()
    retry_errors: list[BaseException] = []

    def retry_stimulus() -> None:
        assert start_retry.wait(3)
        try:
            dispatcher.submit(PLAN_KIND, object())
        except BaseException as error:
            retry_errors.append(error)

    callers = (Thread(target=retry_stimulus), Thread(target=retry_stimulus))
    for caller in callers:
        caller.start()
    start_retry.set()
    assert retry_entered.wait(3)
    for caller in callers:
        caller.join(3)
        assert not caller.is_alive()
    assert len(retry_errors) == 2
    assert all(type(error) is SessionCleanupPending for error in retry_errors)
    assert all("another admission" in str(error) for error in retry_errors)
    return retry_errors[0], retry_errors[1]


def _dispatcher_cleanup_pairs(
    counts: _DispatcherCleanupCounts,
) -> dict[str, tuple[int, int]]:
    return {
        "D1": (counts.rollback_attempts, counts.rollback_successes),
        "D2": (counts.stream_attempts, counts.stream_successes),
        "D3": (counts.hub_attempts, counts.hub_successes),
        "D4": (counts.store_attempts, counts.store_successes),
    }


def _exercise_dispatcher_cleanup_stage(stage: str) -> None:
    counts = _DispatcherCleanupCounts()
    retry_entered = Event()
    release_retry = Event()
    store = _CleanupStore(stage, counts, retry_entered, release_retry)
    clock_calls = 0
    prepare_calls = 0

    class PublicationClock:
        def now(self):
            nonlocal clock_calls
            clock_calls += 1
            if clock_calls == 2:
                raise RuntimeError("dispatcher publication failed")
            return datetime(2026, 1, 1, tzinfo=timezone.utc)

    def prepare(request: object) -> PreparedSession:
        nonlocal prepare_calls
        prepare_calls += 1
        return PreparedSession(request)

    dispatcher = Dispatcher(
        {
            PLAN_KIND: WorkflowRegistration(
                prepare=prepare,
                open=lambda checkpoint: _Invocation(
                    lambda _context: OperationResult(SessionState.COMPLETED),
                    checkpoint,
                ),
            )
        },
        store=store,
        clock=PublicationClock(),
        audit_timeout=0.2,
    )

    def block_selected_retry(selected: str, attempt: int) -> None:
        if stage == selected and attempt == 2:
            retry_entered.set()
            assert release_retry.wait(3)

    def attach(session_id, stream):
        store.failed_session_id = session_id
        original_stream_close = stream.close

        def stream_close() -> None:
            counts.stream_attempts += 1
            attempt = counts.stream_attempts
            if stage == "D2" and attempt == 1:
                raise OSError("dispatcher subscribed stream retirement failed")
            block_selected_retry("D2", attempt)
            original_stream_close()
            counts.stream_successes += 1

        stream.close = stream_close
        hub = stream._on_close.__self__
        original_hub_close = hub.close

        def hub_close(timeout):
            counts.hub_attempts += 1
            attempt = counts.hub_attempts
            if stage == "D3" and attempt == 1:
                raise OSError("dispatcher hub retirement failed")
            block_selected_retry("D3", attempt)
            status = original_hub_close(timeout)
            counts.hub_successes += 1
            return status

        hub.close = hub_close

        def rollback() -> None:
            counts.rollback_attempts += 1
            attempt = counts.rollback_attempts
            if stage == "D1" and attempt == 1:
                raise OSError("dispatcher attachment rollback failed")
            block_selected_retry("D1", attempt)
            counts.rollback_successes += 1

        return rollback

    try:
        with pytest.raises(RuntimeError, match="dispatcher publication failed"):
            dispatcher.submit(PLAN_KIND, object(), attach=attach)

        (cleanup,) = dispatcher._admission_cleanups.values()
        assert cleanup.failure_seen
        assert (
            cleanup.rollback is not None,
            cleanup.stream is not None,
            cleanup.hub is not None,
            cleanup.store_pending,
        ) == tuple(candidate == stage for candidate in ("D1", "D2", "D3", "D4"))
        initial_pairs = _dispatcher_cleanup_pairs(counts)
        assert initial_pairs[stage] == (1, 0)
        assert all(
            pair == (1, 1)
            for candidate, pair in initial_pairs.items()
            if candidate != stage
        )

        _concurrent_cleanup_stimuli(dispatcher, retry_entered)
        assert prepare_calls == 1
        attempt = dispatcher._admission_cleanup_attempt
        assert attempt is not None and attempt.thread.is_alive()
        assert dispatcher._admission_cleanups == {cleanup.session_id: cleanup}
        assert dispatcher._admission_liability_claimed
        during_retry = _dispatcher_cleanup_pairs(counts)
        assert during_retry[stage] == (2, 0)
        assert all(
            pair == (1, 1)
            for candidate, pair in during_retry.items()
            if candidate != stage
        )

        release_retry.set()
        attempt.thread.join(3)
        assert not attempt.thread.is_alive()
        assert dispatcher._admission_cleanups == {}
        assert not dispatcher._admission_liability_claimed
        completed = _dispatcher_cleanup_pairs(counts)
        assert completed[stage] == (2, 1)
        assert all(
            pair == (1, 1)
            for candidate, pair in completed.items()
            if candidate != stage
        )

        successor = dispatcher.submit(PLAN_KIND, object())
        _wait_for_state(dispatcher, str(successor), SessionState.COMPLETED)
        dispatcher.close(successor)
        assert prepare_calls == 2
    finally:
        release_retry.set()
        assert dispatcher.shutdown(timeout=3).complete


@pytest.mark.parametrize(
    "stage",
    ("D1", "D2", "D3", "D4"),
)
def test_ls_4_dispatcher_admission_cleanup_converges(stage: str) -> None:
    _exercise_dispatcher_cleanup_stage(stage)


def test_lifecycle_admission_rollback_claim_singleflights_concurrent_callers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    detail_owner = ("inventory", "request")
    admission = lifecycle.begin_admission(
        "inventory",
        f"{60_001:032x}",
        ("inventory",),
        detail_owner=detail_owner,
    )
    lifecycle.attach_session(admission, _SESSION)
    first_claimed = Event()
    release_first = Event()
    contender_waiting = Event()
    claims = []
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if condition is lifecycle._condition:
            contender_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)

    def owner() -> None:
        claim = lifecycle.begin_admission_rollback(admission)
        assert claim is not None
        claims.append(claim)
        first_claimed.set()
        assert release_first.wait(2)
        lifecycle.complete_admission_rollback(claim)

    def contender() -> None:
        assert first_claimed.wait(2)
        claims.append(lifecycle.begin_admission_rollback(admission))

    first = Thread(target=owner)
    second = Thread(target=contender)
    first.start()
    assert first_claimed.wait(1)
    second.start()
    assert contender_waiting.wait(1)
    assert len(claims) == 1
    assert (claims[0].session_id, claims[0].detail_owner) == (
        _SESSION,
        detail_owner,
    )
    release_first.set()
    first.join(2)
    second.join(2)
    assert not first.is_alive()
    assert not second.is_alive()
    assert claims[1] is None
    assert lifecycle.begin_admission_rollback(admission) is None
    with pytest.raises(LifecycleAssociationError):
        lifecycle.require_session(_SESSION, live=False)


def test_whole_admission_rollback_close_wakes_waiter_but_retains_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    admission = lifecycle.begin_admission(
        "inventory",
        f"{60_101:032x}",
        ("inventory",),
        detail_owner=("inventory", f"{60_102:032x}"),
    )
    session_id = f"{60_103:032x}"
    lifecycle.attach_session(admission, session_id)
    owner = lifecycle.begin_admission_rollback(admission)
    assert owner is not None

    contender_waiting = Event()
    failures: list[BaseException] = []
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if (
            condition is lifecycle._condition
            and current_thread().name == "admission-close-contender"
        ):
            contender_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)

    def contend() -> None:
        try:
            lifecycle.begin_admission_rollback(admission)
        except BaseException as error:
            failures.append(error)

    contender = Thread(target=contend, name="admission-close-contender")
    contender.start()
    assert contender_waiting.wait(1)

    lifecycle.close()
    contender.join(2)
    assert not contender.is_alive()
    assert len(failures) == 1
    assert type(failures[0]) is RuntimeError
    assert str(failures[0]) == "service is closed"

    lifecycle.abandon_admission_rollback(owner)
    retained_cleanup = lifecycle.begin_admission_rollback(admission)
    assert retained_cleanup is not None
    assert (
        retained_cleanup.session_id,
        retained_cleanup.detail_owner,
    ) == (owner.session_id, owner.detail_owner)
    lifecycle.complete_admission_rollback(retained_cleanup)
    assert lifecycle.begin_admission_rollback(admission) is None
    with pytest.raises(LifecycleAssociationError):
        lifecycle.require_session(session_id, live=False)


def test_lifecycle_whole_admission_claim_replays_exact_subject() -> None:
    lifecycle = TaskLifecycle()
    detail_owner = ("inventory", f"{61_001:032x}")
    admission = lifecycle.begin_admission(
        "inventory",
        f"{61_002:032x}",
        ("inventory",),
        detail_owner=detail_owner,
    )
    session_id = f"{61_003:032x}"
    lifecycle.attach_session(admission, session_id)

    first = lifecycle.begin_admission_rollback(admission)
    assert first is not None
    assert (first.session_id, first.detail_owner) == (
        session_id,
        detail_owner,
    )
    lifecycle.abandon_admission_rollback(first)

    retry = lifecycle.begin_admission_rollback(admission)
    assert retry is not None
    assert retry.claim_id != first.claim_id
    assert (retry.session_id, retry.detail_owner) == (
        first.session_id,
        first.detail_owner,
    )
    lifecycle.complete_admission_rollback(retry)
    lifecycle.complete_admission_rollback(retry)

    assert lifecycle.begin_admission_rollback(admission) is None
    with pytest.raises(LifecycleAssociationError):
        lifecycle.require_session(session_id, live=False)


class _SinkOwner:
    pass


def test_ls_5_release_retires_stream_and_callback(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workflow_entered = Event()
    emit_after_release = Event()
    emitted = Event()

    def run(_checkpoint):
        def action(context):
            workflow_entered.set()
            assert emit_after_release.wait(2)
            context.emit(PhaseChanged("after-release"))
            emitted.set()
            return OperationResult(SessionState.COMPLETED)

        return action

    dispatcher = Dispatcher({PLAN_KIND: _registration(run)})
    service = _service_for_dispatcher(tmp_path, monkeypatch, dispatcher)
    callback_seen = Event()
    callbacks: list[object] = []
    owner = _SinkOwner()
    owner_reference = ref(owner)

    def receive(update, retained_owner=owner) -> None:
        assert retained_owner is owner_reference()
        callbacks.append(update)
        callback_seen.set()

    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    session = service.start_plan(
        str(source),
        str(target),
    )
    service.observe(session.session_id, receive)
    assert workflow_entered.wait(1)
    assert callback_seen.wait(1)
    service.unsubscribe(session.session_id)
    service.unsubscribe(session.session_id)
    callback_count = len(callbacks)
    assert service._observer._subscriptions == {}
    assert dispatcher._hubs[session.session_id]._subscribers == []

    del receive, owner
    gc.collect()
    assert owner_reference() is None

    emit_after_release.set()
    assert emitted.wait(1)
    _wait_for_state(
        dispatcher,
        session.session_id,
        SessionState.COMPLETED,
    )
    Event().wait(0.02)
    assert len(callbacks) == callback_count
    service.close_session(session.session_id)
    assert service.close(timeout=2).complete


def _publish_lifecycle_session(
    lifecycle: TaskLifecycle,
    session_id: str,
    *,
    command_id: str | None = None,
):
    signature = ("source", "target", None)
    admission = lifecycle.begin_admission(
        "plan",
        command_id,
        signature,
    )
    lifecycle.attach_session(admission, session_id)
    token, _receipt = lifecycle.publish_start(
        admission,
        session_id,
        f"{int(session_id, 16) + 1:032x}",
    )
    return token


def _lifecycle_state_names() -> set[str]:
    state_names = set(TaskLifecycle().__dict__)
    for candidate in vars(lifecycle_module).values():
        if (
            isinstance(candidate, type)
            and candidate.__module__ == lifecycle_module.__name__
            and is_dataclass(candidate)
        ):
            state_names.update(field.name for field in fields(candidate))
    return state_names


def test_lifecycle_state_has_no_cleanup_step_or_marker_progress() -> None:
    state_names = _lifecycle_state_names()

    forbidden = (
        "cursor",
        "marker",
        "step",
        "last_completed",
        "progress",
        "reservation",
    )
    assert not {
        name
        for name in state_names
        if any(part in name.lower() for part in forbidden)
    }


def test_lifecycle_retained_state_has_no_delivery_or_observer_resources() -> None:
    state_names = _lifecycle_state_names()
    forbidden = (
        "sink",
        "stream",
        "callback",
        "thread",
        "subscription",
        "queue",
        "drain",
        "connection",
        "delivery",
        "response",
        "rollback_callback",
    )
    assert not {
        name
        for name in state_names
        if name.lower() in {"stop", "done"}
        or any(part in name.lower() for part in forbidden)
    }


def test_command_service_surface_is_exact() -> None:
    assert {
        name
        for name, value in CommandService.__dict__.items()
        if not name.startswith("_") and callable(value)
    } == {
        "remembered_locations",
        "admit_location_candidate",
        "read_setup_options",
        "commit_setup_defaults",
        "prepare_setup_options",
        "read_presets",
        "probe_presets",
        "save_sync_preset",
        "save_inventory_preset",
        "rename_preset",
        "delete_preset",
        "reorder_presets",
        "recover_presets",
        "apply_preset",
        "list_history_page",
        "get_history_summary",
        "get_history_items",
        "save_history_note",
        "read_ledger_instance",
        "require_ledger_instance",
        "list_locations",
        "read_location_counts",
        "review_forget",
        "commit_forget",
        "read_settings", "save_changed_settings", "review_prune", "commit_prune",
        "prune_status", "disable_auto_prune",
        "review_purge",
        "commit_purge",
        "list_database_leftovers",
        "delete_database_file",
        "check_databases",
        "backup_databases",
        "review_restore",
        "restore_database",
        "desktop_guidance",
    }


def test_task_lifecycle_port_surface_is_exact() -> None:
    assert {
        name
        for name, value in TaskLifecyclePort.__dict__.items()
        if not name.startswith("_") and callable(value)
    } == {
        "create_task_shell",
        "close_task_shell",
        "restore_tasks",
        "close_restored_task",
        "cancel_task_session",
        "open_held_task",
        "quiesce_queue",
        "get_held_inventory",
        "pause_task_session",
        "resume_generation",
        "resume_task_session",
        "pause_all_task_sessions",
        "resume_all_task_sessions",
        "cancel_all_task_sessions",
        "wait_task_settlement",
        "local_blocker",
        "read_setup_options",
        "start_task_setup_plan",
        "start_task_setup_inventory",
        "start_task_storage",
        "get_task_storage",
        "start_task_comparison",
        "get_task_comparison",
        "review_task_adoption",
        "dismiss_task_adoption",
        "commit_task_adoption",
        "start_task_inventory_refresh",
        "start_task_inventory_integrity",
        "read_task_inventory_integrity",
        "read_task_scan_details",
        "read_task_copied_paths",
        "change_task_inventory_visibility",
        "start_task_plan_again",
        "start_task_replacement",
        "start_task_execution",
        "recover_task_execution",
        "read_task_setup",
        "admit_task_setup",
        "get_plan_projection",
        "get_task_inventory_projection",
        "get_task_execution_inventory",
        "read_inventory_checksums",
        "read_inventory_detail",
        "get_plan_selection_membership",
        "get_plan_selection_phase",
        "reobserve_task",
        "release_task_session",
        "close_task",
        "read_live_execution_evidence",
        "read_task_execution_summary",
        "read_task_execution_items",
        "read_task_integrity_items",
        "read_task_execution_evidence",
    }


def test_lifecycle_task_shell_replays_then_closes_without_session_effects() -> None:
    lifecycle = TaskLifecycle(task_capacity=2)
    command_id = f"{39_001:032x}"

    first = lifecycle.begin_task_shell(command_id)
    assert not first.replay
    lifecycle.complete_task_shell(first)

    replay = lifecycle.begin_task_shell(command_id)
    assert replay == type(first)(first.task_id, True)
    assert lifecycle._sessions == {}
    assert lifecycle._plans == {}
    assert lifecycle._start_receipts == {}

    with pytest.raises(LifecycleTaskSlotReservedError):
        lifecycle.begin_task_shell(f"{39_002:032x}")

    lifecycle.close_task_shell(first.task_id)
    # The retired slot counts until the adapter detaches and releases it.
    with pytest.raises(LifecycleTaskSlotReservedError):
        lifecycle.begin_task_shell(f"{39_002:032x}")
    lifecycle.release_task_slot(first.task_id)
    successor = lifecycle.begin_task_shell(f"{39_002:032x}")
    assert successor.task_id != first.task_id
    with pytest.raises(LifecycleAssociationError, match="unavailable"):
        lifecycle.close_task_shell(first.task_id)


def test_lifecycle_task_shell_abort_releases_only_unpublished_claim() -> None:
    lifecycle = TaskLifecycle(task_capacity=2)
    claim = lifecycle.begin_task_shell(f"{39_101:032x}")
    lifecycle.abort_task_shell(claim)

    replacement = lifecycle.begin_task_shell(f"{39_102:032x}")
    assert replacement.task_id != claim.task_id


def test_lifecycle_blank_shell_claim_publishes_exact_first_session() -> None:
    lifecycle = TaskLifecycle()
    shell = lifecycle.begin_task_shell(f"{39_201:032x}")
    lifecycle.complete_task_shell(shell)
    command_id = f"{39_202:032x}"
    signature = ("inventory", "choice-1")

    claim = lifecycle.begin_task_shell_start(
        shell.task_id,
        command_id,
        "task-inventory",
        signature,
    )
    assert claim.task_id == shell.task_id
    assert claim.replay is None
    assert claim.attached_shell
    with pytest.raises(LifecycleAssociationError, match="unavailable"):
        lifecycle.close_task_shell(shell.task_id)
    with pytest.raises(LifecycleAssociationError, match="unavailable"):
        lifecycle.begin_task_shell_start(
            shell.task_id,
            f"{39_203:032x}",
            "task-inventory",
            signature,
        )

    admission = lifecycle.begin_admission(
        "task-inventory",
        command_id,
        signature,
        task_id=shell.task_id,
    )
    session_id = f"{39_204:032x}"
    request_id = f"{39_205:032x}"
    lifecycle.attach_session(admission, session_id)
    _association, receipt = lifecycle.publish_start(
        admission,
        session_id,
        request_id,
    )

    assert receipt.task_id == shell.task_id
    assert lifecycle.replay_start(
        command_id,
        "task-inventory",
        signature,
    ) == receipt
    assert lifecycle._plans == {}


def test_lifecycle_blank_shell_start_abort_restores_same_shell() -> None:
    lifecycle = TaskLifecycle(task_capacity=2)
    shell = lifecycle.begin_task_shell(f"{39_301:032x}")
    lifecycle.complete_task_shell(shell)
    lifecycle.begin_task_shell_start(
        shell.task_id,
        f"{39_302:032x}",
        "task-plan",
        ("first",),
    )

    lifecycle.abort_task_start(shell.task_id)

    lifecycle.close_task_shell(shell.task_id)
    lifecycle.release_task_slot(shell.task_id)
    replacement = lifecycle.begin_task_shell(f"{39_303:032x}")
    assert replacement.task_id != shell.task_id


def test_deferred_start_cleanup_keeps_its_command_id_before_eligibility() -> None:
    lifecycle = TaskLifecycle()
    shell = lifecycle.begin_task_shell(f"{39_401:032x}")
    lifecycle.complete_task_shell(shell)
    other = lifecycle.begin_task_shell(f"{39_402:032x}")
    lifecycle.complete_task_shell(other)
    command_id = f"{39_403:032x}"
    signature = ("plan",)
    lifecycle.begin_task_shell_start(
        shell.task_id, command_id, "task-plan", signature,
    )
    lifecycle.begin_admission(
        "task-plan", command_id, signature, task_id=shell.task_id,
    )
    # A failed start whose admission is still held defers its cleanup and
    # leaves the command id stamped after the service's command guard ends.
    lifecycle.abort_task_start(shell.task_id)
    assert lifecycle._tasks[shell.task_id].start_command_id == command_id
    assert lifecycle.replay_start(command_id, "task-plan", signature) is None

    # Command-id facts precede eligibility: the ineligible retried shell, an
    # eligible other shell and a new task are all command conflicts.
    with pytest.raises(LifecycleReceiptConflictError, match="different task start"):
        lifecycle.begin_task_shell_start(
            shell.task_id, command_id, "task-plan", signature,
        )
    with pytest.raises(LifecycleReceiptConflictError, match="different task start"):
        lifecycle.begin_task_shell_start(
            other.task_id, command_id, "task-plan", signature,
        )
    assert lifecycle._tasks[other.task_id].start_command_id is None
    with pytest.raises(LifecycleReceiptConflictError, match="different task start"):
        lifecycle.begin_task_start(command_id, signature)
    assert set(lifecycle._tasks) == {shell.task_id, other.task_id}

    # Only the same command's new-task retry names pending cleanup; another
    # flavour reusing that command id is a different start.
    plan_command = f"{39_404:032x}"
    plan = lifecycle.begin_task_start(plan_command, signature)
    lifecycle.begin_admission(
        "task-plan", plan_command, signature, task_id=plan.task_id,
    )
    lifecycle.abort_task_start(plan.task_id)
    with pytest.raises(LifecycleTaskStartPendingError, match="cleanup"):
        lifecycle.begin_task_start(plan_command, signature)
    with pytest.raises(LifecycleReceiptConflictError, match="different task start"):
        lifecycle.begin_task_shell_start(
            other.task_id, plan_command, "task-inventory", ("inventory",),
        )
    assert lifecycle._tasks[other.task_id].start_command_id is None
    assert len(lifecycle._tasks) == 3
    # The new-task predicate still refuses a command id that names a live
    # task's own command, here a shell reservation, as it did before.
    with pytest.raises(LifecycleTaskStartPendingError, match="cleanup"):
        lifecycle.begin_task_start(f"{39_402:032x}", signature)
    assert len(lifecycle._tasks) == 3


def test_lifecycle_signatures_retain_only_immutable_scalars() -> None:
    retained_resource = object()
    lifecycle = TaskLifecycle()
    with pytest.raises(TypeError, match="immutable scalars"):
        lifecycle.begin_task_start("start", (retained_resource,))
    with pytest.raises(TypeError, match="immutable scalars"):
        lifecycle.begin_admission(
            "plan",
            None,
            (retained_resource,),
        )
    token = _publish_lifecycle_session(
        lifecycle,
        f"{40_000:032x}",
    )
    plan = lifecycle.require_plan(f"{40_001:032x}")
    with pytest.raises(TypeError, match="immutable scalars"):
        lifecycle.begin_plan_mutation(plan, None, (retained_resource,))
    assert lifecycle.require_session(token.session_id, live=False) == token


def _publish_lifecycle_task(
    lifecycle: TaskLifecycle,
    command_id: str,
    session_id: str,
):
    signature = ("source", "target", None)
    task = lifecycle.begin_task_start(command_id, signature)
    admission = lifecycle.begin_admission(
        "task-plan",
        command_id,
        signature,
        task_id=task.task_id,
    )
    token = lifecycle.attach_session(admission, session_id)
    token, receipt = lifecycle.publish_start(
        admission,
        session_id,
        f"{int(session_id, 16) + 1:032x}",
    )
    return task, token, receipt


def test_lifecycle_command_guard_singleflights_equal_commands() -> None:
    lifecycle = TaskLifecycle()
    owner_entered = Event()
    release_owner = Event()
    contender_attempted = Event()
    contender_entered = Event()

    def owner() -> None:
        with lifecycle.command_guard("same-command"):
            owner_entered.set()
            assert release_owner.wait(2)

    def contender() -> None:
        assert owner_entered.wait(2)
        contender_attempted.set()
        with lifecycle.command_guard("same-command"):
            contender_entered.set()

    owner_thread = Thread(target=owner)
    contender_thread = Thread(target=contender)
    owner_thread.start()
    contender_thread.start()
    assert contender_attempted.wait(1)
    assert not contender_entered.wait(0.02)
    release_owner.set()
    owner_thread.join(2)
    contender_thread.join(2)
    assert not owner_thread.is_alive()
    assert not contender_thread.is_alive()
    assert contender_entered.is_set()


def test_lifecycle_command_guard_allows_disjoint_commands_to_overlap() -> None:
    lifecycle = TaskLifecycle()
    first_entered = Event()
    release_first = Event()
    second_entered = Event()

    def first() -> None:
        with lifecycle.command_guard("command-a"):
            first_entered.set()
            assert release_first.wait(2)

    def second() -> None:
        assert first_entered.wait(2)
        with lifecycle.command_guard("command-b"):
            second_entered.set()

    first_thread = Thread(target=first)
    second_thread = Thread(target=second)
    first_thread.start()
    second_thread.start()
    assert second_entered.wait(1)
    release_first.set()
    first_thread.join(2)
    second_thread.join(2)
    assert not first_thread.is_alive()
    assert not second_thread.is_alive()


def test_lifecycle_task_capacity_precedes_new_effect_but_not_replay() -> None:
    lifecycle = TaskLifecycle(task_capacity=2)
    command_id = f"{41_001:032x}"
    _task, _token, receipt = _publish_lifecycle_task(
        lifecycle,
        command_id,
        f"{41_002:032x}",
    )

    replay = lifecycle.begin_task_start(
        command_id,
        ("source", "target", None),
    )
    assert replay.replay == receipt
    with pytest.raises(LifecycleTaskSlotReservedError):
        lifecycle.begin_task_start(
            f"{41_003:032x}",
            ("other-source", "other-target", None),
        )
    assert TASK_EFFECT_CAPACITY == 128


def test_pending_start_cleanup_is_not_a_capacity_refusal() -> None:
    lifecycle = TaskLifecycle()
    command_id = f"{52_000:032x}"
    signature = ("source", "target", None)
    claim = lifecycle.begin_task_start(command_id, signature)
    token = lifecycle.begin_admission(
        "task-plan", command_id, signature, task_id=claim.task_id,
    )
    lifecycle.attach_session(token, f"{52_001:032x}")
    lifecycle.abort_task_start(claim.task_id)

    with pytest.raises(LifecycleTaskStartPendingError, match="cleanup") as pending:
        lifecycle.begin_task_start(command_id, signature)
    assert not isinstance(pending.value, LifecycleTaskCapacityError)

    full = TaskLifecycle(task_capacity=2)
    full.begin_task_start(f"{52_002:032x}", signature)
    with pytest.raises(LifecycleTaskSlotReservedError):
        full.begin_task_start(f"{52_003:032x}", signature)


def _finished_lifecycle_task(lifecycle: TaskLifecycle, seed: int):
    """A released task that keeps the Setup its first session was admitted with."""

    task, token, _receipt = _publish_lifecycle_task(
        lifecycle, f"{seed:032x}", f"{seed + 1:032x}",
    )
    lifecycle._tasks[task.task_id].setup = "setup"
    _release_lifecycle_task(lifecycle, task.task_id, f"{seed + 1:032x}")
    return task.task_id, f"{seed + 1:032x}"


def test_only_a_replacement_takes_the_last_task_slot() -> None:
    lifecycle = TaskLifecycle(task_capacity=3)
    old, session = _finished_lifecycle_task(lifecycle, 54_000)
    shell = lifecycle.begin_task_shell(f"{54_010:032x}")
    lifecycle.complete_task_shell(shell)
    replace = lambda command: lifecycle.begin_task_replacement(
        old, session, command, "task-plan", ("replacement",))

    # Two of three: the shell and the ordinary start are refused alike.
    with pytest.raises(LifecycleTaskSlotReservedError):
        lifecycle.begin_task_shell(f"{54_011:032x}")
    with pytest.raises(LifecycleTaskSlotReservedError):
        lifecycle.begin_task_start(f"{54_012:032x}", ("source", "target", None))
    claim = replace(f"{54_013:032x}")
    assert claim.replay is None and claim.task_id not in {old, shell.task_id}
    assert set(lifecycle._tasks) == {old, shell.task_id, claim.task_id}

    # Three of three: every kind is refused, by the other cause.
    for start in (replace, lifecycle.begin_task_shell):
        with pytest.raises(LifecycleTaskCapacityError) as full:
            start(f"{54_014:032x}")
        assert type(full.value) is LifecycleTaskCapacityError
    lifecycle.abort_task_start(claim.task_id)
    assert replace(f"{54_014:032x}").task_id not in {old, shell.task_id}


def _set(owner: str, name: str, value: object):
    def change(lifecycle: TaskLifecycle, task_id: str, session_id: str) -> None:
        held = lifecycle._tasks[task_id] if owner == "task" else lifecycle._sessions[session_id]
        setattr(held, name, value)
    return change


@pytest.mark.parametrize("change", (
    pytest.param(_set("task", "setup", None), id="no-setup-record"),
    pytest.param(_set("task", "retiring", True), id="closing"),
    pytest.param(_set("task", "retirement_claim_id", 1), id="retirement-claim"),
    pytest.param(_set("task", "admission_identity", 1), id="admission-claim"),
    pytest.param(_set("task", "start_command_id", "e" * 32), id="start-unpublished"),
    pytest.param(_set("task", "session_id", "e" * 32), id="another-session"),
    pytest.param(_set("session", "session_released", False), id="not-released"),
    pytest.param(_set("session", "terminal_digest", None), id="no-terminal"),
    pytest.param(_set("session", "settlement_claim", object()), id="settlement-claim"),
    pytest.param(_set("session", "observation_claim", object()), id="observation-claim"),
))
def test_a_task_still_in_use_cannot_be_replaced(change) -> None:
    lifecycle = TaskLifecycle()
    old, session = _finished_lifecycle_task(lifecycle, 54_100)
    change(lifecycle, old, session)
    with pytest.raises(LifecycleAssociationError, match="cannot be replaced"):
        lifecycle.begin_task_replacement(
            old, session, f"{54_110:032x}", "task-plan", ("replacement",))
    assert set(lifecycle._tasks) == {old}


def test_a_replacement_replays_from_the_new_tasks_own_receipt() -> None:
    lifecycle = TaskLifecycle()
    old, session = _finished_lifecycle_task(lifecycle, 54_200)
    command, signature = f"{54_210:032x}", ("replacement",)
    claim = lifecycle.begin_task_replacement(old, session, command, "task-plan", signature)
    admission = lifecycle.begin_admission("task-plan", command, signature, task_id=claim.task_id)
    lifecycle.attach_session(admission, f"{54_211:032x}")
    _token, receipt = lifecycle.publish_start(admission, f"{54_211:032x}", f"{54_212:032x}")
    assert receipt.task_id == claim.task_id

    for old_task, old_session in ((old, session), ("task-" + "e" * 32, "e" * 32)):
        again = lifecycle.begin_task_replacement(old_task, old_session, command, "task-plan", signature)
        assert again.replay == receipt
    with pytest.raises(LifecycleReceiptConflictError):
        lifecycle.begin_task_replacement(old, session, command, "task-plan", ("another",))
    # A new command must name the session the task has now.
    with pytest.raises(LifecycleAssociationError, match="cannot be replaced"):
        lifecycle.begin_task_replacement(old, "e" * 32, f"{54_213:032x}", "task-plan", signature)
    assert set(lifecycle._tasks) == {old, claim.task_id}


def test_lifecycle_capacity_singleflights_owner_and_joiner_at_limit() -> None:
    lifecycle = TaskLifecycle()
    signature = ("source", "target", None)
    # The owner takes the last ordinary slot; one more is kept for a replacement.
    for index in range(TASK_EFFECT_CAPACITY - 2):
        _publish_lifecycle_task(
            lifecycle,
            f"{49_000 + index:032x}",
            f"{50_000 + index:032x}",
        )

    command_id = f"{51_000:032x}"
    session_id = f"{51_001:032x}"
    owner_reserved = Event()
    joiner_attempted = Event()
    release_owner = Event()
    owner_results = []
    joiner_results = []

    def owner() -> None:
        with lifecycle.command_guard(command_id):
            task = lifecycle.begin_task_start(command_id, signature)
            owner_reserved.set()
            assert release_owner.wait(2)
            admission = lifecycle.begin_admission(
                "task-plan",
                command_id,
                signature,
                task_id=task.task_id,
            )
            lifecycle.attach_session(admission, session_id)
            _association, receipt = lifecycle.publish_start(
                admission,
                session_id,
                f"{51_002:032x}",
            )
            owner_results.append((task, receipt))

    def joiner() -> None:
        assert owner_reserved.wait(2)
        joiner_attempted.set()
        with lifecycle.command_guard(command_id):
            joiner_results.append(
                lifecycle.begin_task_start(command_id, signature)
            )

    owner_thread = Thread(target=owner)
    joiner_thread = Thread(target=joiner)
    owner_thread.start()
    joiner_thread.start()
    assert owner_reserved.wait(1)
    assert joiner_attempted.wait(1)
    assert joiner_results == []
    with pytest.raises(LifecycleTaskSlotReservedError):
        lifecycle.begin_task_start(f"{51_003:032x}", signature)
    release_owner.set()
    owner_thread.join(2)
    joiner_thread.join(2)
    assert not owner_thread.is_alive()
    assert not joiner_thread.is_alive()
    assert len(owner_results) == 1
    assert len(joiner_results) == 1
    assert joiner_results[0].task_id == owner_results[0][0].task_id
    assert joiner_results[0].replay == owner_results[0][1]


def test_staged_desktop_start_is_invisible_until_commit_and_survives_shutdown():
    lifecycle = TaskLifecycle()
    command, session, request = "1"*32, "2"*32, "3"*32
    task = lifecycle.begin_task_start(command, ())
    admission = lifecycle.begin_admission("task-plan", command, (), task_id=task.task_id)
    lifecycle.attach_session(admission, session)
    assert lifecycle.stage_start(admission, session, request) is None
    with pytest.raises(LifecycleAssociationError):
        lifecycle.stage_start(admission, "4"*32, request)
    assert not lifecycle._start_receipts
    lifecycle.close()
    _, receipt = lifecycle.publish_start(admission, session, request, committed=True)
    assert receipt.task_id == task.task_id
    assert lifecycle.begin_admission_rollback(admission) is None


def test_lifecycle_task_start_publication_replays_one_receipt() -> None:
    lifecycle = TaskLifecycle()
    command_id = f"{51_101:032x}"
    session_id = f"{51_102:032x}"
    request_id = f"{51_103:032x}"
    signature = ("source", "target", None)
    task = lifecycle.begin_task_start(command_id, signature)
    admission = lifecycle.begin_admission(
        "task-plan",
        command_id,
        signature,
        task_id=task.task_id,
    )
    lifecycle.attach_session(admission, session_id)
    association, receipt = lifecycle.publish_start(
        admission,
        session_id,
        request_id,
    )
    repeated_association, repeated_receipt = lifecycle.publish_start(
        admission,
        session_id,
        request_id,
    )
    assert repeated_association == association
    assert repeated_receipt == receipt
    replay = lifecycle.begin_task_start(command_id, signature)
    assert replay.task_id == task.task_id
    assert replay.replay == receipt
    assert len(lifecycle._tasks) == 1
    assert len(lifecycle._sessions) == 1
    assert len(lifecycle._plans) == 1
    assert list(lifecycle._start_receipts.values()) == [receipt]


def test_lifecycle_direct_replay_joins_close_and_refuses_sealed_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    command_id = f"{51_201:032x}"
    session_id = f"{51_202:032x}"
    _publish_lifecycle_session(
        lifecycle,
        session_id,
        command_id=command_id,
    )
    signature = ("source", "target", None)
    claim = lifecycle.begin_settlement(
        session_id,
        close_task=False,
    )
    replay_waiting = Event()
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if (
            condition is lifecycle._condition
            and current_thread().name == "direct-replay"
        ):
            replay_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    replays = []
    replay_thread = Thread(
        target=lambda: replays.append(
            lifecycle.replay_start(command_id, "plan", signature)
        ),
        name="direct-replay",
    )
    replay_thread.start()
    assert replay_waiting.wait(1)
    settlement = lifecycle.confirm_settlement(claim)
    lifecycle.complete_settlement(settlement)
    replay_thread.join(2)
    assert not replay_thread.is_alive()
    assert replays == [None]

    sealed = TaskLifecycle()
    sealed_command = f"{51_211:032x}"
    sealed_session = f"{51_212:032x}"
    _publish_lifecycle_session(
        sealed,
        sealed_session,
        command_id=sealed_command,
    )
    claim = sealed.begin_settlement(
        sealed_session,
        close_task=False,
    )
    sealed.confirm_settlement(claim)
    sealed.abandon_settlement(claim)
    with pytest.raises(LifecycleAssociationError, match="remains pending"):
        sealed.replay_start(sealed_command, "plan", signature)


def test_lifecycle_task_replay_crosses_release_but_joins_task_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    command_id = f"{51_301:032x}"
    session_id = f"{51_302:032x}"
    task, _token, receipt = _publish_lifecycle_task(
        lifecycle,
        command_id,
        session_id,
    )
    signature = ("source", "target", None)
    terminal_digest = b"t" * 32
    release = lifecycle.begin_settlement(
        session_id,
        task_id=task.task_id,
        close_task=False,
    )
    release_work = lifecycle.confirm_settlement(
        release,
        terminal_digest=terminal_digest,
        dispatcher_truth_observed=True,
    )
    assert lifecycle.replay_start(command_id, "task-plan", signature) == receipt
    lifecycle.complete_settlement(release_work)
    assert lifecycle.replay_start(command_id, "task-plan", signature) == receipt

    close = lifecycle.begin_settlement(
        session_id,
        task_id=task.task_id,
        close_task=True,
    )
    replay_waiting = Event()
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if (
            condition is lifecycle._condition
            and current_thread().name == "task-close-replay"
        ):
            replay_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    replays = []
    replay_thread = Thread(
        target=lambda: replays.append(
            lifecycle.replay_start(command_id, "task-plan", signature)
        ),
        name="task-close-replay",
    )
    replay_thread.start()
    assert replay_waiting.wait(1)
    close_work = lifecycle.confirm_settlement(
        close,
        terminal_digest=terminal_digest,
    )
    assert close_work.plan_token is not None
    retirement = lifecycle.begin_plan_retirement(close_work.plan_token)
    assert retirement is not None
    lifecycle.complete_plan_retirement(retirement)
    lifecycle.complete_settlement(close_work)
    replay_thread.join(2)
    assert not replay_thread.is_alive()
    assert replays == [None]


def _release_lifecycle_task(
    lifecycle: TaskLifecycle,
    task_id: str,
    session_id: str,
    marker: bytes = b"r" * 32,
) -> None:
    claim = lifecycle.begin_settlement(
        session_id,
        task_id=task_id,
        close_task=False,
    )
    work = lifecycle.confirm_settlement(
        claim,
        terminal_digest=marker,
        dispatcher_truth_observed=True,
    )
    lifecycle.complete_settlement(work)


def test_lifecycle_task_execution_publication_requires_reviewed_plan_task() -> None:
    lifecycle = TaskLifecycle()
    shell = lifecycle.begin_task_shell(f"{51_400:032x}")
    lifecycle.complete_task_shell(shell)
    command_id = f"{51_401:032x}"
    signature = ("missing-reviewed-plan",)
    lifecycle.begin_task_shell_start(
        shell.task_id,
        command_id,
        "task-execution",
        signature,
    )
    admission = lifecycle.begin_admission(
        "task-execution",
        command_id,
        signature,
        task_id=shell.task_id,
    )
    session_id = f"{51_402:032x}"
    lifecycle.attach_session(admission, session_id)

    with pytest.raises(RuntimeError, match="lost its reviewed plan"):
        lifecycle.publish_start(
            admission,
            session_id,
            f"{51_403:032x}",
        )

    assert lifecycle.replay_start(
        command_id,
        "task-execution",
        signature,
    ) is None


def test_m1_7_task_followup_preserves_plan_and_both_exact_start_replays() -> None:
    lifecycle = TaskLifecycle()
    plan_command = f"{51_401:032x}"
    plan_session = f"{51_402:032x}"
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        plan_command,
        plan_session,
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_session)

    execution_command = f"{51_403:032x}"
    execution_signature = (plan_receipt.request_id, 0, False)
    claim = lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        execution_command,
        "task-execution",
        execution_signature,
    )
    assert claim.replay is None
    execution_session = f"{51_404:032x}"
    execution_request = f"{51_405:032x}"
    admission = lifecycle.begin_admission(
        "task-execution",
        execution_command,
        execution_signature,
        task_id=task.task_id,
    )
    lifecycle.attach_session(admission, execution_session)
    _association, execution_receipt = lifecycle.publish_start(
        admission,
        execution_session,
        execution_request,
    )

    assert lifecycle.replay_start(
        plan_command,
        "task-plan",
        ("source", "target", None),
    ) == plan_receipt
    assert lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        execution_command,
        "task-execution",
        execution_signature,
    ).replay == execution_receipt
    assert lifecycle._tasks[task.task_id].session_id == execution_session
    assert lifecycle._tasks[task.task_id].execution_session_id == execution_session
    assert lifecycle._sessions[execution_session].plan_token == lifecycle.require_plan(
        plan_receipt.request_id
    )
    assert len(lifecycle._sessions) == 2
    with pytest.raises(LifecycleAssociationError, match="superseded"):
        lifecycle.begin_settlement(
            plan_session,
            task_id=task.task_id,
            close_task=True,
        )
    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id,
            plan_receipt.request_id,
            f"{51_406:032x}",
            "task-execution",
            (plan_receipt.request_id, 1, False),
        )


def test_m1_7_task_followup_rollback_restores_released_plan_for_retry() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        f"{51_411:032x}",
        f"{51_412:032x}",
    )
    plan_session = plan_receipt.session_id
    _release_lifecycle_task(lifecycle, task.task_id, plan_session)
    command = f"{51_413:032x}"
    signature = (plan_receipt.request_id, 0, False)
    lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        command,
        "task-execution",
        signature,
    )
    admission = lifecycle.begin_admission(
        "task-execution",
        command,
        signature,
        task_id=task.task_id,
    )
    lifecycle.attach_session(admission, f"{51_414:032x}")
    rollback = lifecycle.begin_admission_rollback(admission)
    assert rollback is not None
    lifecycle.complete_admission_rollback(rollback)
    lifecycle.abort_task_start(task.task_id)

    retained = lifecycle._tasks[task.task_id]
    assert retained.session_id == plan_session
    assert retained.start_kind is None
    retry = lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        f"{51_415:032x}",
        "task-execution",
        (plan_receipt.request_id, 0, True),
    )
    assert retry.replay is None


def _publish_lifecycle_followup(
    lifecycle: TaskLifecycle,
    task_id: str,
    request_id: str,
    command_id: str,
    signature: tuple[object, ...],
    session_id: str,
    published_request_id: str,
    kind: str = "task-execution",
):
    if kind == "task-execution":
        lifecycle.begin_task_followup(
            task_id, request_id, command_id, kind, signature,
        )
    else:
        lifecycle.begin_task_inventory_refresh(
            task_id, request_id, command_id, signature,
        )
    admission = lifecycle.begin_admission(
        kind, command_id, signature, task_id=task_id,
    )
    lifecycle.attach_session(admission, session_id)
    _token, receipt = lifecycle.publish_start(
        admission, session_id, published_request_id,
    )
    _release_lifecycle_task(lifecycle, task_id, session_id, b"f" * 32)
    return receipt


def test_task_execution_followup_stays_once_after_inventory_refresh() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle, f"{51_501:032x}", f"{51_502:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_receipt.session_id)
    plan_request = plan_receipt.request_id
    execution_command = f"{51_503:032x}"
    execution_signature = (plan_request, 0, False)
    execution = _publish_lifecycle_followup(
        lifecycle, task.task_id, plan_request, execution_command,
        execution_signature, f"{51_504:032x}", f"{51_505:032x}",
    )
    _publish_lifecycle_followup(
        lifecycle, task.task_id, execution.request_id, f"{51_506:032x}",
        ("refresh",), f"{51_507:032x}", f"{51_508:032x}",
        kind="task-inventory",
    )
    assert lifecycle._tasks[task.task_id].start_kind == "task-inventory"

    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id, plan_request, f"{51_509:032x}", "task-execution",
            (plan_request, 1, False),
        )
    assert lifecycle._tasks[task.task_id].start_command_id == f"{51_506:032x}"
    assert lifecycle.begin_task_followup(
        task.task_id, plan_request, execution_command, "task-execution",
        execution_signature,
    ).replay == execution


def test_task_execution_followup_stays_once_after_aborted_inventory() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle, f"{51_511:032x}", f"{51_512:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_receipt.session_id)
    plan_request = plan_receipt.request_id
    execution = _publish_lifecycle_followup(
        lifecycle, task.task_id, plan_request, f"{51_513:032x}",
        (plan_request, 0, False), f"{51_514:032x}", f"{51_515:032x}",
    )
    lifecycle.begin_task_inventory_refresh(
        task.task_id, execution.request_id, f"{51_516:032x}", ("refresh",),
    )
    lifecycle.abort_task_start(task.task_id)
    assert lifecycle._tasks[task.task_id].start_kind is None

    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id, plan_request, f"{51_517:032x}", "task-execution",
            (plan_request, 1, False),
        )
    assert lifecycle.begin_task_followup(
        task.task_id, plan_request, f"{51_513:032x}", "task-execution",
        (plan_request, 0, False),
    ).replay == execution


def test_task_execution_followup_refusal_keeps_pending_inventory_claim() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle, f"{51_531:032x}", f"{51_532:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_receipt.session_id)
    plan_request = plan_receipt.request_id
    execution = _publish_lifecycle_followup(
        lifecycle, task.task_id, plan_request, f"{51_533:032x}",
        (plan_request, 0, False), f"{51_534:032x}", f"{51_535:032x}",
    )
    inventory_command = f"{51_536:032x}"
    lifecycle.begin_task_inventory_refresh(
        task.task_id, execution.request_id, inventory_command, ("refresh",),
    )

    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id, plan_request, f"{51_537:032x}", "task-execution",
            (plan_request, 1, False),
        )
    retained = lifecycle._tasks[task.task_id]
    assert retained.start_command_id == inventory_command
    assert retained.start_kind == "task-inventory"


def test_inventory_activity_requires_the_exact_released_prior_session() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle, f"{51_541:032x}", f"{51_542:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_receipt.session_id)
    plan_request = plan_receipt.request_id
    with pytest.raises(LifecycleAssociationError, match="inventory refresh"):
        lifecycle.begin_task_inventory_refresh(
            task.task_id, plan_request, f"{51_543:032x}", ("refresh",),
        )
    execution = _publish_lifecycle_followup(
        lifecycle, task.task_id, plan_request, f"{51_544:032x}",
        (plan_request, 0, False), f"{51_545:032x}", f"{51_546:032x}",
    )
    execution_command = lifecycle._tasks[task.task_id].start_command_id

    with pytest.raises(LifecycleAssociationError, match="inventory refresh"):
        lifecycle.begin_task_inventory_integrity(
            task.task_id, plan_request, f"{51_547:032x}", ("verify",),
        )
    assert lifecycle._tasks[task.task_id].start_command_id == execution_command
    claim = lifecycle.begin_task_inventory_integrity(
        task.task_id, execution.request_id, f"{51_547:032x}", ("verify",),
    )
    assert claim.replay is None
    assert lifecycle._tasks[task.task_id].start_kind == "task-integrity"


def test_task_execution_followup_stays_once_after_abort_following_publication() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle, f"{51_541:032x}", f"{51_542:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_receipt.session_id)
    plan_request = plan_receipt.request_id
    command = f"{51_543:032x}"
    signature = (plan_request, 0, False)
    lifecycle.begin_task_followup(
        task.task_id, plan_request, command, "task-execution", signature,
    )
    admission = lifecycle.begin_admission(
        "task-execution", command, signature, task_id=task.task_id,
    )
    execution_session = f"{51_544:032x}"
    lifecycle.attach_session(admission, execution_session)
    lifecycle.publish_start(admission, execution_session, f"{51_545:032x}")
    lifecycle.abort_task_start(task.task_id)
    assert lifecycle._tasks[task.task_id].start_kind is None
    _release_lifecycle_task(lifecycle, task.task_id, execution_session)

    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id, plan_request, f"{51_546:032x}", "task-execution",
            (plan_request, 1, False),
        )


def test_task_execution_followup_aborted_before_binding_stays_retryable() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle, f"{51_521:032x}", f"{51_522:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_receipt.session_id)
    plan_request = plan_receipt.request_id
    lifecycle.begin_task_followup(
        task.task_id, plan_request, f"{51_523:032x}", "task-execution",
        (plan_request, 0, False),
    )
    lifecycle.abort_task_start(task.task_id)
    assert lifecycle._tasks[task.task_id].execution_session_id is None

    execution = _publish_lifecycle_followup(
        lifecycle, task.task_id, plan_request, f"{51_524:032x}",
        (plan_request, 0, True), f"{51_525:032x}", f"{51_526:032x}",
    )
    _publish_lifecycle_followup(
        lifecycle, task.task_id, execution.request_id, f"{51_527:032x}",
        ("refresh",), f"{51_528:032x}", f"{51_529:032x}",
        kind="task-inventory",
    )
    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id, plan_request, f"{51_530:032x}", "task-execution",
            (plan_request, 1, False),
        )


def test_m1_7_task_close_waits_for_reserved_followup_admission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        f"{51_416:032x}",
        f"{51_417:032x}",
    )
    plan_session = plan_receipt.session_id
    _release_lifecycle_task(lifecycle, task.task_id, plan_session)
    command = f"{51_418:032x}"
    signature = (plan_receipt.request_id, 0, False)
    lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        command,
        "task-execution",
        signature,
    )

    close_waiting = Event()
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if (
            condition is lifecycle._condition
            and current_thread().name == "reserved-followup-close"
        ):
            close_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    close_errors: list[BaseException] = []

    def close_original_plan() -> None:
        try:
            lifecycle.begin_settlement(
                plan_session,
                task_id=task.task_id,
                close_task=True,
            )
        except BaseException as error:
            close_errors.append(error)

    close_thread = Thread(target=close_original_plan, name="reserved-followup-close")
    close_thread.start()
    assert close_waiting.wait(1)

    admission = lifecycle.begin_admission(
        "task-execution",
        command,
        signature,
        task_id=task.task_id,
    )
    execution_session = f"{51_419:032x}"
    lifecycle.attach_session(admission, execution_session)
    lifecycle.publish_start(
        admission,
        execution_session,
        f"{51_420:032x}",
    )
    close_thread.join(2)

    assert not close_thread.is_alive()
    assert len(close_errors) == 1
    assert isinstance(close_errors[0], LifecycleAssociationError)
    assert "superseded" in str(close_errors[0])


def test_m1_7_task_close_continues_after_reserved_followup_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        f"{51_427:032x}",
        f"{51_428:032x}",
    )
    plan_session = plan_receipt.session_id
    _release_lifecycle_task(lifecycle, task.task_id, plan_session)
    command = f"{51_429:032x}"
    signature = (plan_receipt.request_id, 0, False)
    lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        command,
        "task-execution",
        signature,
    )
    admission = lifecycle.begin_admission(
        "task-execution",
        command,
        signature,
        task_id=task.task_id,
    )
    close_waiting = Event()
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if (
            condition is lifecycle._condition
            and current_thread().name == "rollback-followup-close"
        ):
            close_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    close_claims = []
    close_thread = Thread(
        target=lambda: close_claims.append(
            lifecycle.begin_settlement(
                plan_session,
                task_id=task.task_id,
                close_task=True,
            )
        ),
        name="rollback-followup-close",
    )
    close_thread.start()
    assert close_waiting.wait(1)

    lifecycle.attach_session(admission, f"{51_430:032x}")
    rollback = lifecycle.begin_admission_rollback(admission)
    assert rollback is not None
    lifecycle.complete_admission_rollback(rollback)
    lifecycle.abort_task_start(task.task_id)
    close_thread.join(2)

    assert not close_thread.is_alive()
    assert len(close_claims) == 1
    lifecycle.abandon_settlement(close_claims[0])
    assert lifecycle.require_plan(plan_receipt.request_id).request_id == (
        plan_receipt.request_id
    )


def test_m1_7_task_close_rechecks_release_claim_after_followup_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        f"{51_431:032x}",
        f"{51_432:032x}",
    )
    plan_session = plan_receipt.session_id
    _release_lifecycle_task(lifecycle, task.task_id, plan_session)
    lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        f"{51_433:032x}",
        "task-execution",
        (plan_receipt.request_id, 0, False),
    )
    first_wait = Event()
    second_wait = Event()
    waits = 0
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        nonlocal waits
        if (
            condition is lifecycle._condition
            and current_thread().name == "release-claim-close"
        ):
            waits += 1
            (first_wait if waits == 1 else second_wait).set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    close_claims = []
    close_thread = Thread(
        target=lambda: close_claims.append(
            lifecycle.begin_settlement(
                plan_session,
                task_id=task.task_id,
                close_task=True,
            )
        ),
        name="release-claim-close",
    )
    close_thread.start()
    assert first_wait.wait(1)
    release = lifecycle.begin_settlement(
        plan_session,
        task_id=task.task_id,
        close_task=False,
    )
    lifecycle.abort_task_start(task.task_id)
    assert second_wait.wait(1)

    assert lifecycle._sessions[plan_session].settlement_claim == release
    assert close_claims == []
    release_work = lifecycle.confirm_settlement(
        release,
        terminal_digest=b"r" * 32,
    )
    assert release_work.replay
    lifecycle.complete_settlement(release_work)
    close_thread.join(2)

    assert not close_thread.is_alive()
    assert len(close_claims) == 1
    assert lifecycle._sessions[plan_session].settlement_claim == close_claims[0]
    lifecycle.abandon_settlement(close_claims[0])


def test_m1_7_two_task_close_waiters_keep_exact_claim_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        f"{51_434:032x}",
        f"{51_435:032x}",
    )
    marker = b"r" * 32
    _release_lifecycle_task(
        lifecycle,
        task.task_id,
        plan_receipt.session_id,
        marker,
    )
    first = lifecycle.begin_settlement(
        plan_receipt.session_id,
        task_id=task.task_id,
        close_task=True,
    )
    second_waiting = Event()
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if (
            condition is lifecycle._condition
            and current_thread().name == "second-task-close"
        ):
            second_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)
    second_claims = []
    second_thread = Thread(
        target=lambda: second_claims.append(
            lifecycle.begin_settlement(
                plan_receipt.session_id,
                task_id=task.task_id,
                close_task=True,
            )
        ),
        name="second-task-close",
    )
    second_thread.start()
    assert second_waiting.wait(1)
    assert lifecycle._sessions[plan_receipt.session_id].settlement_claim == first

    lifecycle.confirm_settlement(first, terminal_digest=marker)
    lifecycle.abandon_settlement(first)
    second_thread.join(2)

    assert not second_thread.is_alive()
    assert len(second_claims) == 1
    assert second_claims[0].claim_id != first.claim_id
    assert lifecycle._sessions[plan_receipt.session_id].settlement_claim == (
        second_claims[0]
    )
    lifecycle.abandon_settlement(second_claims[0])


def test_m1_7_task_close_fences_later_followup_without_losing_plan() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        f"{51_420:032x}",
        f"{51_421:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, plan_receipt.session_id)
    close = lifecycle.begin_settlement(
        plan_receipt.session_id,
        task_id=task.task_id,
        close_task=True,
    )

    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id,
            plan_receipt.request_id,
            f"{51_422:032x}",
            "task-execution",
            (plan_receipt.request_id, 0, False),
        )

    with pytest.raises(RuntimeError, match="terminal truth"):
        lifecycle.confirm_settlement(close, terminal_digest=b"x" * 32)
    lifecycle.abandon_settlement(close)
    assert lifecycle.require_plan(plan_receipt.request_id).request_id == (
        plan_receipt.request_id
    )
    assert lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        f"{51_423:032x}",
        "task-execution",
        (plan_receipt.request_id, 0, False),
    ).replay is None


def test_m1_7_confirmed_task_close_keeps_retirement_fence_on_retry() -> None:
    lifecycle = TaskLifecycle()
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        f"{51_424:032x}",
        f"{51_425:032x}",
    )
    marker = b"r" * 32
    _release_lifecycle_task(
        lifecycle,
        task.task_id,
        plan_receipt.session_id,
        marker,
    )
    close = lifecycle.begin_settlement(
        plan_receipt.session_id,
        task_id=task.task_id,
        close_task=True,
    )
    lifecycle.confirm_settlement(close, terminal_digest=marker)
    lifecycle.abandon_settlement(close)

    with pytest.raises(LifecycleAssociationError, match="follow-up"):
        lifecycle.begin_task_followup(
            task.task_id,
            plan_receipt.request_id,
            f"{51_426:032x}",
            "task-execution",
            (plan_receipt.request_id, 0, False),
        )
    retry = lifecycle.begin_settlement(
        plan_receipt.session_id,
        task_id=task.task_id,
        close_task=True,
    )
    assert retry.claim_id != close.claim_id


def test_m1_7_task_close_after_followup_retires_both_bounded_receipts() -> None:
    lifecycle = TaskLifecycle()
    plan_command = f"{51_421:032x}"
    task, _token, plan_receipt = _publish_lifecycle_task(
        lifecycle,
        plan_command,
        f"{51_422:032x}",
    )
    _release_lifecycle_task(
        lifecycle,
        task.task_id,
        plan_receipt.session_id,
    )
    execution_command = f"{51_423:032x}"
    signature = (plan_receipt.request_id, 0, False)
    lifecycle.begin_task_followup(
        task.task_id,
        plan_receipt.request_id,
        execution_command,
        "task-execution",
        signature,
    )
    admission = lifecycle.begin_admission(
        "task-execution",
        execution_command,
        signature,
        task_id=task.task_id,
    )
    execution_session = f"{51_424:032x}"
    lifecycle.attach_session(admission, execution_session)
    lifecycle.publish_start(
        admission,
        execution_session,
        f"{51_425:032x}",
    )
    _release_lifecycle_task(lifecycle, task.task_id, execution_session, b"e" * 32)
    close = lifecycle.begin_settlement(
        execution_session,
        task_id=task.task_id,
        close_task=True,
    )
    work = lifecycle.confirm_settlement(close, terminal_digest=b"e" * 32)
    assert work.plan_token is not None
    retirement = lifecycle.begin_plan_retirement(work.plan_token)
    assert retirement is not None
    lifecycle.complete_plan_retirement(retirement)
    lifecycle.complete_settlement(work)

    assert lifecycle._tasks == {}
    assert lifecycle._sessions == {}
    assert lifecycle._start_receipts == {}


def test_lifecycle_admission_claim_owns_exact_liabilities() -> None:
    lifecycle = TaskLifecycle()
    detail_owner = ("execution", f"{41_101:032x}")
    pre_attach = lifecycle.begin_admission(
        "execution",
        f"{41_102:032x}",
        ("execution",),
        detail_owner=detail_owner,
    )
    retirement = lifecycle.begin_admission_rollback(pre_attach)
    assert retirement is not None
    assert (retirement.session_id, retirement.detail_owner) == (
        None,
        detail_owner,
    )
    lifecycle.complete_admission_rollback(retirement)
    assert lifecycle.begin_admission_rollback(pre_attach) is None

    bound = lifecycle.begin_admission(
        "execution",
        f"{41_103:032x}",
        ("execution",),
        detail_owner=detail_owner,
    )
    session_id = f"{41_104:032x}"
    association = lifecycle.attach_session(bound, session_id)
    retirement = lifecycle.begin_admission_rollback(bound)
    assert retirement is not None
    assert (retirement.session_id, retirement.detail_owner) == (
        session_id,
        detail_owner,
    )
    lifecycle.complete_admission_rollback(retirement)
    with pytest.raises(LifecycleAssociationError):
        lifecycle.require_session(association.session_id, live=False)


def test_lifecycle_whole_settlement_claim_excludes_reobserve_and_same_session_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    session_id = f"{42_001:032x}"
    _publish_lifecycle_session(lifecycle, session_id)
    disjoint_id = f"{42_002:032x}"
    _publish_lifecycle_session(lifecycle, disjoint_id)
    observation = lifecycle.begin_observation(session_id)
    claims = []
    failures: list[BaseException] = []
    owner_waiting = Event()
    peer_waiting = Event()
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if condition is lifecycle._condition:
            if current_thread().name == "settlement-owner":
                owner_waiting.set()
            elif current_thread().name == "settlement-peer":
                peer_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)

    def settle(label: str) -> None:
        try:
            claims.append(
                (
                    label,
                    lifecycle.begin_settlement(
                        session_id,
                        close_task=False,
                    ),
                )
            )
        except BaseException as error:
            failures.append(error)

    owner = Thread(
        target=settle,
        args=("owner",),
        name="settlement-owner",
    )
    owner.start()
    assert owner_waiting.wait(1)

    peer = Thread(
        target=settle,
        args=("peer",),
        name="settlement-peer",
    )
    peer.start()
    assert peer_waiting.wait(1)
    assert claims == []

    disjoint = lifecycle.begin_settlement(
        disjoint_id,
        close_task=False,
    )
    lifecycle.abandon_settlement(disjoint)

    lifecycle.end_observation(observation)
    owner.join(2)
    assert not owner.is_alive()
    assert failures == []
    assert len(claims) == 1
    assert claims[0][0] == "owner"
    with pytest.raises(LifecycleAssociationError, match="retired"):
        lifecycle.begin_observation(session_id)
    assert peer.is_alive()

    lifecycle.abandon_settlement(claims[0][1])
    peer.join(2)
    assert not peer.is_alive()
    assert failures == []
    assert [label for label, _claim in claims] == ["owner", "peer"]
    lifecycle.abandon_settlement(claims[1][1])

    replacement = lifecycle.begin_observation(session_id)
    lifecycle.end_observation(replacement)


def test_observation_claim_retries_from_observer_truth_without_marker_history(
) -> None:
    lifecycle = TaskLifecycle()
    session_id = f"{42_101:032x}"
    _publish_lifecycle_session(lifecycle, session_id)
    first = lifecycle.begin_observation(session_id)
    lifecycle.end_observation(first)

    replacement = lifecycle.begin_observation(session_id)
    lifecycle.end_observation(first)
    with lifecycle._condition:
        assert lifecycle._sessions[session_id].observation_claim == replacement
    lifecycle.end_observation(replacement)

    settlement = lifecycle.begin_settlement(
        session_id,
        close_task=False,
    )
    work = lifecycle.confirm_settlement(settlement)
    assert (work.session_id, work.detail_owner, work.plan_token) == (
        session_id,
        None,
        None,
    )
    lifecycle.abandon_settlement(settlement)


def test_lifecycle_close_wakes_settlement_claim_waiter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    session_id = f"{44_001:032x}"
    _publish_lifecycle_session(lifecycle, session_id)
    observation = lifecycle.begin_observation(session_id)
    failures: list[BaseException] = []
    settlement_waiting = Event()
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait

    def observe_wait(condition, timeout=None):
        if (
            condition is lifecycle._condition
            and current_thread().name == "settlement-close-waiter"
        ):
            settlement_waiting.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)

    def settle() -> None:
        try:
            lifecycle.begin_settlement(session_id, close_task=False)
        except BaseException as error:
            failures.append(error)

    waiter = Thread(target=settle, name="settlement-close-waiter")
    waiter.start()
    assert settlement_waiting.wait(1)
    lifecycle.close()
    waiter.join(2)
    assert not waiter.is_alive()
    assert len(failures) == 1
    assert type(failures[0]) is LifecycleAssociationError
    lifecycle.end_observation(observation)


def test_lifecycle_whole_settlement_claim_retries_exact_subject() -> None:
    lifecycle = TaskLifecycle()
    session_id = f"{45_001:032x}"
    _publish_lifecycle_session(lifecycle, session_id)

    first = lifecycle.begin_settlement(
        session_id,
        close_task=False,
    )
    first_work = lifecycle.confirm_settlement(first)
    assert (
        first_work.session_id,
        first_work.detail_owner,
        first_work.plan_token,
        first_work.replay,
    ) == (session_id, None, None, False)
    lifecycle.abandon_settlement(first)

    retry = lifecycle.begin_settlement(
        session_id,
        close_task=False,
    )
    retry_work = lifecycle.confirm_settlement(retry)
    assert retry_work.claim != first_work.claim
    assert (
        retry_work.session_id,
        retry_work.detail_owner,
        retry_work.plan_token,
        retry_work.replay,
    ) == (
        first_work.session_id,
        first_work.detail_owner,
        first_work.plan_token,
        first_work.replay,
    )
    lifecycle.complete_settlement(retry_work)
    with pytest.raises(LifecycleAssociationError):
        lifecycle.require_session(session_id, live=False)


def test_lifecycle_plan_token_scopes_receipts_and_rejects_revival() -> None:
    lifecycle = TaskLifecycle()
    request_id = f"{46_001:032x}"
    command_id = f"{46_002:032x}"
    signature = (0, ("operation-a",), ())
    session_id = f"{46_000:032x}"
    _publish_lifecycle_session(lifecycle, session_id)
    assert request_id == f"{int(session_id, 16) + 1:032x}"
    token = lifecycle.require_plan(request_id)
    mutation = lifecycle.begin_plan_mutation(token, command_id, signature)
    assert not mutation.replay
    lifecycle.complete_plan_mutation(mutation)
    assert lifecycle.begin_plan_mutation(
        token,
        command_id,
        signature,
    ).replay
    retirement = lifecycle.begin_plan_retirement(token)
    assert retirement is not None
    lifecycle.complete_plan_retirement(retirement)

    with pytest.raises(LifecycleAssociationError, match="retired"):
        lifecycle.begin_plan_mutation(token, command_id, signature)
    with pytest.raises(LifecycleAssociationError, match="retired"):
        lifecycle.require_plan(request_id)

    successor_session = f"{46_100:032x}"
    _publish_lifecycle_session(
        lifecycle,
        successor_session,
    )
    successor_request = f"{int(successor_session, 16) + 1:032x}"
    successor = lifecycle.require_plan(successor_request)
    assert lifecycle.begin_plan_retirement(token) is None
    fresh = lifecycle.begin_plan_mutation(successor, command_id, signature)
    assert not fresh.replay
    lifecycle.complete_plan_mutation(fresh)
    replay = lifecycle.begin_plan_mutation(successor, command_id, signature)
    assert replay.replay
    with pytest.raises(LifecycleReceiptConflictError, match="different"):
        lifecycle.begin_plan_mutation(
            successor,
            command_id,
            (1, ("operation-a",), ()),
        )


def test_lifecycle_plan_retirement_excludes_mutation_and_wakes_exactly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lifecycle = TaskLifecycle()
    session_id = f"{47_000:032x}"
    _publish_lifecycle_session(lifecycle, session_id)
    token = lifecycle.require_plan(f"{47_001:032x}")
    mutation = lifecycle.begin_plan_mutation(
        token,
        f"{47_002:032x}",
        (0, ("operation-a",), ()),
    )
    waiter_entered = Event()
    second_retirement_waiting = Event()
    mutation_waiting = Event()
    reader_waiting = Event()
    retirements = []
    failures: list[BaseException] = []
    condition_type = type(lifecycle._condition)
    original_wait = condition_type.wait
    wait_condition = lifecycle._condition

    def observe_wait(condition, timeout=None):
        if condition is wait_condition:
            if current_thread().name == "second-plan-retirement":
                second_retirement_waiting.set()
            elif current_thread().name == "retirement-mutation-contender":
                mutation_waiting.set()
            elif current_thread().name == "retirement-plan-reader":
                reader_waiting.set()
            else:
                waiter_entered.set()
        return original_wait(condition, timeout)

    monkeypatch.setattr(condition_type, "wait", observe_wait)

    def retire() -> None:
        try:
            retirements.append(lifecycle.begin_plan_retirement(token))
        except BaseException as error:
            failures.append(error)

    waiter = Thread(target=retire)
    waiter.start()
    assert waiter_entered.wait(1)
    mutation_failures: list[BaseException] = []

    def mutate_during_retirement() -> None:
        try:
            lifecycle.begin_plan_mutation(
                token,
                f"{47_003:032x}",
                (1, ("operation-a",), ()),
            )
        except BaseException as error:
            mutation_failures.append(error)

    contender = Thread(
        target=mutate_during_retirement,
        name="retirement-mutation-contender",
    )
    contender.start()
    assert mutation_waiting.wait(1)
    reader_failures: list[BaseException] = []

    def read_during_retirement() -> None:
        try:
            lifecycle.require_plan(token.request_id)
        except BaseException as error:
            reader_failures.append(error)

    reader = Thread(
        target=read_during_retirement,
        name="retirement-plan-reader",
    )
    reader.start()
    assert reader_waiting.wait(1)
    lifecycle.complete_plan_mutation(mutation)
    waiter.join(2)
    assert not waiter.is_alive()
    assert failures == []
    assert len(retirements) == 1
    second_retirements = []
    second_retirement = Thread(
        target=lambda: second_retirements.append(
            lifecycle.begin_plan_retirement(token)
        ),
        name="second-plan-retirement",
    )
    second_retirement.start()
    assert second_retirement_waiting.wait(1)
    lifecycle.complete_plan_retirement(retirements[0])
    second_retirement.join(2)
    contender.join(2)
    reader.join(2)
    assert not second_retirement.is_alive()
    assert not contender.is_alive()
    assert not reader.is_alive()
    assert second_retirements == [None]
    assert len(mutation_failures) == 1
    assert type(mutation_failures[0]) is LifecycleAssociationError
    assert len(reader_failures) == 1
    assert type(reader_failures[0]) is LifecycleAssociationError
    lifecycle.complete_plan_retirement(retirements[0])
    with pytest.raises(LifecycleAssociationError, match="retired"):
        lifecycle.require_plan(token.request_id)

    closing = TaskLifecycle()
    closing_session = f"{47_100:032x}"
    _publish_lifecycle_session(closing, closing_session)
    closing_token = closing.require_plan(f"{47_101:032x}")
    closing_mutation = closing.begin_plan_mutation(
        closing_token,
        f"{47_102:032x}",
        (0, ("operation-b",), ()),
    )
    waiter_entered.clear()
    wait_condition = closing._condition
    closing_failures: list[BaseException] = []

    def retire_while_closing() -> None:
        try:
            closing.begin_plan_retirement(closing_token)
        except BaseException as error:
            closing_failures.append(error)

    closing_waiter = Thread(target=retire_while_closing)
    closing_waiter.start()
    assert waiter_entered.wait(1)
    closing.close()
    closing_waiter.join(2)
    assert not closing_waiter.is_alive()
    assert len(closing_failures) == 1
    assert type(closing_failures[0]) is RuntimeError
    closing.abandon_plan_mutation(closing_mutation)

    reopening = TaskLifecycle()
    reopening_session = f"{47_200:032x}"
    _publish_lifecycle_session(reopening, reopening_session)
    reopening_token = reopening.require_plan(f"{47_201:032x}")
    reopening_retirement = reopening.begin_plan_retirement(reopening_token)
    mutation_waiting.clear()
    wait_condition = reopening._condition
    resumed_mutations = []

    def mutate_after_abandon() -> None:
        resumed_mutations.append(
            reopening.begin_plan_mutation(
                reopening_token,
                f"{47_202:032x}",
                (0, ("operation-c",), ()),
            )
        )

    resumed = Thread(
        target=mutate_after_abandon,
        name="retirement-mutation-contender",
    )
    resumed.start()
    assert mutation_waiting.wait(1)
    reopening.abandon_plan_retirement(reopening_retirement)
    resumed.join(2)
    assert not resumed.is_alive()
    assert len(resumed_mutations) == 1
    assert not resumed_mutations[0].replay
    reopening.abandon_plan_mutation(resumed_mutations[0])
