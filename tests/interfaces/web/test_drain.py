from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
import gc
import json
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from weakref import ref

import pytest

from _bridge_result_support import dispatch_result

from _event_v5_fixtures import maximum_reliable_envelope
from namisync.core.events import (
    CORE_EVENT_SCHEMA_VERSION,
    Gap,
    ItemOutcome,
    Progress,
    StateChanged,
)
from namisync.core.evidence import Outcome
from namisync.core.session import OperationResult, SessionId, SessionState
from namisync.dispatcher import (
    Dispatcher,
    PreparedSession,
    SessionCleanupPending,
    SessionNotFound,
    WorkflowRegistration,
)
from namisync.dispatcher import event_bus as event_bus_module
from namisync.interfaces import service as service_module
from namisync.interfaces.service import NamiSyncService, PlanSession
from namisync.interfaces.web.bridge import (
    BRIDGE_SCHEMA_VERSION,
    BridgeResponseTooLargeError,
    _admit_task_drain_response_prefix,
    _consume_task_drain_response,
    _peek_task_drain_response,
)
from namisync.interfaces.web import drain as drain_module
from namisync.interfaces.web.drain import (
    DrainBusyError,
    ObservationConflictError,
    TaskRegistry,
)
from namisync.interfaces.task_port import (
    TASK_EFFECT_CAPACITY,
    TaskAdmissionBusyError,
    TaskCapacityError,
    TaskCloseRequestView,
    TaskDatabaseMaintenanceError,
    TaskIntentConflictError,
    TaskCloseView,
    TaskDrainView,
    TaskEventUpdateView,
    TaskRecordUpdateView,
    TaskSessionReleaseView,
    TaskShellView,
    TaskStartOutcome,
    TaskStartView,
    TaskTerminalDelivery,
    TaskUnavailableError,
)
from namisync.workflows import (
    EXECUTION_KIND,
    INVENTORY_KIND,
    PLAN_KIND,
    LocationCandidate,
    SessionAdmissionRefused,
)
from namisync.workflows.views import SessionEventView, SessionRecordView
from tests.interfaces.web._drain_fixtures import (
    DRAIN,
    REQUEST,
    SESSION,
    SETUP_OPTIONS,
    _ManualClock,
    _Service,
    _drain_until_record,
    _event,
    _execution_event,
    _inventory_read_registry,
    _make_registry,
    _mark_terminal_drained,
    _progress_wait,
    _record,
    _registry,
    _setup_snapshot,
    _shell_command_id,
    _start,
    _start_wire_intent,
    _wait_terminal,
)


def _raise_private_failure(
    references: list[object],
    *,
    exception_base: type[BaseException] = Exception,
    hostile_text: bool = False,
) -> None:
    payload_type = type("PrivatePayload", (), {})

    def render(_error: BaseException) -> str:
        raise AssertionError("private recovery failure text was rendered")

    failure_type = type(
        "PrivateFailure",
        (exception_base,),
        {"__str__": render} if hostile_text else {},
    )
    attached_payload = payload_type()
    cause_payload = payload_type()
    frame_only_payload = payload_type()
    cause = failure_type("private cause")
    cause.payload = cause_payload
    failure = failure_type("private failure")
    failure.payload = attached_payload
    references.extend(
        ref(value)
        for value in (
            payload_type,
            failure_type,
            attached_payload,
            cause_payload,
            frame_only_payload,
        )
    )
    raise failure from cause


def _private_malformed_recovery_record(
    references: list[object],
) -> SessionRecordView:
    payload_type = type("PrivateRecoveryPayload", (), {})
    string_type = type("PrivateRecoveryString", (str,), {})
    payload = payload_type()
    kind = string_type(PLAN_KIND)
    kind.payload = payload
    references.extend(ref(value) for value in (payload_type, string_type, payload))
    return replace(_record(), kind=kind)


def _private_invalid_plan(references: list[object]) -> object:
    payload_type = type("PrivatePlanPayload", (), {})
    plan_type = type("PrivatePlan", (), {})
    payload = payload_type()
    candidate = plan_type()
    candidate.payload = payload
    references.extend(
        ref(value) for value in (payload_type, plan_type, payload, candidate)
    )
    return candidate


def _private_plan_with_graph_string(references: list[object]) -> PlanSession:
    payload_type = type("PrivatePlanStringPayload", (), {})
    string_type = type("PrivatePlanString", (str,), {})
    payload = payload_type()
    request_id = string_type(REQUEST)
    request_id.payload = payload
    references.extend(
        ref(value) for value in (payload_type, string_type, payload)
    )
    return PlanSession(request_id, SESSION)


def _raw_task_start_view(
    task_id: object,
    request_id: object,
    session_id: object,
) -> TaskStartView:
    candidate = object.__new__(TaskStartView)
    object.__setattr__(candidate, "task_id", task_id)
    object.__setattr__(candidate, "request_id", request_id)
    object.__setattr__(candidate, "session_id", session_id)
    return candidate


# Plan again is the start path that publishes a provisional adapter task.
_PLAN_AGAIN_SOURCE_COMMAND = "6" * 32
_PLAN_AGAIN_TASK = "task-" + "b" * 32


def _plan_again_registry(service: _Service) -> tuple[TaskRegistry, TaskStartView]:
    registry, _ = _registry(service)
    return registry, _start(registry, _PLAN_AGAIN_SOURCE_COMMAND)


def _plan_again(
    registry: TaskRegistry,
    source: TaskStartView,
    command_id: str = "4" * 32,
) -> TaskStartView:
    return registry.start_plan_again(
        source.task_id,
        source_mount=None,
        target_mount=None,
        command_id=command_id,
        wire_intent=("plan-again", source.task_id, None, None),
    )


def _plan_again_outcome(
    task_id: str = _PLAN_AGAIN_TASK,
    session_id: str = SESSION,
) -> TaskStartOutcome:
    """Return a fresh Plan-again start as the application does."""

    return TaskStartOutcome(
        TaskStartView(task_id, REQUEST, session_id),
        _setup_snapshot("source", "target", SETUP_OPTIONS),
    )


def _assert_source_transition_reset(
    registry: TaskRegistry,
    source: TaskStartView,
) -> None:
    task = registry._tasks[source.task_id]
    with task.condition:
        assert task.transition is False


def test_task_shell_create_list_replay_and_exact_close() -> None:
    service = _Service()
    registry = _make_registry(service)
    command_id = "4" * 32

    created = registry.create_task_shell(command_id)
    replay = registry.create_task_shell(command_id)
    retained = registry.list_tasks()

    assert replay == created
    assert retained.tasks[0].task_id == created.task_id
    assert retained.tasks[0].session_id is None
    assert retained.tasks[0].session_state is None
    assert retained.tasks[0].session_released is False
    assert registry.request_task_close(created.task_id, None) == TaskCloseRequestView(
        created.task_id,
        None,
        "closed",
    )
    assert registry.request_task_close(created.task_id, None) == TaskCloseRequestView(
        created.task_id,
        None,
        "closed",
    )
    assert registry.list_tasks().tasks == ()
    assert service.lifecycle_calls == [("close_task_shell", created.task_id)]


def test_task_shell_is_not_listed_before_adapter_publication() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.delivered = Event()
            self.release = Event()

        def create_task_shell(self, command_id, delivery_factory):
            task_id = f"task-{self._task_token()}"
            delivery_factory(task_id)
            self.delivered.set()
            assert self.release.wait(2)
            return TaskShellView(task_id)

    service = Service()
    registry = _make_registry(service)
    results = []
    worker = Thread(
        target=lambda: results.append(registry.create_task_shell("4" * 32))
    )
    worker.start()
    assert service.delivered.wait(2)

    assert registry.list_tasks().tasks == ()
    service.release.set()
    worker.join(2)

    assert not worker.is_alive()
    assert registry.list_tasks().tasks[0].task_id == results[0].task_id


def test_shell_and_session_closes_share_one_bounded_receipt_population() -> None:
    tokens = iter(f"{value:032x}" for value in range(1, 51))
    service = _Service(task_token=lambda: next(tokens))
    registry = _make_registry(service)
    closed = []
    for value in range(49):
        task = registry.create_task_shell(f"{value + 100:032x}")
        closed.append(task.task_id)
        registry.request_task_close(task.task_id, None)

    assert len(registry._close_receipts) == drain_module._CLOSE_RECEIPT_CAPACITY
    with pytest.raises(TaskUnavailableError):
        registry.request_task_close(closed[0], None)
    assert registry.request_task_close(closed[-1], None).disposition == "closed"


def test_busy_task_close_requests_cancel_and_retains_task() -> None:
    service = _Service()
    registry = _make_registry(service)
    started = _start(
        registry,
        "5" * 32,
        source=r"C:\source",
        target=r"D:\target",
    )

    result = registry.request_task_close(started.task_id, started.session_id)

    assert result == TaskCloseRequestView(
        started.task_id,
        started.session_id,
        "pending",
    )
    summary = registry.list_tasks().tasks[0]
    assert summary.task_id == started.task_id
    assert summary.session_id == started.session_id
    assert summary.session_state == "active"
    assert summary.session_released is False
    assert service.lifecycle_calls == [
        ("cancel_task_session", started.task_id, started.session_id)
    ]


def test_repeated_busy_task_close_is_pending_without_duplicate_cancel_event(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = Event()
    release = Event()
    canceling_delivery_entered = Event()
    release_canceling_delivery = Event()
    canceling_offered = Event()

    original_offer = drain_module._TaskState._offer

    def observe_canceling_offer(self, generation, update):
        if (
            type(update) is SessionEventView
            and update.body_type == "StateChanged"
            and update.body == {"state": "canceling"}
        ):
            canceling_delivery_entered.set()
            assert release_canceling_delivery.wait(1)
            original_offer(self, generation, update)
            canceling_offered.set()
            return
        original_offer(self, generation, update)

    monkeypatch.setattr(
        drain_module._TaskState,
        "_offer",
        observe_canceling_offer,
    )

    class Invocation:
        def run(self, context):
            entered.set()
            assert release.wait(2)
            context.checkpoint()
            return OperationResult(SessionState.COMPLETED)

        def snapshot(self) -> object:
            return "busy"

    dispatcher = Dispatcher(
        {
            PLAN_KIND: WorkflowRegistration(
                lambda _request: PreparedSession("busy"),
                lambda _checkpoint: Invocation(),
            )
        }
    )
    monkeypatch.setattr(service_module, "_dispatcher", lambda _runtime: dispatcher)
    service = NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db")
    registry = _make_registry(service, drain_wait=0.1)
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()

    try:
        started = _start(
            registry,
            "5" * 32,
            source=str(source),
            target=str(target),
            options=registry.read_setup_options(),
        )
        assert entered.wait(1)
        registry.drain(
            started.task_id,
            started.session_id,
            "6" * 32,
            replay_from=None,
        )

        first = registry.request_task_close(started.task_id, started.session_id)
        assert canceling_delivery_entered.wait(1)
        before_delivery = registry.drain(
            started.task_id,
            started.session_id,
            "7" * 32,
            replay_from=None,
        )
        assert not any(
            type(update) is TaskEventUpdateView
            and update.event.body_type == "StateChanged"
            and update.event.body == {"state": "canceling"}
            for update in before_delivery.updates
        )
        assert dispatcher.get(SessionId(started.session_id)).state is SessionState.CANCELING

        release_canceling_delivery.set()
        assert canceling_offered.wait(1)
        canceled = registry.drain(
            started.task_id,
            started.session_id,
            "8" * 32,
            replay_from=None,
        )
        second = registry.request_task_close(started.task_id, started.session_id)
        repeated = registry.drain(
            started.task_id,
            started.session_id,
            "9" * 32,
            replay_from=None,
        )

        assert first.disposition == second.disposition == "pending"
        assert dispatcher.get(SessionId(started.session_id)).state is SessionState.CANCELING
        assert [
            update.event.body
            for update in canceled.updates
            if type(update) is TaskEventUpdateView
            and update.event.body_type == "StateChanged"
            and update.event.body == {"state": "canceling"}
        ] == [{"state": "canceling"}]
        assert repeated.updates == ()
        assert registry.list_tasks().tasks[0].task_id == started.task_id
    finally:
        release_canceling_delivery.set()
        release.set()
        registry.begin_close()
        service.close(timeout=2)


def test_task_response_codec_binding_is_exact_idempotent_and_conflict_safe() -> None:
    class Admit:
        def __call__(self, *args, **kwargs):
            return _admit_task_drain_response_prefix(*args, **kwargs)

        def __eq__(self, other: object) -> bool:
            del other
            raise AssertionError("codec binding invoked collaborator equality")

    registry = TaskRegistry(_Service())
    admit = Admit()
    response_codec = drain_module._TaskDrainResponseCodec(
        BridgeResponseTooLargeError,
        admit,
        _peek_task_drain_response,
        _consume_task_drain_response,
    )
    registry.bind_response_codec(response_codec)
    registry.bind_response_codec(
        drain_module._TaskDrainResponseCodec(
            BridgeResponseTooLargeError,
            admit,
            _peek_task_drain_response,
            _consume_task_drain_response,
        )
    )

    with pytest.raises(TypeError, match="codec must be exact"):
        registry.bind_response_codec(object())  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="already bound"):
        registry.bind_response_codec(
            drain_module._TaskDrainResponseCodec(
                BridgeResponseTooLargeError,
                Admit(),
                _peek_task_drain_response,
                _consume_task_drain_response,
            )
        )
    assert registry._response_codec is response_codec


@pytest.mark.parametrize("operation", ("drain", "drain_for_bridge"))
def test_task_drain_fails_closed_before_response_codec_binding(
    operation: str,
) -> None:
    registry = TaskRegistry(_Service())

    with pytest.raises(RuntimeError, match="response codec is not bound"):
        getattr(registry, operation)(
            "task-" + "1" * 32,
            SESSION,
            DRAIN,
            replay_from=None,
        )


def test_maximum_reliable_head_drains_alone_below_the_bridge_response_wall() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    value = maximum_reliable_envelope()
    event = SessionEventView(
        SESSION,
        2,
        str(value["at"]),
        CORE_EVENT_SCHEMA_VERSION,
        str(value["body_type"]),
        value["body"],  # type: ignore[arg-type]
    )
    service.sink(event)

    drained = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=None,
    )
    response = {
        "schema_version": BRIDGE_SCHEMA_VERSION,
        "request_id": "6" * 32,
        "ok": True,
        "result": dispatch_result(drained)["result"],
    }
    encoded = json.dumps(
        response,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    assert len(drained.updates) == 1
    assert drained.updates[0].event == event  # type: ignore[union-attr]
    assert len(encoded) < 8_388_608
    registry.begin_close()


def test_drain_keeps_an_oversized_reliable_tail_for_the_next_response() -> None:
    registry, service = _registry()
    start = _start(registry)
    initial = registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    value = maximum_reliable_envelope()
    for sequence in range(2, 10):
        service.sink(SessionEventView(
            SESSION,
            sequence,
            str(value["at"]),
            CORE_EVENT_SCHEMA_VERSION,
            str(value["body_type"]),
            dict(value["body"]),  # type: ignore[arg-type]
        ))

    first = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=None,
    )
    second = registry.drain(
        start.task_id,
        SESSION,
        "6" * 32,
        replay_from=None,
    )
    updates = (*first.updates, *second.updates)

    assert 0 < len(first.updates) < 8
    assert all(update.update_type == "event" for update in updates)
    assert first.snapshot["revision"] == initial.snapshot["revision"] + len(first.updates)
    assert second.snapshot["revision"] == initial.snapshot["revision"] + len(updates)
    assert "item_outcomes" not in first.snapshot
    assert "item_outcomes" not in second.snapshot
    assert [
        update.event.sequence  # type: ignore[union-attr]
        for update in updates
    ] == list(range(2, 10))
    registry.begin_close()


def test_drain_response_prefix_owns_each_source_before_advancing(monkeypatch) -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    first = _event(2)
    second = _event(3)
    service.sink(first)
    service.sink(second)
    original = drain_module._tag_update
    tagged = []

    def hostile_tag(update):
        if tagged:
            object.__setattr__(tagged[0], "body_type", "Gap")
        tagged.append(update)
        return original(update)

    monkeypatch.setattr(drain_module, "_tag_update", hostile_tag)
    admitted = registry.drain(start.task_id, SESSION, "5" * 32, replay_from=None)

    assert [update.event.body_type for update in admitted.updates] == [
        "StateChanged",
        "StateChanged",
    ]
    assert len(tagged) == 2 and tagged[0].body_type == "Gap"
    assert admitted.snapshot["revision"] == 3
    assert admitted.snapshot["gap_first_missed_seq"] is None
    registry.begin_close()


def test_progress_rate_uses_sink_time_after_coalescing_and_failed_capture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _ManualClock()
    registry, service = _registry(clock=clock, progress_linger=1.0)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    clock.advance_to(1.0)
    service.sink(_execution_event(SESSION, 2, Progress("execute", 0, 2, 0, 100, None)))
    clock.advance_to(2.0)
    registry.drain(start.task_id, SESSION, "5" * 32, replay_from=None)

    clock.advance_to(3.0)
    service.sink(_execution_event(SESSION, 3, Progress("execute", 0, 2, 20, 100, None)))
    clock.advance_to(4.0)
    service.sink(_execution_event(SESSION, 4, Progress("execute", 0, 2, 30, 100, None)))
    task = registry._tasks[start.task_id]
    assert task.progress_available_at == 3.0
    assert task.progress_sample_at == 4.0
    assert [update.sequence for update in task.queue] == [4]

    clock.advance_to(100.0)
    before = task.presentation_state
    queued = tuple(task.queue)
    with monkeypatch.context() as patch:
        patch.setattr("namisync.interfaces.web.bridge.MAX_BRIDGE_RESPONSE_JSON_BYTES", 100)
        with pytest.raises(RuntimeError, match="response ceiling"):
            registry.drain_for_bridge(start.task_id, SESSION, "6" * 32, replay_from=None)
    assert task.progress_sample_at == 4.0
    assert task.presentation_state is before
    assert tuple(task.queue) == queued

    clock.advance_to(200.0)
    drained = registry.drain(start.task_id, SESSION, "7" * 32, replay_from=None)
    assert [update.event.sequence for update in drained.updates] == [4]
    assert drained.snapshot["revision"] == before.revision + 1
    assert drained.snapshot["presentation"]["throughput_bytes_per_second"] == pytest.approx(10.0)
    assert task.progress_sample_at is None
    registry.begin_close()


def test_progress_sample_survives_a_byte_excluded_tail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = _ManualClock()
    registry, service = _registry(clock=clock, progress_linger=1.0)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    clock.advance_to(1.0)
    service.sink(_execution_event(SESSION, 2, Progress("execute", 0, 2, 0, 100, None)))
    clock.advance_to(2.0)
    registry.drain(start.task_id, SESSION, "5" * 32, replay_from=None)

    reliable = _event(3)
    service.sink(reliable)
    clock.advance_to(3.0)
    service.sink(_execution_event(SESSION, 4, Progress("execute", 0, 2, 20, 100, None)))
    task = registry._tasks[start.task_id]
    first_only = TaskDrainView(
        start.task_id, SESSION, "6" * 32,
        (TaskEventUpdateView("event", reliable),),
        task.presentation_state.advance(TaskEventUpdateView("event", reliable), None).snapshot(),
    )
    first_bytes = len(json.dumps({
        "schema_version": BRIDGE_SCHEMA_VERSION,
        "request_id": "0" * 32,
        "ok": True,
        "result": dispatch_result(first_only)["result"],
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    clock.advance_to(100.0)
    with monkeypatch.context() as patch:
        patch.setattr(
            "namisync.interfaces.web.bridge.MAX_BRIDGE_RESPONSE_JSON_BYTES",
            first_bytes,
        )
        partial = registry.drain(start.task_id, SESSION, "6" * 32, replay_from=None)
    assert [update.event.sequence for update in partial.updates] == [3]
    assert [update.sequence for update in task.queue] == [4]
    assert task.progress_sample_at == 3.0

    clock.advance_to(200.0)
    service.sink(_execution_event(
        SESSION, 5, ItemOutcome("operation-" + "a" * 32, "copy", "file.bin", Outcome.SUCCEEDED),
    ))
    tail = registry.drain(start.task_id, SESSION, "7" * 32, replay_from=None)
    assert [update.event.sequence for update in tail.updates] == [4, 5]
    # A reliable successor wakes the progress-only tail without changing its sample.
    assert task.presentation_state.sample_at == 3.0
    registry.begin_close()


def test_inconsistent_progress_does_not_block_terminal_delivery(
    caplog: pytest.LogCaptureFixture,
) -> None:
    registry, service = _registry(progress_linger=0.001)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    service.sink(_execution_event(SESSION, 2, Progress("execute", 0, 2, 20, 100, None)))
    registry.drain(start.task_id, SESSION, "5" * 32, replay_from=None)

    service.sink(_execution_event(SESSION, 3, Progress("execute", 0, 2, 10, 100, None)))
    service.sink(_event(4, "Terminal"))
    service.sink(_record())
    drained = registry.drain(start.task_id, SESSION, "6" * 32, replay_from=None)
    assert [update.update_type for update in drained.updates] == [
        "event", "event", "record",
    ]
    assert drained.snapshot["progress_inconsistent"] is True
    assert drained.snapshot["session_state"] == "completed"
    assert drained.snapshot["terminal_result"] is not None
    assert registry._tasks[start.task_id].delivered_terminal_record is not None
    assert [record.message for record in caplog.records if "progress presentation" in record.message] == [
        "task progress presentation became inconsistent",
    ]
    registry.release_terminal_session(start.task_id, SESSION)
    registry.begin_close()


def test_drain_uses_one_stable_source_population_during_reentrant_capture() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    first = _event(2)
    service.sink(first)
    service.sink(_event(3))
    conflicts = []

    class ReentrantBody(dict):
        armed = True

        def items(self):
            if self.armed:
                self.armed = False
                try:
                    service.sink(_event(4))
                except ObservationConflictError as error:
                    conflicts.append(error)
            return super().items()

    object.__setattr__(first, "body", ReentrantBody(first.body))

    current = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=None,
    )
    service.sink(_event(4))
    successor = registry.drain(
        start.task_id,
        SESSION,
        "6" * 32,
        replay_from=None,
    )

    assert [
        update.event.sequence  # type: ignore[union-attr]
        for update in current.updates
    ] == [2, 3]
    assert [
        update.event.sequence  # type: ignore[union-attr]
        for update in successor.updates
    ] == [4]
    assert len(conflicts) == 1
    assert type(conflicts[0]) is ObservationConflictError
    registry.begin_close()


def test_full_drain_refuses_reentrant_reliable_offer_without_waiting() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    first = _event(2)
    service.sink(first)
    for sequence in range(3, 66):
        service.sink(_event(sequence))
    conflicts = []

    class ReentrantBody(dict):
        armed = True

        def items(self):
            if self.armed:
                self.armed = False
                try:
                    service.sink(_event(66))
                except ObservationConflictError as error:
                    conflicts.append(error)
            return super().items()

    object.__setattr__(first, "body", ReentrantBody(first.body))

    current = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=None,
    )
    service.sink(_event(66))
    successor = registry.drain(
        start.task_id,
        SESSION,
        "6" * 32,
        replay_from=None,
    )

    assert len(current.updates) == 64
    assert [
        update.event.sequence  # type: ignore[union-attr]
        for update in successor.updates
    ] == [66]
    assert len(conflicts) == 1
    assert type(conflicts[0]) is ObservationConflictError
    registry.begin_close()


def test_drain_refuses_reentrant_drain_without_superseding_capture() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    first = _event(2)
    service.sink(first)
    service.sink(_event(3))
    conflicts = []

    class ReentrantBody(dict):
        armed = True

        def items(self):
            if self.armed:
                self.armed = False
                try:
                    registry.drain(
                        start.task_id,
                        SESSION,
                        "7" * 32,
                        replay_from=None,
                    )
                except ObservationConflictError as error:
                    conflicts.append(error)
            return super().items()

    object.__setattr__(first, "body", ReentrantBody(first.body))

    current = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=None,
    )
    service.sink(_event(4))
    successor = registry.drain(
        start.task_id,
        SESSION,
        "6" * 32,
        replay_from=None,
    )

    assert [
        update.event.sequence  # type: ignore[union-attr]
        for update in current.updates
    ] == [2, 3]
    assert [
        update.event.sequence  # type: ignore[union-attr]
        for update in successor.updates
    ] == [4]
    assert len(conflicts) == 1
    assert type(conflicts[0]) is ObservationConflictError
    registry.begin_close()


def _envelope_item_id(run_index: int, tick: int, item_index: int) -> str:
    return f"{run_index * 1_000 + tick * 10 + item_index + 1:032x}"


@dataclass
class _IntegratedRun:
    entered: Event
    release: Event
    progress_count: int = 0
    reliable_count: int = 0
    flood_done: Event | None = None
    finish: Event | None = None


@dataclass
class _IntegratedInvocation:
    name: str
    run_state: _IntegratedRun

    def run(self, context):
        state = self.run_state
        state.entered.set()
        assert state.release.wait(2)
        for index in range(state.progress_count):
            context.emit(
                Progress(
                    "execute",
                    items_done=index + 1,
                    items_total=state.progress_count,
                    bytes_done=index + 1,
                    bytes_total=state.progress_count,
                    current_path=f"{self.name}-progress-{index}",
                )
            )
        for index in range(state.reliable_count):
            context.emit(
                ItemOutcome(
                    item_id=f"{index + 1:032x}",
                    kind="copy",
                    path=f"{self.name}-{index}.txt",
                    outcome=Outcome.SUCCEEDED,
                )
            )
        if state.flood_done is not None:
            state.flood_done.set()
        if state.finish is not None:
            assert state.finish.wait(2)
        return OperationResult(SessionState.COMPLETED)

    def snapshot(self) -> object:
        return self.name


@dataclass
class _EnvelopeRun:
    name: str
    index: int
    tick_releases: tuple[Event, ...]
    tick_emitted: tuple[Event, ...]
    abort: Event
    entered: Event
    progress_emitted: int = 0
    reliable_emitted: int = 0


@dataclass
class _EnvelopeInvocation:
    run_state: _EnvelopeRun

    def run(self, context):
        state = self.run_state
        state.entered.set()
        reliable_pattern = (3, 3, 2, 2)
        for tick in range(60):
            state.tick_releases[tick].wait()
            if state.abort.is_set():
                return OperationResult(SessionState.CANCELED, canceled=True)
            for offset in range(25):
                completed = tick * 25 + offset + 1
                context.emit(
                    Progress(
                        "execute",
                        items_done=completed,
                        items_total=1_500,
                        bytes_done=completed,
                        bytes_total=1_500,
                        current_path=f"{state.name}-progress-{completed}",
                    )
                )
                state.progress_emitted += 1
            reliable_count = reliable_pattern[(state.index + tick) % 4]
            for item_index in range(reliable_count):
                context.emit(
                    ItemOutcome(
                        item_id=_envelope_item_id(
                            state.index,
                            tick,
                            item_index,
                        ),
                        kind="copy",
                        path=f"{state.name}-{tick:02d}-{item_index}.txt",
                        outcome=Outcome.SUCCEEDED,
                    )
                )
                state.reliable_emitted += 1
            state.tick_emitted[tick].set()
        return OperationResult(SessionState.COMPLETED)

    def snapshot(self) -> object:
        return self.run_state.name


def test_failed_application_admission_discards_provisional_delivery_state() -> None:
    class Service(_Service):
        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            sink = delivery_factory(_PLAN_AGAIN_TASK)
            sink(_event(1))
            raise RuntimeError("application admission failed")

    service = Service()
    registry, source = _plan_again_registry(service)

    with pytest.raises(RuntimeError, match="task start failed"):
        _plan_again(registry, source)

    assert service.lifecycle_calls == []
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}


def test_br_g_33_integrated_admission_and_visible_overflow_gap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adopt_entered = Event()
    adopt_release = Event()
    adopted_session_ids = []
    overflow_release = Event()
    overflow_finish = Event()
    overflow_done = Event()
    runs = {
        "overflow": _IntegratedRun(
            Event(),
            overflow_release,
            reliable_count=260,
            flood_done=overflow_done,
            finish=overflow_finish,
        ),
    }

    def prepare_plan(request) -> PreparedSession:
        name = Path(request.source_path).name
        return PreparedSession(name)

    def open_plan(checkpoint: object) -> _IntegratedInvocation:
        name = checkpoint
        return _IntegratedInvocation(name, runs[name])

    dispatcher = Dispatcher(
        {
            PLAN_KIND: WorkflowRegistration(prepare_plan, open_plan),
        }
    )
    monkeypatch.setattr(service_module, "_dispatcher", lambda _runtime: dispatcher)
    service = NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db")
    real_adopt = service._observer.adopt

    def instrumented_adopt(
        session_id,
        sink,
        stream,
        *,
        from_sequence=1,
    ):
        result = real_adopt(
            session_id,
            sink,
            stream,
            from_sequence=from_sequence,
        )
        if not adopt_entered.is_set():
            adopted_session_ids.append(session_id)
            adopt_entered.set()
            assert adopt_release.wait(2)
        return result

    monkeypatch.setattr(service._observer, "adopt", instrumented_adopt)
    registry = _make_registry(service, drain_wait=1.0)
    drain_ids = iter(f"{index:032x}" for index in range(100, 500))

    def roots(name: str) -> tuple[str, str]:
        source = tmp_path / "sources" / name
        target = tmp_path / "targets" / name
        source.mkdir(parents=True)
        target.mkdir(parents=True)
        return str(source), str(target)

    try:
        assert dispatcher._replay_capacity == 128
        assert dispatcher._subscriber_capacity == 64
        assert drain_module._CAPACITY == 64

        source, target = roots("overflow")
        setup_options = registry.read_setup_options()
        start_results = []
        start_errors = []

        def start_first() -> None:
            try:
                start_results.append(
                    _start(
                        registry,
                        f"{1:032x}",
                        source=source,
                        target=target,
                        options=setup_options,
                    )
                )
            except BaseException as error:
                start_errors.append(error)

        start_thread = Thread(target=start_first)
        start_thread.start()
        assert adopt_entered.wait(1)
        assert start_thread.is_alive()
        with pytest.raises(SessionNotFound):
            dispatcher.get(adopted_session_ids[0])
        assert not runs["overflow"].entered.wait(0.05)
        adopt_release.set()
        start_thread.join(2)
        assert not start_thread.is_alive()
        assert not start_errors
        overflow = start_results[0]
        assert runs["overflow"].entered.wait(1)
        pending = registry.drain(
            overflow.task_id,
            overflow.session_id,
            next(drain_ids),
            replay_from=None,
        )
        pending_events = [
            (update.event.body_type, update.event.body)
            for update in pending.updates
            if update.update_type == "event"
        ]
        assert pending_events[0] == ("StateChanged", {"state": "pending"})
        assert not any(body_type == "Gap" for body_type, _body in pending_events)

        assert dispatcher.get(overflow.session_id).result is None
        overflow_release.set()
        assert overflow_done.wait(2)
        assert dispatcher.get(overflow.session_id).result is None

        accepted_item_ids: set[str] = set()
        ordinary_gap = None
        first_batch = registry.drain(
            overflow.task_id,
            overflow.session_id,
            next(drain_ids),
            replay_from=None,
        )
        # A scheduling lead can surface the Gap as this entire first batch.
        assert first_batch.updates
        for _ in range(4):
            batch = (
                first_batch
                if ordinary_gap is None and _ == 0
                else registry.drain(
                    overflow.task_id,
                    overflow.session_id,
                    next(drain_ids),
                    replay_from=None,
                )
            )
            for update in batch.updates:
                if update.update_type != "event":
                    continue
                if update.event.body_type == "Gap":
                    ordinary_gap = update.event
                    break
                if update.event.body_type == "ItemOutcome":
                    accepted_item_ids.add(update.event.body["item_id"])
            if ordinary_gap is not None:
                break
        assert ordinary_gap is not None
        first_missed = ordinary_gap.body["first_missed_seq"]

        recovery = registry.drain(
            overflow.task_id,
            overflow.session_id,
            next(drain_ids),
            replay_from=first_missed,
        )
        recovered_events = [
            update.event for update in recovery.updates if update.update_type == "event"
        ]
        assert len(recovery.updates) == 64
        assert recovered_events[0].body_type == "Gap"
        assert recovered_events[0].body == {"first_missed_seq": first_missed}
        retained_tail = [
            event for event in recovered_events[1:] if event.body_type == "ItemOutcome"
        ]
        assert retained_tail
        assert retained_tail[0].sequence > first_missed
        accepted_item_ids.update(event.body["item_id"] for event in retained_tail)
        emitted_item_ids = {f"{index + 1:032x}" for index in range(260)}
        assert emitted_item_ids - accepted_item_ids

        overflow_finish.set()
        _wait_terminal(dispatcher, overflow.session_id)
        terminal_updates = _drain_until_record(
            registry,
            overflow.task_id,
            overflow.session_id,
            drain_ids,
        )
        terminal = next(
            update.record
            for update in terminal_updates
            if update.update_type == "record"
        )
        assert terminal.state == "completed"
        assert terminal.result is not None
        full_result = dispatcher.get(overflow.session_id).result
        assert full_result is not None
        assert len(full_result.items) == 260
        assert any(
            update.update_type == "event" and update.event.body_type == "Terminal"
            for update in terminal_updates
        )
    finally:
        adopt_release.set()
        overflow_release.set()
        overflow_finish.set()
        registry.begin_close()
        service.close(timeout=2)


def test_sh_g_8_br_g_42_normal_event_envelope_is_bounded_and_lossless(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tick_releases = tuple(Event() for _ in range(60))
    abort = Event()
    runs = {
        f"envelope-{index}": _EnvelopeRun(
            f"envelope-{index}",
            index,
            tick_releases,
            tuple(Event() for _ in range(60)),
            abort,
            Event(),
        )
        for index in range(4)
    }

    def prepare_plan(request) -> PreparedSession:
        name = Path(request.source_path).name
        return PreparedSession(name)

    def open_plan(checkpoint: object) -> _EnvelopeInvocation:
        return _EnvelopeInvocation(runs[checkpoint])

    dispatcher = Dispatcher(
        {PLAN_KIND: WorkflowRegistration(prepare_plan, open_plan)}
    )
    monkeypatch.setattr(service_module, "_dispatcher", lambda _runtime: dispatcher)
    service = NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db")
    real_adopt = service._observer.adopt
    adopted_session_ids = []
    observed_adapter_queue_lengths = []
    observed_dispatcher_queue_lengths = []

    class _ObservedAdapterQueue(deque):
        def __init__(self, values=()):
            super().__init__(values)
            observed_adapter_queue_lengths.append(len(self))

        def append(self, value):
            super().append(value)
            observed_adapter_queue_lengths.append(len(self))

    class _ObservedDispatcherQueue(deque):
        def __init__(self, values=()):
            super().__init__(values)
            observed_dispatcher_queue_lengths.append(len(self))

        def append(self, value):
            super().append(value)
            observed_dispatcher_queue_lengths.append(len(self))

    def observed_adapter_deque(values=()):
        return _ObservedAdapterQueue(values)

    real_event_stream_init = event_bus_module.EventStream.__init__

    def instrumented_event_stream_init(stream, *args, **kwargs):
        real_event_stream_init(stream, *args, **kwargs)
        stream._items = _ObservedDispatcherQueue(stream._items)

    monkeypatch.setattr(drain_module, "deque", observed_adapter_deque)
    monkeypatch.setattr(
        event_bus_module.EventStream,
        "__init__",
        instrumented_event_stream_init,
    )

    def instrumented_adopt(
        session_id,
        sink,
        stream,
        *,
        from_sequence=1,
    ):
        result = real_adopt(
            session_id,
            sink,
            stream,
            from_sequence=from_sequence,
        )
        adopted_session_ids.append(session_id)
        return result

    monkeypatch.setattr(service._observer, "adopt", instrumented_adopt)
    registry = _make_registry(
        service,
        drain_wait=0.1,
        progress_linger=0.001,
    )
    drain_ids = iter(f"{index:032x}" for index in range(100, 2_000))
    starts = []
    delivered_reliable: dict[str, list[str]] = {}
    delivered_progress: dict[str, list[int]] = {}
    terminal_records = {}

    try:
        for index in range(4):
            name = f"envelope-{index}"
            source = tmp_path / "sources" / name
            target = tmp_path / "targets" / name
            source.mkdir(parents=True)
            target.mkdir(parents=True)
            start = _start(
                registry,
                f"{index + 1:032x}",
                source=str(source),
                target=str(target),
                options=registry.read_setup_options(),
            )
            starts.append(start)
            task = registry._tasks[start.task_id]
            with task.condition:
                task.queue = _ObservedAdapterQueue(task.queue)
            delivered_reliable[start.session_id] = []
            delivered_progress[start.session_id] = []
            assert runs[name].entered.wait(1)

        assert set(adopted_session_ids) == {
            start.session_id for start in starts
        }
        assert len(adopted_session_ids) == 4
        assert dispatcher._subscriber_capacity == 64
        assert drain_module._CAPACITY == 64
        assert all(
            dispatcher.get(start.session_id).state is SessionState.RUNNING
            for start in starts
        )
        assert all(
            run.progress_emitted == 0 and run.reliable_emitted == 0
            for run in runs.values()
        )
        assert not any(release.is_set() for release in tick_releases)

        fixture_deadline = monotonic() + 15
        reliable_pattern = (3, 3, 2, 2)
        for tick in range(60):
            tick_releases[tick].set()
            for run in runs.values():
                remaining = fixture_deadline - monotonic()
                assert remaining > 0 and run.tick_emitted[tick].wait(remaining)
            for index, start in enumerate(starts):
                expected_ids = {
                    _envelope_item_id(index, tick, item_index)
                    for item_index in range(
                        reliable_pattern[(index + tick) % 4]
                    )
                }
                seen_this_tick: set[str] = set()
                while seen_this_tick != expected_ids:
                    assert monotonic() < fixture_deadline
                    batch = registry.drain(
                        start.task_id,
                        start.session_id,
                        next(drain_ids),
                        replay_from=None,
                    )
                    for update in batch.updates:
                        if update.update_type == "record":
                            terminal_records[start.session_id] = update.record
                            continue
                        event = update.event
                        assert event.body_type != "Gap"
                        if event.body_type == "ItemOutcome":
                            item_id = event.body["item_id"]
                            delivered_reliable[start.session_id].append(item_id)
                            if item_id in expected_ids:
                                seen_this_tick.add(item_id)
                        elif event.body_type == "Progress":
                            delivered_progress[start.session_id].append(
                                event.body["items_done"]
                            )
                assert seen_this_tick == expected_ids

        for start in starts:
            if start.session_id not in terminal_records:
                updates = _drain_until_record(
                    registry,
                    start.task_id,
                    start.session_id,
                    drain_ids,
                )
                for update in updates:
                    if update.update_type == "record":
                        terminal_records[start.session_id] = update.record
                    elif update.event.body_type == "Progress":
                        delivered_progress[start.session_id].append(
                            update.event.body["items_done"]
                        )
                    elif update.event.body_type == "ItemOutcome":
                        delivered_reliable[start.session_id].append(
                            update.event.body["item_id"]
                        )
                    else:
                        assert update.event.body_type != "Gap"

        assert sum(run.progress_emitted for run in runs.values()) == 6_000
        assert sum(run.reliable_emitted for run in runs.values()) == 600
        assert sum(map(len, delivered_reliable.values())) == 600
        for index, start in enumerate(starts):
            expected = [
                _envelope_item_id(index, tick, item_index)
                for tick in range(60)
                for item_index in range(reliable_pattern[(index + tick) % 4])
            ]
            assert delivered_reliable[start.session_id] == expected
            progress = delivered_progress[start.session_id]
            assert progress
            assert all(
                earlier < later
                for earlier, later in zip(progress, progress[1:], strict=False)
            )
            assert progress[-1] == 1_500
            record = terminal_records[start.session_id]
            assert record.state == "completed"
            assert record.started_at is not None
            assert record.ended_at is not None
            result = record.result
            assert result is not None
            assert result.filesystem == "completed"
            assert result.headline == "success"
            assert result.integrity == "not-run"
            assert result.recording == "ok"
            assert result.audit == "ok"
            assert result.disposition == "ran"
            assert result.canceled is False
            assert result.error is None
            full_result = dispatcher.get(start.session_id).result
            assert full_result is not None
            assert [item.item_id for item in full_result.items] == expected
            assert all(item.outcome is Outcome.SUCCEEDED for item in full_result.items)
        assert set(terminal_records) == {
            start.session_id for start in starts
        }
        assert observed_adapter_queue_lengths
        assert 1 <= max(observed_adapter_queue_lengths) <= 64
        assert observed_dispatcher_queue_lengths
        assert 1 <= max(observed_dispatcher_queue_lengths) <= 64
    finally:
        abort.set()
        for release in tick_releases:
            release.set()
        registry.begin_close()
        service.close(timeout=2)


def test_sh_g_8_observation_attaches_before_start_returns_and_pending_is_drained() -> None:
    registry, service = _registry()
    service.release_start.clear()
    results = []
    thread = Thread(target=lambda: results.append(_start(registry)))
    thread.start()

    assert service.start_entered.wait(1)
    assert service.sink is not None
    service.release_start.set()
    thread.join(1)
    start = results[0]
    drained = registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    assert start.task_id == "task-" + "a" * 32
    assert [item.event.sequence for item in drained.updates] == [1]
    assert all(item.update_type == "event" for item in drained.updates)


def test_start_response_is_singleflight_and_changed_intent_conflicts() -> None:
    registry, service = _registry()
    service.release_start.clear()
    results = []
    errors = []

    def call():
        try:
            results.append(_start(registry))
        except BaseException as error:
            errors.append(error)

    first = Thread(target=call)
    second = Thread(target=call)
    first.start()
    assert service.start_entered.wait(1)
    second.start()
    with pytest.raises(TaskIntentConflictError):
        _start(
            registry,
            source="different",
            options=replace(SETUP_OPTIONS, deletion_policy="additive"),
        )
    service.release_start.set()
    first.join(1)
    second.join(1)

    assert not errors
    assert len(service.start_calls) == 1
    assert results == [results[0], results[0]]


@pytest.mark.parametrize(
    ("failure", "expected_type", "expected_message"),
    (
        (
            ObservationConflictError("private observation"),
            ObservationConflictError,
            "task start observation conflicted",
        ),
        (
            TaskUnavailableError("private availability"),
            TaskUnavailableError,
            "task became unavailable during start",
        ),
        (
            KeyboardInterrupt("private interruption"),
            KeyboardInterrupt,
            "task start was interrupted",
        ),
        (
            SystemExit("private exit"),
            KeyboardInterrupt,
            "task start was interrupted",
        ),
        (
            GeneratorExit("private generator exit"),
            KeyboardInterrupt,
            "task start was interrupted",
        ),
        (
            SessionAdmissionRefused("private C:\\maintenance\\history.db"),
            TaskDatabaseMaintenanceError,
            "database maintenance is in progress",
        ),
        (ValueError("private generic"), RuntimeError, "task start failed"),
    ),
)
def test_failed_start_raises_fresh_closed_failure_category(
    failure: BaseException,
    expected_type: type[BaseException],
    expected_message: str,
) -> None:
    class Service(_Service):
        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            raise failure

    registry, source = _plan_again_registry(Service())

    with pytest.raises(expected_type) as raised:
        _plan_again(registry, source)

    assert raised.value is not failure
    assert str(raised.value) == expected_message
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)


_FAILED_START_FLAVOURS = ("setup", "plan-again")


def _failing_start(
    flavour: str,
    candidate: Callable[[str], object],
) -> tuple[TaskRegistry, _Service, Callable[[], TaskStartView], TaskStartView | None]:
    """Start through Setup or Plan again; the application returns ``candidate``."""

    class Service(_Service):
        def start_task_setup_plan(self, task_id, *args, delivery_factory, **kwargs):
            if flavour != "setup":
                return super().start_task_setup_plan(
                    task_id, *args, delivery_factory=delivery_factory, **kwargs
                )
            delivery_factory(task_id)
            return candidate(task_id)

        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            return candidate(_PLAN_AGAIN_TASK)

    service = Service()
    if flavour == "plan-again":
        registry, source = _plan_again_registry(service)
        return registry, service, lambda: _plan_again(registry, source), source
    registry, _ = _registry(service)
    return registry, service, lambda: _start(registry), None


def _assert_failed_start_discarded(
    registry: TaskRegistry,
    service: _Service,
    source: TaskStartView | None,
) -> None:
    assert service.lifecycle_calls == []
    assert registry._provisional == {}
    if source is not None:
        assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}
        assert set(registry._tasks) == {source.task_id}
        _assert_source_transition_reset(registry, source)
        return
    shell_id = service.shells[_shell_command_id("4" * 32)]
    assert registry._start_responses == {}
    assert set(registry._tasks) == {shell_id}
    task = registry._tasks[shell_id]
    with task.condition:
        assert (task.transition, task.start_command_id, task.session_id) == (
            False,
            None,
            None,
        )
        assert not task.queue


@pytest.mark.parametrize("flavour", _FAILED_START_FLAVOURS)
def test_invalid_task_start_view_discards_only_provisional_delivery_state(
    flavour: str,
) -> None:
    graph_references: list[object] = []
    registry, service, start, source = _failing_start(
        flavour,
        lambda _task_id: _private_invalid_plan(graph_references),
    )

    with pytest.raises(RuntimeError) as raised:
        start()

    assert str(raised.value) == "task start failed"
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)
    _assert_failed_start_discarded(registry, service, source)


@pytest.mark.parametrize("flavour", _FAILED_START_FLAVOURS)
def test_exact_task_start_with_graph_string_discards_provisional_state(
    flavour: str,
) -> None:
    graph_references: list[object] = []

    def candidate(task_id: str) -> TaskStartView:
        private = _private_plan_with_graph_string(graph_references)
        return _raw_task_start_view(task_id, private.request_id, private.session_id)

    registry, service, start, source = _failing_start(flavour, candidate)

    with pytest.raises(RuntimeError, match="task start failed") as raised:
        start()

    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)
    _assert_failed_start_discarded(registry, service, source)


def test_event_before_failed_setup_start_does_not_block_retry() -> None:
    stale_sinks = []

    class Service(_Service):
        def start_task_setup_plan(self, task_id, *args, delivery_factory, **kwargs):
            if not stale_sinks:
                sink = delivery_factory(task_id)
                stale_sinks.append(sink)
                sink(replace(_event(1), session_id="e" * 32))
                raise ValueError("private start failure")
            return super().start_task_setup_plan(
                task_id, *args, delivery_factory=delivery_factory, **kwargs
            )

    registry, service = _registry(Service())

    with pytest.raises(RuntimeError, match="task start failed"):
        _start(registry)
    shell_id = service.shells[_shell_command_id("4" * 32)]
    task = registry._tasks[shell_id]
    stale_sinks[0](replace(_event(2), session_id="e" * 32))
    with task.condition:
        assert not task.queue

    retried = _start(registry)

    assert retried == TaskStartView(shell_id, REQUEST, SESSION)
    with task.condition:
        assert task.session_id == SESSION
        assert [update.session_id for update in task.queue] == [SESSION]


@pytest.mark.parametrize(
    ("request_id", "session_id"),
    (("invalid", SESSION), (REQUEST, "invalid")),
)
def test_invalid_task_start_ids_discard_provisional_delivery_state(
    request_id: str,
    session_id: str,
) -> None:
    class Service(_Service):
        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            return _raw_task_start_view(_PLAN_AGAIN_TASK, request_id, session_id)

    service = Service()
    registry, source = _plan_again_registry(service)

    with pytest.raises(RuntimeError, match="task start failed"):
        _plan_again(registry, source)

    assert service.lifecycle_calls == []
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)


def test_concurrent_failed_start_retires_private_exception_graph() -> None:
    graph_references: list[object] = []

    class Service(_Service):
        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            self.start_entered.set()
            assert self.release_start.wait(2)
            _raise_private_failure(graph_references)

    service = Service()
    registry, source = _plan_again_registry(service)
    service.release_start.clear()
    errors: list[BaseException] = []

    def start() -> None:
        try:
            _plan_again(registry, source)
        except BaseException as error:
            errors.append(error)

    first = Thread(target=start)
    second = Thread(target=start)
    first.start()
    assert service.start_entered.wait(1)
    second.start()
    deadline = monotonic() + 1
    participants = 0
    while monotonic() < deadline:
        with registry._condition:
            participants = registry._start_responses["4" * 32].participants
        if participants == 2:
            break
        sleep(0.005)
    assert participants == 2
    service.release_start.set()
    first.join(1)
    second.join(1)

    assert not first.is_alive()
    assert not second.is_alive()
    assert len(errors) == 2
    assert errors[0] is not errors[1]
    assert all(type(error) is RuntimeError for error in errors)
    assert all(str(error) == "task start failed" for error in errors)
    assert all(error.__cause__ is None for error in errors)
    assert all(error.__context__ is None for error in errors)
    assert all(reference() is None for reference in graph_references[2:])
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)


def test_br_g_33_recovered_progress_bypasses_progress_linger() -> None:
    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            self.reobserve_calls.append((session_id, sink, from_sequence))
            sink(_event(from_sequence, "Progress"))
            return self.reobserve_result

    clock = _ManualClock()
    service = Service()
    registry, _ = _registry(
        service,
        clock=clock,
        drain_wait=25.0,
        progress_linger=10.0,
    )
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    recovered = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=2,
    )

    assert service.reobserve_calls[0][2] == 2
    assert [update.event.sequence for update in recovered.updates] == [2]


def test_br_g_33_progress_coalescing_keeps_numeric_holes_without_recovery() -> None:
    with _progress_wait() as waiting:
        waiting.service.sink(_event(4, "Progress"))
        waiting.service.sink(_event(5))
        result = waiting.finish()

        assert [update.event.sequence for update in result.updates] == [4, 5]
        assert all(
            update.event.body_type != "Gap" for update in result.updates
        )
        assert waiting.service.reobserve_calls == []


def test_br_g_33_progress_coalesces_and_reliable_never_drops_or_reorders() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    for sequence in range(2, 1002):
        service.sink(_event(sequence, "Progress"))
    service.sink(_event(1002, "StateChanged"))
    drained = registry.drain(start.task_id, SESSION, "5" * 32, replay_from=None)

    assert [(item.event.sequence, item.event.body_type) for item in drained.updates] == [
        (1001, "Progress"),
        (1002, "StateChanged"),
    ]
    assert service.reobserve_calls == []


def test_br_g_33_progress_yields_to_a_full_reliable_queue() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    for sequence in range(2, 66):
        service.sink(_event(sequence))

    service.sink(_event(66, "Progress"))
    drained = registry.drain(start.task_id, SESSION, "5" * 32, replay_from=None)

    assert len(drained.updates) == 64
    assert all(item.event.body_type != "Progress" for item in drained.updates)


def test_br_g_33_reliable_capacity_blocks_until_drain_and_close_wakes() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    for sequence in range(2, 66):
        service.sink(_event(sequence))
    offered = Event()

    def offer() -> None:
        service.sink(_event(66))
        offered.set()

    producer = Thread(target=offer)
    producer.start()
    assert not offered.wait(0.05)
    first = registry.drain(start.task_id, SESSION, "5" * 32, replay_from=None)
    assert offered.wait(1)
    producer.join(1)
    second = registry.drain(start.task_id, SESSION, "6" * 32, replay_from=None)

    assert [item.event.sequence for item in first.updates] == list(range(2, 66))
    assert [item.event.sequence for item in second.updates] == [66]

    for sequence in range(67, 131):
        service.sink(_event(sequence))
    blocked = Event()
    closer_producer = Thread(
        target=lambda: (service.sink(_event(131)), blocked.set())
    )
    closer_producer.start()
    assert not blocked.wait(0.05)
    registry.begin_close()
    assert blocked.wait(1)
    closer_producer.join(1)


def test_br_g_33_superseding_drain_consumes_nothing_and_busy_waits_for_release() -> None:
    with _progress_wait(drain_wait=1.0) as waiting:
        with pytest.raises(DrainBusyError):
            waiting.registry.drain(
                waiting.task_id,
                SESSION,
                "6" * 32,
                replay_from=None,
            )
        superseded = waiting.finish()
        waiting.clock.advance_to(10.0)
        after = waiting.registry.drain(
            waiting.task_id,
            SESSION,
            "7" * 32,
            replay_from=None,
        )

        assert superseded.updates == ()
        assert [item.event.sequence for item in after.updates] == [2]


def test_br_g_33_competing_recovery_cannot_reobserve_before_busy_refusal() -> None:
    with _progress_wait(drain_wait=1.0) as waiting:
        with pytest.raises(DrainBusyError):
            waiting.registry.drain(
                waiting.task_id,
                SESSION,
                "6" * 32,
                replay_from=2,
            )

        assert waiting.finish().updates == ()
        assert waiting.service.reobserve_calls == []


def test_br_g_33_recovery_clears_uncertain_queue_and_calls_facade_outside_lock() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    service.sink(_event(2))
    service.release_reobserve.clear()
    results = []
    recovery = Thread(
        target=lambda: results.append(
            registry.drain(
                start.task_id,
                SESSION,
                "5" * 32,
                replay_from=2,
            )
        )
    )
    recovery.start()
    assert service.reobserve_entered.wait(1)
    acquired = registry._tasks[start.task_id].condition.acquire(timeout=0.2)
    assert acquired
    registry._tasks[start.task_id].condition.release()
    service.release_reobserve.set()
    recovery.join(1)

    assert service.reobserve_calls[0][2] == 2
    assert results[0].updates == ()


def test_br_g_33_terminal_recovery_enqueues_record_and_stops_at_truth() -> None:
    registry, service = _registry()
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    terminal = _record()
    service.reobserve_result = terminal

    drained = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=2,
    )

    assert len(drained.updates) == 1
    assert drained.updates[0].update_type == "record"
    assert drained.updates[0].record == terminal


def test_br_g_33_gap_retained_tail_and_terminal_record_remain_ordered() -> None:
    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            self.reobserve_calls.append((session_id, sink, from_sequence))
            sink(
                SessionEventView(
                    session_id,
                    2,
                    "2026-01-01T00:00:00+00:00",
                    CORE_EVENT_SCHEMA_VERSION,
                    "Gap",
                    {"first_missed_seq": 2},
                )
            )
            sink(
                SessionEventView(
                    session_id,
                    4,
                    "2026-01-01T00:00:00+00:00",
                    CORE_EVENT_SCHEMA_VERSION,
                    "StateChanged",
                    {"state": "running"},
                )
            )
            return self.reobserve_result

    service = Service()
    terminal = _record()
    service.reobserve_result = terminal
    registry, _ = _registry(service)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    drained = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=2,
    )

    assert [update.update_type for update in drained.updates] == [
        "event",
        "event",
        "record",
    ]
    assert [
        update.event.body_type for update in drained.updates[:2]
    ] == ["Gap", "StateChanged"]
    assert drained.updates[0].event.body == {"first_missed_seq": 2}
    assert drained.updates[2].record == terminal


def test_br_g_33_terminal_recovery_never_exceeds_the_queue_or_batch_cap() -> None:
    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            self.reobserve_calls.append((session_id, sink, from_sequence))
            for sequence in range(2, 66):
                sink(_event(sequence))
            return _record()

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    replay = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=2,
    )
    before_terminal = monotonic()
    terminal = registry.drain(
        start.task_id,
        SESSION,
        "6" * 32,
        replay_from=None,
    )
    terminal_elapsed = monotonic() - before_terminal

    assert len(replay.updates) == 64
    assert all(update.update_type == "event" for update in replay.updates)
    assert len(terminal.updates) == 1
    assert terminal.updates[0].update_type == "record"
    assert terminal_elapsed < 0.1


def test_br_g_33_synchronous_recovery_cannot_deadlock_at_reliable_capacity() -> None:
    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            del session_id, from_sequence
            for sequence in range(2, 67):
                sink(_event(sequence))
            return _record(terminal=False)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    with pytest.raises(ObservationConflictError) as raised:
        registry.drain(
            start.task_id,
            SESSION,
            "5" * 32,
            replay_from=2,
        )

    assert str(raised.value) == "task observation recovery conflicted"
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None

    assert not registry._tasks[start.task_id].queue
    assert registry._tasks[start.task_id].terminal_record is None


@pytest.mark.parametrize(
    ("exception_base", "expected_type", "expected_message"),
    (
        (Exception, RuntimeError, "task observation recovery failed"),
        (
            ObservationConflictError,
            ObservationConflictError,
            "task observation recovery conflicted",
        ),
        (
            TaskUnavailableError,
            TaskUnavailableError,
            "task became unavailable during observation recovery",
        ),
        (
            KeyboardInterrupt,
            KeyboardInterrupt,
            "task observation recovery was interrupted",
        ),
        (
            SystemExit,
            KeyboardInterrupt,
            "task observation recovery was interrupted",
        ),
        (
            GeneratorExit,
            KeyboardInterrupt,
            "task observation recovery was interrupted",
        ),
    ),
    ids=(
        "exception",
        "observation-conflict",
        "task-unavailable",
        "keyboard-interrupt",
        "system-exit",
        "generator-exit",
    ),
)
def test_br_g_33_failed_recovery_retires_private_graph_and_invalidates_callbacks(
    exception_base: type[BaseException],
    expected_type: type[BaseException],
    expected_message: str,
) -> None:
    graph_references: list[object] = []

    class Service(_Service):
        recovery_sink = None

        def reobserve(self, session_id, sink, from_sequence):
            del session_id, from_sequence
            self.recovery_sink = sink
            _raise_private_failure(
                graph_references,
                exception_base=exception_base,
                hostile_text=True,
            )

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    with pytest.raises(expected_type) as raised:
        registry.drain(
            start.task_id,
            SESSION,
            "5" * 32,
            replay_from=2,
        )
    assert str(raised.value) == expected_message
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    service.recovery_sink(_event(2))

    assert not registry._tasks[start.task_id].queue
    task = registry._tasks[start.task_id]
    assert not task.transition
    assert task.active_drain is None
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)


def test_br_g_33_task_session_mismatch_and_concurrent_recovery_are_named() -> None:
    registry, service = _registry()
    start = _start(registry)
    with pytest.raises(TaskUnavailableError):
        registry.drain(start.task_id, "9" * 32, DRAIN, replay_from=None)

    service.release_reobserve.clear()
    errors = []
    first = Thread(
        target=lambda: registry.drain(
            start.task_id,
            SESSION,
            "5" * 32,
            replay_from=2,
        )
    )
    first.start()
    assert service.reobserve_entered.wait(1)
    with pytest.raises(ObservationConflictError):
        registry.drain(
            start.task_id,
            SESSION,
            "6" * 32,
            replay_from=2,
        )
    service.release_reobserve.set()
    first.join(1)


def test_br_g_33_shutdown_wakes_blocked_drain_without_domain_cleanup() -> None:
    with _progress_wait(drain_wait=1.0) as waiting:
        waiting.registry.begin_close()
        assert waiting.done.wait(1)
        waiting.thread.join(1)

        assert len(waiting.errors) == 1
        assert isinstance(waiting.errors[0], TaskUnavailableError)
        assert waiting.service.lifecycle_calls == []


def test_br_g_33_close_task_delegates_terminal_fact_and_retires_delivery() -> None:
    registry, service = _registry()
    start = _start(registry)

    _mark_terminal_drained(registry, start)
    delivery = TaskTerminalDelivery(
        replace(_record(), session_id=start.session_id)
    )
    closed = registry.close_task(start.task_id, start.session_id)

    assert closed == TaskCloseView(start.task_id, start.session_id)
    assert service.lifecycle_calls == [
        ("close_task", start.task_id, start.session_id, delivery),
    ]
    assert start.task_id not in registry._tasks
    with pytest.raises(TaskUnavailableError):
        registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)


@pytest.mark.parametrize("notices", (False, True))
def test_supported_long_inventory_paths_cross_production_window_and_detail_bridge(notices):
    import json
    from namisync.core.models import ScanWarning, ScanWarningCode
    from namisync.core.pathing import normalize_relative_path
    from namisync.workflows import build_inventory_projection
    from namisync.workflows.views import inventory_current_detail
    from namisync.interfaces.web.bridge import AdmissionGranted, BridgeDispatcher
    from namisync.interfaces.web.commands import production_command_specs
    from namisync.interfaces.web.readiness import CommandPhase, ReadinessContext

    registry, service, start, original = _inventory_read_registry()
    _, details = service.get_task_inventory_projection(start.task_id, start.request_id)
    prefix = "\\".join(["文" * 250] * 100)
    paths = [prefix + rf"\item-{index:03}.txt" for index in range(256)]
    original_row = original.row_for_id("1")
    rows = tuple(replace(original_row, row_id=str(index + 1), rel_path=path,
        rel_path_key=normalize_relative_path(path)) for index, path in enumerate(paths))
    warnings = tuple(ScanWarning(ScanWarningCode.SCALAR_UNREPRESENTABLE, path, "\x01" * 1024) for path in paths)
    projection = build_inventory_projection(1, () if notices else rows, warnings if notices else ())
    service.get_task_inventory_projection = lambda *_: (projection, details)
    service.detail = inventory_current_detail(rows[0])
    registry.release_terminal_session(start.task_id, start.session_id)
    registry.open_inventory_view(start.task_id)
    commands = production_command_specs(picker=lambda: None, slots=SimpleNamespace(), registry=registry,
        cosmetics=SimpleNamespace(), shell_ready=lambda _: None, readiness_echo=lambda *_: True)
    dispatcher = BridgeDispatcher(document=SimpleNamespace(require_trusted=lambda: None), commands=commands,
        admit=lambda _: AdmissionGranted(ReadinessContext(CommandPhase.OPEN, 0)))

    def dispatch(command, payload):
        return dispatcher.dispatch(json.dumps({"schema_version": 1, "request_id": "a1" * 16,
            "command": command, "payload": {"task_id": start.task_id, "expected_revision": 0, **payload}}))

    response = dispatch("get_inventory_window", {"offset": 0 if notices else 100, "limit": 256})
    assert response["ok"] is True and len(response["result"]["rows"]) == 256
    window_row = response["result"]["rows"][0]
    assert len(window_row["display"].encode("utf-16-le")) // 2 <= 300
    if notices:
        assert set(window_row["warning"]) == {"code", "detail"}
    else:
        assert window_row["display"] == "item-000.txt"
    exact = dispatch("get_inventory_detail", {"node_id": window_row["node_id"]})
    assert exact["ok"] is True and exact["result"]["snapshot"]["path"] == paths[0]
    if notices:
        assert exact["result"]["detail"] is None
        assert exact["result"]["snapshot"]["warning"]["detail"] == warnings[0].detail
        assert service.detail_calls == []
    else:
        assert exact["result"]["detail"]["row"]["path"] == paths[0]
        assert service.detail_calls == [(1, "1")]


def test_terminal_session_release_refuses_before_record_delivery() -> None:
    registry, service = _registry()
    start = _start(registry)

    with pytest.raises(TaskUnavailableError, match="terminal record"):
        registry.release_terminal_session(start.task_id, start.session_id)

    assert service.lifecycle_calls == []
    assert start.task_id in registry._tasks


def test_terminal_session_release_retains_start_response_replay() -> None:
    registry, service = _registry()
    command_id = "4" * 32
    wire_intent = _start_wire_intent()
    start = _start(registry, command_id)
    _mark_terminal_drained(registry, start)

    released = registry.release_terminal_session(
        start.task_id,
        start.session_id,
    )

    assert released == TaskSessionReleaseView(start.task_id, start.session_id)
    assert service.lifecycle_calls == [
        (
            "release_task_session",
            start.task_id,
            start.session_id,
            TaskTerminalDelivery(
                replace(_record(), session_id=start.session_id)
            ),
        ),
    ]
    assert start.task_id in registry._tasks
    assert not registry._tasks[start.task_id].retiring
    assert command_id in registry._start_responses
    assert registry.replay_start(command_id, wire_intent) == start
    with pytest.raises(TaskUnavailableError):
        registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)


def test_bulk_control_routes_to_the_lifecycle_and_refuses_after_close() -> None:
    service = _Service()
    registry = TaskRegistry(service)

    assert registry.control_all_tasks("pause") == service_module.BulkControlView(1, 2, 0, 0, 0)
    assert registry.control_all_tasks("resume") == service_module.BulkControlView(0, 0, 0, 0, 3)
    with pytest.raises(ValueError, match="bulk control action"):
        registry.control_all_tasks("cancel")
    assert service.lifecycle_calls == [
        ("pause_all_task_sessions",), ("resume_all_task_sessions",)
    ]

    registry.begin_close()
    with pytest.raises(TaskUnavailableError):
        registry.control_all_tasks("pause")
    assert len(service.lifecycle_calls) == 2


def test_terminal_session_release_lost_response_replay_is_idempotent() -> None:
    registry, service = _registry()
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    first = registry.release_terminal_session(start.task_id, start.session_id)
    replay = registry.release_terminal_session(start.task_id, start.session_id)
    summary = registry.list_tasks().tasks[0]

    assert first == replay == TaskSessionReleaseView(
        start.task_id,
        start.session_id,
    )
    assert summary.session_state == "completed"
    assert summary.session_released is True
    assert [call[0] for call in service.lifecycle_calls] == [
        "release_task_session",
        "release_task_session",
    ]
    assert service.lifecycle_calls[0][1:] == service.lifecycle_calls[1][1:]


def test_delayed_terminal_release_converges_from_close_receipt() -> None:
    registry, service = _registry()
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    registry.close_task(start.task_id, start.session_id)

    released = registry.release_terminal_session(start.task_id, start.session_id)
    close_replay = registry.request_task_close(start.task_id, start.session_id)

    assert released == TaskSessionReleaseView(start.task_id, start.session_id)
    assert close_replay == TaskCloseRequestView(
        start.task_id,
        start.session_id,
        "closed",
    )
    assert start.task_id not in registry._tasks
    assert [call[0] for call in service.lifecycle_calls] == ["close_task"]


def test_explicit_close_after_terminal_release_delegates_both_operations() -> None:
    registry, service = _registry()
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    registry.release_terminal_session(start.task_id, start.session_id)

    closed = registry.close_task(start.task_id, start.session_id)

    assert closed == TaskCloseView(start.task_id, start.session_id)
    assert [call[0] for call in service.lifecycle_calls] == [
        "release_task_session",
        "close_task",
    ]
    assert start.task_id not in registry._tasks


def test_release_failure_retains_delivery_state_for_high_level_retry() -> None:
    graph_references: list[object] = []

    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.release_attempts = 0

        def release_task_session(self, task_id, session_id, delivery):
            self.release_attempts += 1
            self.lifecycle_calls.append(
                ("release_task_session", task_id, session_id, delivery)
            )
            if self.release_attempts == 1:
                _raise_private_failure(graph_references)
            return TaskSessionReleaseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    with pytest.raises(Exception, match="private failure") as raised:
        registry.release_terminal_session(start.task_id, start.session_id)
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert all(reference() is None for reference in graph_references[3:])
    task = registry._tasks[start.task_id]
    assert task.delivered_terminal_record is not None
    released = registry.release_terminal_session(
        start.task_id,
        start.session_id,
    )

    assert released == TaskSessionReleaseView(start.task_id, start.session_id)
    assert [call[0] for call in service.lifecycle_calls] == [
        "release_task_session",
        "release_task_session",
    ]
    assert start.task_id in registry._tasks
    del raised
    gc.collect()
    assert all(reference() is None for reference in graph_references)


def test_close_failure_retains_delivery_state_for_high_level_retry() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.close_attempts = 0

        def close_task(self, task_id, session_id, delivery, detach):
            self.close_attempts += 1
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            if self.close_attempts == 1:
                raise OSError("injected close failure")
            detach()
            return TaskCloseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    with pytest.raises(OSError, match="close failure"):
        registry.close_task(start.task_id, start.session_id)

    assert start.task_id in registry._tasks
    assert registry.close_task(
        start.task_id,
        start.session_id,
    ) == TaskCloseView(start.task_id, start.session_id)
    assert [call[0] for call in service.lifecycle_calls] == [
        "close_task",
        "close_task",
    ]
    assert start.task_id not in registry._tasks


def test_release_and_close_race_delegates_each_high_level_operation_once() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.release_entered = Event()
            self.allow_release = Event()

        def release_task_session(self, task_id, session_id, delivery):
            self.lifecycle_calls.append(
                ("release_task_session", task_id, session_id, delivery)
            )
            self.release_entered.set()
            assert self.allow_release.wait(2)
            return TaskSessionReleaseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    released = []
    closed = []
    errors = []

    def release() -> None:
        try:
            released.append(
                registry.release_terminal_session(start.task_id, start.session_id)
            )
        except BaseException as error:
            errors.append(error)

    def close() -> None:
        try:
            closed.append(registry.close_task(start.task_id, start.session_id))
        except BaseException as error:
            errors.append(error)

    releasing = Thread(target=release)
    closing = Thread(target=close)
    releasing.start()
    assert service.release_entered.wait(1)
    closing.start()
    service.allow_release.set()
    releasing.join(1)
    closing.join(1)

    assert errors == []
    assert released == [TaskSessionReleaseView(start.task_id, start.session_id)]
    assert closed == [TaskCloseView(start.task_id, start.session_id)]
    assert sorted(call[0] for call in service.lifecycle_calls) == [
        "close_task",
        "release_task_session",
    ]


def test_release_settles_a_stale_failed_recovery_without_deadlock() -> None:
    graph_references: list[object] = []

    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            self.reobserve_calls.append((session_id, sink, from_sequence))
            self.reobserve_entered.set()
            assert self.release_reobserve.wait(2)
            _raise_private_failure(
                graph_references,
                hostile_text=True,
            )

    service = Service()
    service.release_reobserve.clear()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    drain_errors = []
    release_results = []
    release_errors = []

    def recover() -> None:
        try:
            registry.drain(
                start.task_id,
                start.session_id,
                "6" * 32,
                replay_from=1,
            )
        except BaseException as error:
            drain_errors.append(error)

    def release() -> None:
        try:
            release_results.append(
                registry.release_terminal_session(start.task_id, start.session_id)
            )
        except BaseException as error:
            release_errors.append(error)

    recovering = Thread(target=recover)
    releasing = Thread(target=release)
    recovering.start()
    assert service.reobserve_entered.wait(1)
    task = registry._tasks[start.task_id]
    assert task.terminal_record is None
    assert task.delivered_terminal_record is not None
    releasing.start()
    service.release_reobserve.set()
    recovering.join(1)
    releasing.join(1)

    assert not recovering.is_alive()
    assert not releasing.is_alive()
    assert len(drain_errors) == 1
    assert type(drain_errors[0]) is RuntimeError
    assert str(drain_errors[0]) == "task observation recovery failed"
    assert drain_errors[0].__cause__ is None
    assert drain_errors[0].__context__ is None
    assert release_errors == []
    assert release_results == [
        TaskSessionReleaseView(start.task_id, start.session_id)
    ]
    assert [call[0] for call in service.lifecycle_calls] == [
        "release_task_session",
    ]
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)


def test_release_settles_stale_successful_recovery_with_one_lifecycle_call() -> None:
    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            self.reobserve_calls.append((session_id, sink, from_sequence))
            self.reobserve_entered.set()
            assert self.release_reobserve.wait(2)
            return _record(terminal=False)

    service = Service()
    service.release_reobserve.clear()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    drain_errors: list[BaseException] = []
    release_results = []

    def recover() -> None:
        try:
            registry.drain(
                start.task_id,
                start.session_id,
                "6" * 32,
                replay_from=1,
            )
        except BaseException as error:
            drain_errors.append(error)

    def release() -> None:
        release_results.append(
            registry.release_terminal_session(start.task_id, start.session_id)
        )

    recovering = Thread(target=recover)
    releasing = Thread(target=release)
    recovering.start()
    assert service.reobserve_entered.wait(1)
    releasing.start()
    service.release_reobserve.set()
    recovering.join(1)
    releasing.join(1)

    assert not recovering.is_alive()
    assert not releasing.is_alive()
    assert len(drain_errors) == 1
    assert type(drain_errors[0]) is TaskUnavailableError
    assert str(drain_errors[0]) == (
        "task became unavailable during observation recovery"
    )
    assert drain_errors[0].__cause__ is None
    assert drain_errors[0].__context__ is None
    assert release_results == [
        TaskSessionReleaseView(start.task_id, start.session_id)
    ]
    assert [call[0] for call in service.lifecycle_calls] == [
        "release_task_session",
    ]


def test_close_and_delayed_release_race_converges_through_close_receipt() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.close_entered = Event()
            self.allow_close = Event()
            self.release_entered = Event()
            self.allow_release_failure = Event()

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            self.close_entered.set()
            assert self.allow_close.wait(2)
            detach()
            return TaskCloseView(task_id, session_id)

        def release_task_session(self, task_id, session_id, delivery):
            self.lifecycle_calls.append(
                ("release_task_session", task_id, session_id, delivery)
            )
            self.release_entered.set()
            assert self.allow_release_failure.wait(2)
            raise TaskUnavailableError("application association is retired")

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    closed: list[TaskCloseView] = []
    released: list[TaskSessionReleaseView] = []
    errors: list[BaseException] = []

    def release() -> None:
        try:
            released.append(
                registry.release_terminal_session(
                    start.task_id,
                    start.session_id,
                )
            )
        except BaseException as error:
            errors.append(error)

    closing = Thread(
        target=lambda: closed.append(
            registry.close_task(start.task_id, start.session_id)
        )
    )
    releasing = Thread(target=release)
    closing.start()
    assert service.close_entered.wait(1)
    releasing.start()
    assert service.release_entered.wait(1)
    service.allow_close.set()
    closing.join(1)
    assert not closing.is_alive()
    service.allow_release_failure.set()
    releasing.join(1)

    assert errors == []
    assert closed == [TaskCloseView(start.task_id, start.session_id)]
    assert released == [TaskSessionReleaseView(start.task_id, start.session_id)]
    assert [call[0] for call in service.lifecycle_calls] == [
        "close_task",
        "release_task_session",
    ]


def test_release_waits_for_close_detach_publication() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.retired = Event()
            self.allow_detach = Event()
            self.release_entered = Event()

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            # The lifecycle has retired the task; the adapter is not detached.
            self.retired.set()
            assert self.allow_detach.wait(2)
            detach()
            return TaskCloseView(task_id, session_id)

        def release_task_session(self, task_id, session_id, delivery):
            self.lifecycle_calls.append(
                ("release_task_session", task_id, session_id, delivery)
            )
            self.release_entered.set()
            raise TaskUnavailableError("application association is retired")

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    release_done = Event()
    closed: list[TaskCloseView] = []
    released: list[TaskSessionReleaseView] = []
    errors: list[BaseException] = []

    def release() -> None:
        try:
            released.append(
                registry.release_terminal_session(start.task_id, start.session_id)
            )
        except BaseException as error:
            errors.append(error)
        finally:
            release_done.set()

    closing = Thread(
        target=lambda: closed.append(
            registry.close_task(start.task_id, start.session_id)
        )
    )
    releasing = Thread(target=release)
    closing.start()
    assert service.retired.wait(1)
    releasing.start()
    assert service.release_entered.wait(1)
    assert not release_done.wait(0.05)
    service.allow_detach.set()
    closing.join(1)
    releasing.join(1)

    assert errors == []
    assert closed == [TaskCloseView(start.task_id, start.session_id)]
    assert released == [TaskSessionReleaseView(start.task_id, start.session_id)]


def test_release_waiting_for_close_publication_wakes_on_close_failure() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.close_entered = Event()
            self.allow_close_failure = Event()
            self.release_entered = Event()

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            self.close_entered.set()
            assert self.allow_close_failure.wait(2)
            raise OSError("injected close failure")

        def release_task_session(self, task_id, session_id, delivery):
            self.lifecycle_calls.append(
                ("release_task_session", task_id, session_id, delivery)
            )
            self.release_entered.set()
            raise TaskUnavailableError("application association is retired")

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    close_errors: list[BaseException] = []
    release_errors: list[BaseException] = []
    release_done = Event()

    def close() -> None:
        try:
            registry.close_task(start.task_id, start.session_id)
        except BaseException as error:
            close_errors.append(error)

    def release() -> None:
        try:
            registry.release_terminal_session(start.task_id, start.session_id)
        except BaseException as error:
            release_errors.append(error)
        finally:
            release_done.set()

    closing = Thread(target=close)
    releasing = Thread(target=release)
    closing.start()
    assert service.close_entered.wait(1)
    releasing.start()
    assert service.release_entered.wait(1)
    assert not release_done.wait(0.05)
    service.allow_close_failure.set()
    closing.join(1)
    releasing.join(1)

    assert len(close_errors) == 1
    assert type(close_errors[0]) is OSError
    assert len(release_errors) == 1
    assert type(release_errors[0]) is TaskUnavailableError


def test_shutdown_wakes_release_waiting_for_close_publication() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.close_entered = Event()
            self.allow_close = Event()
            self.release_entered = Event()

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            self.close_entered.set()
            assert self.allow_close.wait(2)
            detach()
            return TaskCloseView(task_id, session_id)

        def release_task_session(self, task_id, session_id, delivery):
            self.lifecycle_calls.append(
                ("release_task_session", task_id, session_id, delivery)
            )
            self.release_entered.set()
            raise TaskUnavailableError("application association is retired")

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)
    close_results: list[TaskCloseView] = []
    close_errors: list[BaseException] = []
    release_errors: list[BaseException] = []
    release_done = Event()

    def close() -> None:
        try:
            close_results.append(
                registry.close_task(start.task_id, start.session_id)
            )
        except BaseException as error:
            close_errors.append(error)

    def release() -> None:
        try:
            registry.release_terminal_session(start.task_id, start.session_id)
        except BaseException as error:
            release_errors.append(error)
        finally:
            release_done.set()

    closing = Thread(target=close)
    releasing = Thread(target=release)
    closing.start()
    assert service.close_entered.wait(1)
    releasing.start()
    assert service.release_entered.wait(1)
    assert not release_done.wait(0.05)
    registry.begin_close()
    assert release_done.wait(1)
    assert len(release_errors) == 1
    assert type(release_errors[0]) is TaskUnavailableError
    response = registry._start_responses["4" * 32]
    assert response.delivery_retiring
    service.allow_close.set()
    closing.join(1)
    releasing.join(1)
    assert not closing.is_alive()
    assert not releasing.is_alive()
    assert close_errors == []
    assert close_results == [TaskCloseView(start.task_id, start.session_id)]
    assert registry._close_receipts[(start.task_id, start.session_id)] == (
        close_results[0]
    )
    assert "4" * 32 not in registry._start_responses


def test_close_task_refuses_before_terminal_record_is_drained() -> None:
    registry, service = _registry()
    start = _start(registry)

    with pytest.raises(TaskUnavailableError, match="terminal record"):
        registry.close_task(start.task_id, start.session_id)

    assert service.lifecycle_calls == []
    assert start.task_id in registry._tasks


def _shell_registry(
    capacity: int, *, retire: Callable[[str], None] = lambda _task_id: None,
) -> tuple[TaskRegistry, NamiSyncService]:
    from _service_fixtures import make_service
    from namisync.interfaces.task_lifecycle import TaskLifecycle

    service = make_service(runtime=SimpleNamespace(
        retire_inventory_integrity=retire,
        retire_captured_execution_review=lambda _task_id: None,
    ))
    service._lifecycle = TaskLifecycle(task_capacity=capacity)
    return _make_registry(service), service


def _slots(service: NamiSyncService) -> tuple[set[str], set[str]]:
    lifecycle = service._lifecycle
    with lifecycle._condition:
        return set(lifecycle._tasks), set(lifecycle._retired_slots)


def test_create_during_close_sees_capacity_until_the_registry_detaches() -> None:
    registry, service = _shell_registry(1)
    first = registry.create_task_shell("1" * 32)
    detaching, allow_detach = Event(), Event()
    drop = registry._drop_task

    def gated_drop(*args) -> None:
        detaching.set()
        assert allow_detach.wait(2)
        drop(*args)

    registry._drop_task = gated_drop
    closed: list[TaskCloseRequestView] = []
    closing = Thread(
        target=lambda: closed.append(registry.request_task_close(first.task_id, None))
    )
    closing.start()
    assert detaching.wait(1)
    # Retired in the lifecycle, still attached in the registry: no slot is free.
    assert _slots(service) == (set(), {first.task_id})
    assert set(registry._tasks) == {first.task_id}
    with pytest.raises(TaskCapacityError):
        registry.create_task_shell("2" * 32)
    assert set(registry._tasks) == {first.task_id}
    allow_detach.set()
    closing.join(1)

    assert not closing.is_alive()
    assert closed == [TaskCloseRequestView(first.task_id, None, "closed")]
    second = registry.create_task_shell("2" * 32)
    assert set(registry._tasks) == {second.task_id}
    assert _slots(service) == ({second.task_id}, set())


@pytest.mark.parametrize("release_fails", [False, True])
def test_concurrent_close_answers_closed_only_after_the_slot_is_released(
    release_fails: bool,
) -> None:
    registry, service = _shell_registry(1)
    first = registry.create_task_shell("1" * 32)
    lifecycle = service._lifecycle
    releasing, allow_release = Event(), Event()
    release = lifecycle.release_task_slot

    def gated_release(task_id: str) -> None:
        releasing.set()
        assert allow_release.wait(2)
        if release_fails:
            raise RuntimeError("release fault")
        release(task_id)

    lifecycle.release_task_slot = gated_release
    outcomes: dict[str, object] = {}

    def close(name: str) -> None:
        try:
            outcomes[name] = registry.request_task_close(first.task_id, None)
        except BaseException as error:
            outcomes[name] = error

    original = Thread(target=close, args=("original",))
    original.start()
    assert releasing.wait(1)
    # Detached, slot not yet released: a duplicate close must not answer yet.
    duplicate = Thread(target=close, args=("duplicate",))
    duplicate.start()
    duplicate.join(0.1)
    assert duplicate.is_alive() and "duplicate" not in outcomes
    with pytest.raises(TaskCapacityError):
        registry.create_task_shell("2" * 32)
    allow_release.set()
    original.join(1)
    duplicate.join(1)

    assert not original.is_alive() and not duplicate.is_alive()
    assert outcomes["duplicate"] == TaskCloseRequestView(first.task_id, None, "closed")
    if release_fails:
        assert type(outcomes["original"]) is RuntimeError
        assert _slots(service) == (set(), {first.task_id})
        return
    assert outcomes["original"] == TaskCloseRequestView(first.task_id, None, "closed")
    assert registry.create_task_shell("2" * 32).task_id in registry._tasks


def test_session_close_frees_its_slot_only_after_detach() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.slot_held_at_detach: bool | None = None

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(("close_task", task_id, session_id, delivery))
            # The registry entry is still present while the slot is retired.
            assert task_id in registry._tasks
            detach()
            assert task_id not in registry._tasks
            assert registry._close_receipts[(task_id, session_id)] == TaskCloseView(
                task_id, session_id,
            )
            return TaskCloseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    assert registry.close_task(start.task_id, start.session_id) == TaskCloseView(
        start.task_id, start.session_id,
    )
    assert start.task_id not in registry._tasks
    assert "4" * 32 not in registry._start_responses


def test_detach_failure_holds_the_slot_and_reports_capacity_at_the_bound() -> None:
    registry, service = _shell_registry(TASK_EFFECT_CAPACITY)
    shells = [
        registry.create_task_shell(f"{index + 1:032x}")
        for index in range(TASK_EFFECT_CAPACITY)
    ]
    victim = shells[0].task_id

    def failing_drop(*_args) -> None:
        raise RuntimeError("detach fault")

    registry._drop_task = failing_drop
    with pytest.raises(RuntimeError, match="detach fault"):
        registry.request_task_close(victim, None)
    del registry._drop_task

    live, retired = _slots(service)
    assert retired == {victim} and len(live) == TASK_EFFECT_CAPACITY - 1
    # The leaked slot stays visible as a task, so the refusal is truthful.
    assert len(registry.list_tasks().tasks) == TASK_EFFECT_CAPACITY
    with pytest.raises(TaskCapacityError):
        registry.create_task_shell("f" * 32)
    with pytest.raises(TaskUnavailableError):
        registry.request_task_close(victim, None)
    registry.request_task_close(shells[1].task_id, None)
    registry.create_task_shell("f" * 32)
    assert len(registry.list_tasks().tasks) == TASK_EFFECT_CAPACITY


def test_shell_fault_after_detach_keeps_the_registry_consistent() -> None:
    faults = ["retirement fault"]

    def retire(_task_id: str) -> None:
        if faults:
            raise RuntimeError(faults.pop())

    registry, service = _shell_registry(1, retire=retire)
    first = registry.create_task_shell("1" * 32)

    with pytest.raises(RuntimeError, match="retirement fault"):
        registry.request_task_close(first.task_id, None)

    assert first.task_id not in registry._tasks
    assert _slots(service) == (set(), set())
    assert registry.request_task_close(first.task_id, None) == TaskCloseRequestView(
        first.task_id, None, "closed",
    )
    assert registry.create_task_shell("2" * 32).task_id in registry._tasks


def test_close_refuses_a_lifecycle_that_returns_without_detaching() -> None:
    class Service(_Service):
        def close_task(self, task_id, session_id, delivery, detach):
            return TaskCloseView(task_id, session_id)

    registry, _ = _registry(Service())
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    with pytest.raises(RuntimeError, match="did not detach"):
        registry.close_task(start.task_id, start.session_id)
    assert start.task_id in registry._tasks


def test_session_fault_after_detach_replays_the_close_tombstone() -> None:
    class Service(_Service):
        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(("close_task", task_id, session_id, delivery))
            detach()
            raise OSError("fault after detach")

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    with pytest.raises(OSError, match="after detach"):
        registry.close_task(start.task_id, start.session_id)

    assert start.task_id not in registry._tasks
    assert "4" * 32 not in registry._start_responses
    assert registry.close_task(start.task_id, start.session_id) == TaskCloseView(
        start.task_id, start.session_id,
    )
    assert [call[0] for call in service.lifecycle_calls] == ["close_task"]


def test_failed_candidate_discard_does_not_block_later_start() -> None:
    task_tokens = iter(("a" * 32, "b" * 32, "c" * 32))

    class Service(_Service):
        def __init__(self) -> None:
            super().__init__(task_token=lambda: next(task_tokens))
            self.return_mismatch = True

        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            task_id = f"task-{self._task_token()}"
            sink = delivery_factory(task_id)
            sink(_event(1))
            if self.return_mismatch:
                self.return_mismatch = False
                return _plan_again_outcome(task_id, "8" * 32)
            return _plan_again_outcome(task_id)

    service = Service()
    registry, source = _plan_again_registry(service)

    with pytest.raises(ObservationConflictError):
        _plan_again(registry, source)

    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}
    admitted = _plan_again(registry, source, "5" * 32)
    assert admitted == TaskStartView("task-" + "c" * 32, REQUEST, SESSION)
    assert service.lifecycle_calls == []


def test_shutdown_during_start_discards_provisional_delivery_locally() -> None:
    registry: TaskRegistry | None = None

    class Service(_Service):
        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            assert registry is not None
            registry.begin_close()
            return _plan_again_outcome()

    service = Service()
    registry, source = _plan_again_registry(service)

    with pytest.raises(TaskUnavailableError):
        _plan_again(registry, source)

    assert service.lifecycle_calls == []
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)
    assert registry._start_responses == {}


def test_interrupted_application_start_discards_provisional_delivery_state() -> None:
    class Service(_Service):
        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            raise KeyboardInterrupt("application start interrupted")

    service = Service()
    registry, source = _plan_again_registry(service)

    with pytest.raises(KeyboardInterrupt, match="task start was interrupted") as raised:
        _plan_again(registry, source)

    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert service.lifecycle_calls == []
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}


def test_failed_provisional_start_retires_private_interruption_graph() -> None:
    graph_references: list[object] = []

    class Service(_Service):
        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            _raise_private_failure(
                graph_references,
                exception_base=BaseException,
            )

    registry, source = _plan_again_registry(Service())

    with pytest.raises(KeyboardInterrupt) as raised:
        _plan_again(registry, source)

    assert str(raised.value) == "task start was interrupted"
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert all(reference() is None for reference in graph_references[2:])
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}
    del raised
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)


def test_retained_start_response_replays_without_reentering_application() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.task_start_calls = 0

        def start_task_setup_plan(self, *args, **kwargs):
            self.task_start_calls += 1
            if self.task_start_calls > 1:
                raise AssertionError("transport replay reentered application")
            return super().start_task_setup_plan(*args, **kwargs)

    service = Service()
    registry, _ = _registry(service)
    wire_intent = _start_wire_intent()
    started = _start(registry)

    replayed = registry.replay_start("4" * 32, wire_intent)

    assert replayed == started
    assert service.task_start_calls == 1
    response = registry._start_responses["4" * 32]
    assert response.command_id == "4" * 32
    assert response.wire_intent == wire_intent
    assert response.result == started
    assert response.complete and response.participants == 0


def test_concurrent_failed_provisional_start_is_one_response_flight() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.task_start_calls = 0

        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            self.task_start_calls += 1
            delivery_factory(_PLAN_AGAIN_TASK)
            self.start_entered.set()
            assert self.release_start.wait(2)
            raise OSError("private application failure")

    service = Service()
    registry, source = _plan_again_registry(service)
    service.release_start.clear()
    errors: list[BaseException] = []

    def start() -> None:
        try:
            _plan_again(registry, source)
        except BaseException as error:
            errors.append(error)

    first = Thread(target=start)
    second = Thread(target=start)
    first.start()
    assert service.start_entered.wait(1)
    second.start()
    service.release_start.set()
    first.join(1)
    second.join(1)

    assert service.task_start_calls == 1
    assert len(errors) == 2
    assert all(type(error) is RuntimeError for error in errors)
    assert errors[0] is not errors[1]
    assert all(str(error) == "task start failed" for error in errors)
    assert all(error.__cause__ is None for error in errors)
    assert all(error.__context__ is None for error in errors)
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)
    assert set(registry._start_responses) == {_PLAN_AGAIN_SOURCE_COMMAND}


def test_same_command_retry_replaces_a_failed_original_its_owner_has_not_left() -> None:
    command_id = "4" * 32
    retry_entered, original_parked, release_original = Event(), Event(), Event()

    class Service(_Service):
        calls = 0

        def start_task_setup_plan(self, task_id, *args, delivery_factory, **kwargs):
            self.calls += 1
            if self.calls == 1:
                assert retry_entered.wait(2)
                delivery_factory(task_id)
                raise OSError("private application failure")
            retry_entered.set()
            assert original_parked.wait(2)
            return super().start_task_setup_plan(
                task_id, *args, delivery_factory=delivery_factory, **kwargs,
            )

    service = Service()
    registry, _ = _registry(service)
    shell = registry.create_task_shell(_shell_command_id(command_id))
    leave = registry._leave_start_response

    def parked_leave(entry):
        if entry.result is None:
            original_parked.set()
            assert release_original.wait(2)
        leave(entry)

    registry._leave_start_response = parked_leave
    outcomes: dict[str, object] = {}

    def start(name: str) -> None:
        try:
            outcomes[name] = registry.start_setup_plan(
                shell.task_id,
                LocationCandidate.literal("source"),
                LocationCandidate.literal("target"),
                SETUP_OPTIONS,
                command_id=command_id,
                wire_intent=_start_wire_intent(),
            )
        except BaseException as error:
            outcomes[name] = error

    original = Thread(target=start, args=("original",))
    retry = Thread(target=start, args=("retry",))
    original.start()
    retry.start()
    retry.join(2)
    release_original.set()
    original.join(2)

    assert not original.is_alive() and not retry.is_alive()
    assert type(outcomes["original"]) is RuntimeError
    assert str(outcomes["original"]) == "task start failed"
    assert type(outcomes["retry"]) is TaskStartView
    assert registry._start_responses[command_id].result == outcomes["retry"]
    assert registry.replay_start(command_id, _start_wire_intent()) == outcomes["retry"]


def test_repeated_delivery_factory_cannot_replace_a_live_original() -> None:
    class Service(_Service):
        refused = False

        def start_task_setup_plan(self, task_id, *args, delivery_factory, **kwargs):
            outcome = super().start_task_setup_plan(
                task_id, *args, delivery_factory=delivery_factory, **kwargs,
            )
            with pytest.raises(RuntimeError, match="repeated a task delivery factory"):
                delivery_factory(task_id)
            self.refused = True
            return outcome

    service = Service()
    registry, _ = _registry(service)
    started = _start(registry)

    assert service.refused
    assert registry._start_responses["4" * 32].result == started


def test_close_failure_retires_private_graph_before_high_level_retry() -> None:
    graph_references: list[object] = []

    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.close_attempts = 0

        def close_task(self, task_id, session_id, delivery, detach):
            self.close_attempts += 1
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            if self.close_attempts == 1:
                _raise_private_failure(graph_references)
            detach()
            return TaskCloseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    with pytest.raises(Exception, match="private failure") as raised:
        registry.close_task(start.task_id, start.session_id)

    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert all(reference() is None for reference in graph_references[3:])
    assert start.task_id in registry._tasks
    assert registry._tasks[start.task_id].retiring
    with pytest.raises(TaskUnavailableError):
        registry.start_execution(
            start.task_id,
            request_id=start.request_id,
            expected_revision=0,
            destructive_acknowledged=False,
            command_id="5" * 32,
            wire_intent=(start.task_id, start.request_id, 0, False),
        )
    assert registry.close_task(
        start.task_id,
        start.session_id,
    ) == TaskCloseView(start.task_id, start.session_id)
    assert [call[0] for call in service.lifecycle_calls] == [
        "close_task",
        "close_task",
    ]
    del raised
    gc.collect()
    assert all(reference() is None for reference in graph_references)


def test_invalid_close_result_clears_publication_marker_for_retry() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.invalid = True

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            if self.invalid:
                self.invalid = False
                return object()
            detach()
            return TaskCloseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    _mark_terminal_drained(registry, start)

    with pytest.raises(RuntimeError, match="invalid close data"):
        registry.close_task(start.task_id, start.session_id)

    response = registry._start_responses["4" * 32]
    assert not response.delivery_retiring
    assert start.task_id in registry._tasks
    assert registry.close_task(
        start.task_id,
        start.session_id,
    ) == TaskCloseView(start.task_id, start.session_id)


def test_close_task_lost_response_retry_is_exact_and_idempotent() -> None:
    registry, service = _registry()
    start = _start(registry)

    _mark_terminal_drained(registry, start)
    first = registry.close_task(start.task_id, start.session_id)
    replay = registry.close_task(start.task_id, start.session_id)

    assert first == replay == TaskCloseView(start.task_id, start.session_id)
    assert [call[0] for call in service.lifecycle_calls] == ["close_task"]
    with pytest.raises(TaskUnavailableError):
        registry.close_task(start.task_id, "9" * 32)


def test_concurrent_task_close_is_one_response_flight_and_echoes_both_callers(
) -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.close_call_entered = Event()
            self.release_close_calls = Event()

        def close_task(self, task_id, session_id, delivery, detach):
            self.lifecycle_calls.append(
                ("close_task", task_id, session_id, delivery)
            )
            self.close_call_entered.set()
            assert self.release_close_calls.wait(2)
            detach()
            return TaskCloseView(task_id, session_id)

    service = Service()
    registry, _ = _registry(service)
    start = _start(registry)
    results = []
    errors = []

    def close() -> None:
        try:
            results.append(registry.close_task(start.task_id, start.session_id))
        except BaseException as error:
            errors.append(error)

    _mark_terminal_drained(registry, start)
    first = Thread(target=close)
    second = Thread(target=close)
    first.start()
    assert service.close_call_entered.wait(1)
    second.start()
    assert second.is_alive()
    service.release_close_calls.set()
    first.join(1)
    second.join(1)

    assert errors == []
    assert results == [
        TaskCloseView(start.task_id, start.session_id),
        TaskCloseView(start.task_id, start.session_id),
    ]
    assert [call[0] for call in service.lifecycle_calls] == ["close_task"]


def test_application_task_capacity_and_adapter_response_replay_converge() -> None:
    assert drain_module._CLOSE_RECEIPT_CAPACITY == 48
    task_tokens = iter(f"{value:032x}" for value in range(1, 10))

    class Service(_Service):
        def __init__(self) -> None:
            super().__init__(task_token=lambda: next(task_tokens))
            self.active = 0

        def create_task_shell(self, command_id, delivery_factory):
            fresh = command_id not in self.shells
            if fresh and self.active >= 2:
                raise TaskUnavailableError("task capacity is exhausted")
            result = super().create_task_shell(command_id, delivery_factory)
            self.active += fresh
            return result

        def close_task(self, task_id, session_id, delivery, detach):
            result = super().close_task(task_id, session_id, delivery, detach)
            self.active -= 1
            return result

    service = Service()
    registry, _ = _registry(service)
    first_command = "1" * 32
    second_command = "2" * 32
    third_command = "3" * 32
    first = _start(
        registry, first_command, source="source-1", target="target-1",
    )
    _start(registry, second_command, source="source-2", target="target-2")

    assert _start(
        registry, first_command, source="source-1", target="target-1",
    ) == first
    with pytest.raises(TaskUnavailableError, match="capacity"):
        _start(registry, third_command, source="source-3", target="target-3")

    _mark_terminal_drained(registry, first)
    registry.close_task(first.task_id, first.session_id)
    admitted = _start(
        registry, third_command, source="source-3", target="target-3",
    )
    assert admitted.task_id == "task-" + f"{3:032x}"


def test_begin_close_during_factory_discards_provisional_before_publish() -> None:
    class Service(_Service):
        def __init__(self) -> None:
            super().__init__()
            self.factory_returned = Event()
            self.release_candidate = Event()

        def start_task_plan_again(self, *_args, delivery_factory, **_kwargs):
            delivery_factory(_PLAN_AGAIN_TASK)
            self.factory_returned.set()
            assert self.release_candidate.wait(2)
            return _plan_again_outcome()

    service = Service()
    registry, source = _plan_again_registry(service)
    failures: list[BaseException] = []

    def start() -> None:
        try:
            _plan_again(registry, source)
        except BaseException as error:
            failures.append(error)

    worker = Thread(target=start)
    worker.start()
    assert service.factory_returned.wait(1)
    registry.begin_close()
    service.release_candidate.set()
    worker.join(1)

    assert len(failures) == 1
    assert type(failures[0]) is TaskUnavailableError
    assert service.lifecycle_calls == []
    assert registry._provisional == {}
    assert set(registry._tasks) == {source.task_id}
    _assert_source_transition_reset(registry, source)
    assert registry._start_responses == {}


def test_repeated_task_close_bounds_active_state_and_close_receipts() -> None:
    tokens = iter(f"{value:032x}" for value in range(1, 100))
    service = _Service(task_token=lambda: next(tokens))
    registry, _ = _registry(service)
    closed = []
    for value in range(drain_module._CLOSE_RECEIPT_CAPACITY + 1):
        command_id = f"{value + 1:032x}"
        started = _start(
            registry,
            command_id,
            source=f"source-{value}",
            target=f"target-{value}",
        )
        _mark_terminal_drained(registry, started)
        closed.append(registry.close_task(started.task_id, started.session_id))

    assert registry._tasks == {}
    assert registry._provisional == {}
    assert registry._start_responses == {}
    assert len(registry._close_receipts) == drain_module._CLOSE_RECEIPT_CAPACITY
    with pytest.raises(TaskUnavailableError):
        registry.close_task(closed[0].task_id, closed[0].session_id)
    assert registry.close_task(
        closed[-1].task_id,
        closed[-1].session_id,
    ) == closed[-1]


def _malformed_task_updates():
    event = _event(2)
    record = _record()
    return [
        replace(event, sequence=True),
        replace(event, sequence=0),
        replace(event, session_id="f" * 32),
        replace(record, result=None),
        replace(record, state="pending", ended_at=None, result=None),
        replace(record, ended_at=None),
        replace(record, kind="sync-execute"),
        replace(record, supports_pause=True),
        replace(record, result=object()),
        replace(record, state="failed"),
        replace(record, result=replace(record.result, bytes_done=0)),
        replace(record, result=replace(record.result, recording="degraded")),
    ]


@pytest.mark.parametrize(
    ("kind", "supports_pause"),
    (
        (PLAN_KIND, False),
        (INVENTORY_KIND, False),
        (EXECUTION_KIND, True),
    ),
)
def test_task_offer_accepts_exact_supported_terminal_record_capability(
    kind: str,
    supports_pause: bool,
) -> None:
    registry, service = _registry()
    start = _start(registry)
    record = replace(
        _record(kind=kind, supports_pause=supports_pause),
        session_id=start.session_id,
    )

    service.sink(record)

    assert registry._tasks[start.task_id].terminal_record == record


@pytest.mark.parametrize(
    ("kind", "supports_pause"),
    (
        (PLAN_KIND, True),
        (INVENTORY_KIND, True),
        (EXECUTION_KIND, False),
        ("sync-execute", False),
    ),
)
def test_task_offer_rejects_wrong_task_record_capability(
    kind: str,
    supports_pause: bool,
) -> None:
    registry, service = _registry()
    start = _start(registry)

    with pytest.raises(ValueError, match="supported terminal result"):
        service.sink(replace(
            _record(kind=kind, supports_pause=supports_pause),
            session_id=start.session_id,
        ))

    assert registry._tasks[start.task_id].terminal_record is None


@pytest.mark.parametrize("update", _malformed_task_updates())
def test_task_offer_validates_before_queue_or_custody_mutation(update) -> None:
    registry, service = _registry()
    start = _start(registry)
    task = registry._tasks[start.task_id]
    service.sink(_event(2, "Progress"))
    before = (
        tuple(task.queue), task.progress_available_at, task.terminal_record,
        task.terminal_pending, task.delivered_terminal_event,
        task.delivered_terminal_record,
    )

    with pytest.raises((TypeError, ValueError, ObservationConflictError)):
        service.sink(update)

    assert (
        tuple(task.queue), task.progress_available_at, task.terminal_record,
        task.terminal_pending, task.delivered_terminal_event,
        task.delivered_terminal_record,
    ) == before
    with pytest.raises(TaskUnavailableError):
        registry.release_terminal_session(start.task_id, SESSION)
    assert service.lifecycle_calls == []


@pytest.mark.parametrize("pending_record", [False, True])
def test_task_drain_validates_whole_candidate_before_consuming(pending_record) -> None:
    registry, service = _registry()
    start = _start(registry)
    task = registry._tasks[start.task_id]
    mutable = _event(2)
    service.sink(mutable)
    service.sink(_event(3, "Progress"))
    terminal = _record()
    if pending_record:
        task.terminal_record = terminal
        task.terminal_pending = True
    else:
        service.sink(terminal)
    # This mutation bypasses offer admission, as a retained collaborator can.
    object.__setattr__(mutable, "sequence", 0)
    before = (
        tuple(task.queue), task.progress_available_at, task.terminal_record,
        task.terminal_pending, task.delivered_terminal_event,
        task.delivered_terminal_record,
    )

    with pytest.raises((TypeError, ValueError)):
        registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    assert (
        tuple(task.queue), task.progress_available_at, task.terminal_record,
        task.terminal_pending, task.delivered_terminal_event,
        task.delivered_terminal_record,
    ) == before
    assert task.active_drain is None
    with pytest.raises(TaskUnavailableError):
        registry.release_terminal_session(start.task_id, SESSION)
    assert service.lifecycle_calls == []

    object.__setattr__(mutable, "sequence", 2)
    drained = registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    assert [update.event.sequence for update in drained.updates[:-1]] == [1, 2, 3]
    assert drained.updates[-1].record == terminal
    registry.release_terminal_session(start.task_id, SESSION)
    assert [call[0] for call in service.lifecycle_calls] == [
        "release_task_session",
    ]


@pytest.mark.parametrize("record", [
    replace(_record(), result=object()),
    replace(_record(), state="failed"),
    replace(_record(), ended_at=None),
    replace(_record(), result=replace(_record().result, bytes_done=0)),
])
def test_task_recovery_rejects_malformed_current_record_without_receipt(record) -> None:
    registry, service = _registry()
    start = _start(registry)
    service.reobserve_result = record
    with pytest.raises(RuntimeError) as raised:
        registry.drain(start.task_id, SESSION, DRAIN, replay_from=1)
    assert str(raised.value) == "task observation recovery failed"
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    task = registry._tasks[start.task_id]
    assert not task.queue
    assert task.terminal_record is None
    assert not task.terminal_pending
    assert task.delivered_terminal_event is None
    assert task.delivered_terminal_record is None
    assert task.active_drain is None and not task.transition
    with pytest.raises(TaskUnavailableError):
        registry.release_terminal_session(start.task_id, SESSION)
    assert service.lifecycle_calls == []


def test_task_recovery_drops_malformed_current_graph_before_reconciliation() -> None:
    graph_references: list[object] = []

    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            del session_id, sink, from_sequence
            return _private_malformed_recovery_record(graph_references)

    registry, service = _registry(Service())
    start = _start(registry)

    with pytest.raises(RuntimeError) as raised:
        registry.drain(start.task_id, SESSION, DRAIN, replay_from=1)

    assert str(raised.value) == "task observation recovery failed"
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    task = registry._tasks[start.task_id]
    assert not task.queue
    assert task.terminal_record is None
    assert not task.terminal_pending
    assert task.delivered_terminal_event is None
    assert task.delivered_terminal_record is None
    assert task.active_drain is None and not task.transition
    assert service.lifecycle_calls == []
    gc.collect()
    assert graph_references
    assert all(reference() is None for reference in graph_references)


@pytest.mark.parametrize("record", [
    _record(terminal=False),
    replace(_record(terminal=False), state="running"),
    replace(_record(), result=None),
])
def test_result_free_reobservation_is_not_a_terminal_delivery_receipt(record) -> None:
    registry, service = _registry()
    start = _start(registry)
    service.reobserve_result = record
    assert not registry.drain(
        start.task_id, SESSION, DRAIN, replay_from=1,
    ).updates
    task = registry._tasks[start.task_id]
    assert task.delivered_terminal_event is None
    assert task.delivered_terminal_record is None
    with pytest.raises(TaskUnavailableError):
        registry.release_terminal_session(start.task_id, SESSION)
    assert service.lifecycle_calls == []


def test_invalid_pending_terminal_preserves_queued_events_and_pending_flag() -> None:
    registry, service = _registry()
    start = _start(registry)
    task = registry._tasks[start.task_id]
    task.terminal_record = replace(_record(), result=None)
    task.terminal_pending = True
    before = tuple(task.queue)
    with pytest.raises((TypeError, ValueError)):
        registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    assert tuple(task.queue) == before
    assert task.terminal_pending
    assert task.delivered_terminal_event is None
    assert task.delivered_terminal_record is None
    assert task.active_drain is None
    with pytest.raises(TaskUnavailableError):
        registry.release_terminal_session(start.task_id, SESSION)
    assert service.lifecycle_calls == []


def test_terminal_event_alone_does_not_earn_release_receipt() -> None:
    registry, service = _registry()
    start = _start(registry)
    service.sink(_event(2, "Terminal"))
    assert len(registry.drain(
        start.task_id, SESSION, DRAIN, replay_from=None,
    ).updates) == 2
    with pytest.raises(TaskUnavailableError):
        registry.release_terminal_session(start.task_id, SESSION)
    assert service.lifecycle_calls == []


@pytest.mark.parametrize("kind", [PLAN_KIND, INVENTORY_KIND])
def test_concurrent_setup_refusal_leaves_shell_ready_for_explicit_retry(tmp_path, monkeypatch, kind):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, drain_wait=0.1)
        shell = registry.create_task_shell("1" * 32)
        options = registry.read_setup_options()
        entered, release = Event(), Event()
        claim = service._dispatcher._claim_admission_liability

        def hold_first_claim():
            claimed = claim()
            if claimed and not entered.is_set():
                entered.set()
                assert release.wait(5)
            return claimed

        monkeypatch.setattr(service._dispatcher, "_claim_admission_liability", hold_first_claim)
        starts = []

        def plan():
            starts.append(_start(
                registry, "2" * 32, source=str(source), target=str(target), options=options,
            ))

        def competing_start(command_id):
            root = LocationCandidate.literal(str(source))
            if kind == PLAN_KIND:
                return registry.start_setup_plan(
                    shell.task_id, root, LocationCandidate.literal(str(target)), options,
                    command_id=command_id, wire_intent=_start_wire_intent(str(source), str(target), options),
                )
            return registry.start_setup_inventory(
                shell.task_id, root, command_id=command_id, wire_intent=("inventory", str(source)),
            )

        worker = Thread(target=plan, daemon=True)
        worker.start()
        try:
            assert entered.wait(2)
            with pytest.raises(SessionCleanupPending):
                service.start_inventory(root_path=str(source))
            with pytest.raises(TaskAdmissionBusyError, match="^session admission is busy$"):
                competing_start("3" * 32)
            task = registry._tasks[shell.task_id]
            assert task.session_id is None and not task.transition
            assert "3" * 32 not in registry._start_responses
        finally:
            release.set()
            worker.join(5)
        assert not worker.is_alive()
        first, = starts
        _wait_terminal(service._dispatcher, first.session_id)
        assert not service._lifecycle._admissions
        retry = competing_start("4" * 32)
        assert retry.task_id == shell.task_id and retry.session_id != first.session_id
        _wait_terminal(service._dispatcher, retry.session_id)
        registry.begin_close()


def test_database_maintenance_refuses_task_starts_definitively(tmp_path):
    from namisync.db.claims import hold_maintenance_claims
    from namisync.workflows import LocationCandidate

    root, source, target = tmp_path / "files", tmp_path / "source", tmp_path / "target"
    for folder in (root, source, target):
        folder.mkdir()
    (root / "one.bin").write_bytes(b"inventory bytes")
    (source / "one.txt").write_text("execution bytes", encoding="utf-8")
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    refused = "^database maintenance is in progress$"
    with NamiSyncService(ledger, history) as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, drain_wait=0.1)
        ids = iter(f"{index:032x}" for index in range(100, 200))

        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            _drain_until_record(registry, start.task_id, start.session_id, ids)
            registry.release_terminal_session(start.task_id, start.session_id)

        def unchanged(task_id, session_id, request_id):
            task = registry._tasks[task_id]
            assert (task.session_id, task.request_id) == (session_id, request_id)
            assert not task.transition and task.session_released
            assert service._lifecycle._admissions == {}

        # Setup inventory: refused, then the same blank task starts normally.
        shell = registry.create_task_shell(next(ids))
        with hold_maintenance_claims(ledger, history):
            with pytest.raises(TaskDatabaseMaintenanceError, match=refused):
                registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
                    command_id=next(ids), wire_intent=("inventory", str(root)))
        assert registry._tasks[shell.task_id].session_id is None
        first = registry.start_setup_inventory(shell.task_id, LocationCandidate.literal(str(root)),
            command_id=next(ids), wire_intent=("inventory", str(root)))
        finish(first)
        summary = registry.open_inventory_view(first.task_id)

        # Refresh and integrity: refused with the released publication intact.
        with hold_maintenance_claims(ledger, history):
            with pytest.raises(TaskDatabaseMaintenanceError, match=refused):
                registry.refresh_inventory(first.task_id, first.request_id,
                    expected_revision=summary["view_revision"], node_id=None,
                    command_id=next(ids), wire_intent=("refresh",))
            with pytest.raises(TaskDatabaseMaintenanceError, match=refused):
                registry.start_inventory_integrity(first.task_id, first.request_id,
                    expected_revision=summary["view_revision"], mode="baseline",
                    accept_current_evidence=False, command_id=next(ids), wire_intent=("baseline",))
        unchanged(first.task_id, first.session_id, first.request_id)
        assert registry.open_inventory_view(first.task_id)["view_revision"] == summary["view_revision"]
        baseline = registry.start_inventory_integrity(first.task_id, first.request_id,
            expected_revision=summary["view_revision"], mode="baseline",
            accept_current_evidence=False, command_id=next(ids), wire_intent=("baseline",))
        finish(baseline)

        # Execution: refused, and service and plan view both keep the selection in review.
        planned = _start(registry, next(ids), source=str(source), target=str(target),
            options=registry.read_setup_options())
        finish(planned)
        with hold_maintenance_claims(ledger, history):
            with pytest.raises(TaskDatabaseMaintenanceError, match=refused):
                registry.start_execution(planned.task_id, request_id=planned.request_id,
                    expected_revision=0, destructive_acknowledged=False,
                    command_id=next(ids), wire_intent=("execute",))
        unchanged(planned.task_id, planned.session_id, planned.request_id)
        assert registry._tasks[planned.task_id].execution_session_id is None
        _, selection, _, _ = service.get_plan_projection(planned.request_id)
        assert (selection.state, selection.revision) == ("reviewing", 0)
        view = registry.open_plan_view(planned.task_id)
        assert (view["selection_state"], view["selection_revision"]) == ("reviewing", 0)
        assert not (target / "one.txt").exists()
        execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
            expected_revision=0, destructive_acknowledged=False,
            command_id=next(ids), wire_intent=("execute",))
        finish(execution)
        assert (target / "one.txt").read_text(encoding="utf-8") == "execution bytes"


def test_plan_reviewed_before_a_ledger_replacement_is_refused_at_start(tmp_path):
    from _db_fixtures import replace_ledger_instance

    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one.txt").write_text("reviewed bytes", encoding="utf-8")
    ledger = tmp_path / "ledger.db"
    with NamiSyncService(ledger, tmp_path / "history.db") as service:
        service.initialize_database_contracts()
        registry = _make_registry(service, drain_wait=0.1)
        ids = iter(f"{index:032x}" for index in range(100, 200))

        def finish(start):
            _wait_terminal(service._dispatcher, start.session_id)
            updates = _drain_until_record(registry, start.task_id, start.session_id, ids)
            registry.release_terminal_session(start.task_id, start.session_id)
            return updates

        planned = _start(registry, next(ids), source=str(source), target=str(target),
            options=registry.read_setup_options())
        finish(planned)
        # A CLI restore while the plan waits in review.
        replace_ledger_instance(ledger)
        execution = registry.start_execution(planned.task_id, request_id=planned.request_id,
            expected_revision=0, destructive_acknowledged=False,
            command_id=next(ids), wire_intent=("execute",))
        terminal = next(update.record for update in finish(execution)
                        if type(update) is TaskRecordUpdateView)
        retained = registry.open_plan_view(planned.task_id)

    assert terminal.state == "refused"
    assert retained["selection_state"] == "committed"
    assert retained["execution"]["result"].disposition == "unrun"
    assert retained["execution"]["refusal"] == {"origin": "commitment", "codes": []}
    assert list(target.iterdir()) == []


def _capabilities(snapshot: dict[str, object]) -> tuple[object, ...]:
    return (
        snapshot["session_progress"], snapshot["can_pause"],
        snapshot["can_resume"], snapshot["can_stop"],
    )


@pytest.mark.parametrize(
    ("kind", "can_pause"),
    ((PLAN_KIND, False), (INVENTORY_KIND, False), (EXECUTION_KIND, True)),
)
def test_running_snapshot_offers_pause_only_for_a_pausable_kind(
    kind: str, can_pause: bool,
) -> None:
    registry, _ = _registry()
    start = _start(registry)
    registry._tasks[start.task_id].session_kind = kind

    drained = registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    assert drained.updates[0].event.body["state"] == "running"
    assert _capabilities(drained.snapshot) == ("continuation", can_pause, False, True)


class _LostRunningService(_Service):
    """Delivers early states, then recovers past a Gap that swallowed RUNNING."""

    def __init__(self, states, tail) -> None:
        super().__init__()
        self.states = states
        self.tail = tail
        self.reobserve_result = replace(
            _record(terminal=False, kind=EXECUTION_KIND, supports_pause=True),
            state="running", started_at="2026-01-01T00:00:01+00:00",
        )

    def start_plan(self, source, target, **kwargs):
        self.sink = kwargs["observation_sink"]
        for sequence, state in enumerate(self.states, start=1):
            self.sink(_execution_event(SESSION, sequence, StateChanged(state)))
        return PlanSession(REQUEST, SESSION)

    def reobserve(self, session_id, sink, from_sequence):
        self.reobserve_calls.append((session_id, sink, from_sequence))
        sink(_execution_event(SESSION, 400, Gap(from_sequence)))
        for sequence, state in self.tail:
            sink(_execution_event(SESSION, sequence, StateChanged(state)))
        return self.reobserve_result


@pytest.mark.parametrize(
    ("states", "tail", "lifecycle", "expected"),
    (
        # First run: the Gap lost RUNNING after PENDING.
        ((SessionState.PENDING,), (), "running", ("continuation", True, False, True)),
        # Released run: the Gap lost RUNNING after the resumed PENDING.
        (
            (SessionState.PENDING, SessionState.RUNNING, SessionState.PAUSING,
             SessionState.PAUSED, SessionState.PENDING),
            (), "running", ("continuation", True, False, True),
        ),
        # A state change after the record read still wins over the record.
        (
            (SessionState.PENDING,), ((401, SessionState.PAUSING), (402, SessionState.PAUSED)),
            "paused", ("continuation", False, True, True),
        ),
    ),
)
def test_recovery_adopts_the_session_record_beneath_the_replayed_tail(
    states, tail, lifecycle, expected,
) -> None:
    service = _LostRunningService(states, tail)
    registry, _ = _registry(service)
    start = _start(registry)
    registry._tasks[start.task_id].session_kind = EXECUTION_KIND
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)

    recovered = registry.drain(
        start.task_id, SESSION, "5" * 32, replay_from=len(states) + 1,
    )

    assert recovered.updates[0].event.body_type == "Gap"
    # Recovery alone brings the wire lifecycle to the record's state.
    assert recovered.snapshot["lifecycle_state"] == lifecycle
    assert _capabilities(recovered.snapshot) == expected
