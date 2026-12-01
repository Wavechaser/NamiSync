from __future__ import annotations

from dataclasses import replace

import pytest

from namisync.core.events import ItemOutcome, PhaseChanged, Progress
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import ItemRecordingReason
from namisync.core.integrity import (
    IntegrityOutcome,
    IntegrityReason,
    IntegrityResult,
    RecordDisposition,
)
from namisync.core.planning import OperationKind
from namisync.interfaces.web.drain import DrainBusyError, TaskRegistry
from namisync.interfaces.task_port import TaskUnavailableError
from namisync.workflows import EXECUTION_KIND, PLAN_KIND
from namisync.workflows.views import SessionEventView
from tests.interfaces.web._drain_fixtures import (
    DRAIN,
    SESSION,
    _ManualClock,
    _Service,
    _event,
    _execution_event,
    _make_registry,
    _progress_wait,
    _record,
    _registry,
    _start,
)


def _wake_task(registry: TaskRegistry, task_id: str) -> None:
    task = registry._tasks[task_id]
    with task.condition:
        task.condition.notify_all()


def test_br_g_33_progress_linger_default_and_constructor_boundary() -> None:
    assert _make_registry(_Service())._progress_linger == 0.150
    assert _make_registry(_Service(), progress_linger=1)._progress_linger == 1.0
    for value in (True, False, None, "0.150"):
        with pytest.raises(TypeError, match="progress linger"):
            _make_registry(_Service(), progress_linger=value)
    invalid_numbers = (
        0.0,
        -0.001,
        float("nan"),
        float("inf"),
        float("-inf"),
    )
    for value in invalid_numbers:
        with pytest.raises(ValueError, match="positive and finite"):
            _make_registry(_Service(), progress_linger=value)


def test_br_g_33_progress_only_linger_has_one_fixed_cadence_deadline() -> None:
    with _progress_wait() as waiting:
        waiting.clock.advance_to(9.0)
        waiting.service.sink(_event(3, "Progress"))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        assert not waiting.done.is_set()

        waiting.clock.advance_to(10.0)
        waiting.service.sink(_event(4, "Progress"))
        result = waiting.finish()

        assert [update.event.sequence for update in result.updates] == [4]


def test_br_g_33_first_progress_may_wait_the_full_default_linger() -> None:
    with _progress_wait(
        progress_linger=0.150,
        progress_sequence=None,
    ) as waiting:
        waiting.clock.advance_to(1.0)
        waiting.service.sink(_event(2, "Progress"))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)

        waiting.clock.advance_to(1.149)
        _wake_task(waiting.registry, waiting.task_id)
        waiting.clock.wait_for_calls(waiting.baseline_calls + 4)
        assert not waiting.done.is_set()

        waiting.clock.advance_to(1.150)
        _wake_task(waiting.registry, waiting.task_id)
        result = waiting.finish()

        assert [update.event.sequence for update in result.updates] == [2]


def test_br_g_33_prequeued_progress_keeps_its_first_availability_deadline() -> None:
    clock = _ManualClock()
    registry, service = _registry(
        clock=clock,
        drain_wait=25.0,
        progress_linger=0.150,
    )
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    service.sink(_event(2, "Progress"))

    clock.advance_to(0.151)
    drained = registry.drain(
        start.task_id,
        SESSION,
        "5" * 32,
        replay_from=None,
    )

    assert [update.event.sequence for update in drained.updates] == [2]


def test_br_g_33_progress_linger_starts_at_availability_and_keeps_outer_cap() -> None:
    with _progress_wait(
        drain_wait=12.0,
        progress_linger=10.0,
        progress_sequence=None,
    ) as waiting:
        waiting.clock.advance_to(5.0)
        waiting.service.sink(_event(2, "Progress"))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)

        waiting.clock.advance_to(10.0)
        _wake_task(waiting.registry, waiting.task_id)
        waiting.clock.wait_for_calls(waiting.baseline_calls + 4)
        assert not waiting.done.is_set()

        waiting.clock.advance_to(12.0)
        _wake_task(waiting.registry, waiting.task_id)
        result = waiting.finish()

        assert [update.event.sequence for update in result.updates] == [2]


@pytest.mark.parametrize(
    "body_type",
    ["StateChanged", "Gap", "Terminal"],
)
def test_br_g_33_reliable_events_bypass_progress_linger(body_type: str) -> None:
    with _progress_wait() as waiting:
        waiting.service.sink(_event(3, body_type))
        result = waiting.finish()

        assert [
            (update.event.sequence, update.event.body_type)
            for update in result.updates
        ] == [(2, "Progress"), (3, body_type)]


def _copy_result(sequence: int, **changes: object) -> SessionEventView:
    body = ItemOutcome(f"{sequence:032x}", OperationKind.COPY,
                       f"file-{sequence}", Outcome.SUCCEEDED)
    return _execution_event(SESSION, sequence, replace(body, **changes))


def _integrity_result(sequence: int, **changes: object) -> SessionEventView:
    body = IntegrityOutcome(
        f"{sequence:032x}", str(sequence), "1", f"file-{sequence}",
        IntegrityResult.VERIFIED, record_disposition=RecordDisposition.APPLIED,
    )
    return _execution_event(SESSION, sequence, replace(body, **changes))


@pytest.mark.parametrize("session_kind,phase,result", [
    pytest.param("baseline", "baseline", IntegrityResult.BASELINED, id="baseline"),
    pytest.param("verify", "verify", IntegrityResult.BASELINED, id="verify-unattested"),
    pytest.param("verify", "verify", IntegrityResult.VERIFIED, id="verify-attested"),
    pytest.param("rebaseline", "rebaseline", IntegrityResult.BASELINED, id="rebaseline"),
    pytest.param(EXECUTION_KIND, "verify", IntegrityResult.VERIFIED, id="linked-verify"),
])
def test_integrity_result_collection_has_one_fixed_25ms_deadline(
    session_kind, phase, result,
) -> None:
    with _progress_wait(progress_sequence=None) as waiting:
        waiting.registry._tasks[waiting.task_id].session_kind = session_kind
        waiting.clock.advance_to(1.0)
        waiting.service.sink(_integrity_result(2, phase=phase, result=result))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        assert not waiting.done.is_set()

        waiting.clock.advance_to(1.020)
        waiting.service.sink(_integrity_result(
            3, phase=phase, result=result, record_disposition=RecordDisposition.NOOP,
        ))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 4)
        assert not waiting.done.is_set()
        waiting.service.sink(_execution_event(SESSION, 4, Progress(phase, 2, 3, 0, None, None)))

        waiting.clock.advance_to(1.025)
        _wake_task(waiting.registry, waiting.task_id)
        assert [
            (update.event.sequence, update.event.body_type)
            for update in waiting.finish().updates
        ] == [(2, "IntegrityOutcome"), (3, "IntegrityOutcome"), (4, "Progress")]


@pytest.mark.parametrize("successor", [
    pytest.param(_event(3, "StateChanged"), id="control"),
    pytest.param(_execution_event(SESSION, 3, PhaseChanged("verify")), id="phase"),
    pytest.param(_event(3, "Gap"), id="gap"),
    pytest.param(_event(3, "Terminal"), id="terminal-event"),
    pytest.param(_record(kind="verify", supports_pause=True), id="terminal-record"),
    pytest.param(_integrity_result(3, result=IntegrityResult.ERROR), id="failure"),
    pytest.param(_integrity_result(3, reason=IntegrityReason.RECORDING_ERROR), id="reason"),
    pytest.param(_integrity_result(3, detail=""), id="detail"),
    pytest.param(_integrity_result(3, detail_omitted_count=1), id="omitted-detail"),
    pytest.param(_integrity_result(3, recording=RecordingStatus.DEGRADED), id="degraded"),
    pytest.param(_integrity_result(3, record_disposition=None), id="no-disposition"),
    pytest.param(_integrity_result(3, record_disposition=RecordDisposition.STALE), id="stale"),
    pytest.param(_integrity_result(3, record_disposition=RecordDisposition.CONFLICT), id="conflict"),
])
def test_nonordinary_results_bypass_integrity_collection(successor) -> None:
    with _progress_wait(progress_sequence=None) as waiting:
        waiting.registry._tasks[waiting.task_id].session_kind = "verify"
        first = _integrity_result(2)
        waiting.service.sink(first)
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        assert not waiting.done.is_set()

        waiting.service.sink(successor)
        updates = waiting.finish().updates
        assert updates[0].event == first
        assert (updates[1].event if type(successor) is SessionEventView
                else updates[1].record) == successor
        assert waiting.clock() == 0.0


@pytest.mark.parametrize("session_kind,event", [
    pytest.param(PLAN_KIND, _integrity_result(2), id="unowned"),
    pytest.param("verify", _integrity_result(
        2, phase="baseline", result=IntegrityResult.BASELINED), id="wrong-mode"),
    pytest.param("baseline", _integrity_result(2, phase="baseline"), id="verified-baseline"),
    pytest.param(EXECUTION_KIND, _integrity_result(
        2, result=IntegrityResult.BASELINED), id="linked-baselined"),
    pytest.param(EXECUTION_KIND, _integrity_result(
        2, row_id=None, location_id=None), id="unrecorded-linked"),
])
def test_integrity_results_outside_owned_success_bypass_collection(session_kind, event) -> None:
    with _progress_wait(progress_sequence=None) as waiting:
        waiting.registry._tasks[waiting.task_id].session_kind = session_kind
        waiting.service.sink(event)
        assert waiting.finish().updates[0].event == event
        assert waiting.clock() == 0.0


def test_copy_result_collection_has_one_fixed_25ms_deadline() -> None:
    with _progress_wait(progress_sequence=None) as waiting:
        waiting.registry._tasks[waiting.task_id].session_kind = EXECUTION_KIND
        waiting.clock.advance_to(1.0)
        waiting.service.sink(_copy_result(2))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        assert not waiting.done.is_set()
        waiting.clock.advance_to(1.020)
        waiting.service.sink(_copy_result(3))
        waiting.service.sink(_event(4, "Progress"))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 4)
        assert not waiting.done.is_set()
        waiting.clock.advance_to(1.025)
        _wake_task(waiting.registry, waiting.task_id)
        result = waiting.finish()
        assert [update.event.sequence for update in result.updates] == [2, 3, 4]


@pytest.mark.parametrize("successor", [
    _event(3, "StateChanged"), _event(3, "Gap"), _event(3, "Terminal"),
    _record(), _copy_result(3, kind=OperationKind.UPDATE),
    _copy_result(3, outcome=Outcome.FAILED, reason="io-error"),
    _copy_result(3, detail_omitted_count=1),
    _copy_result(3, detail={"durability_warnings": ("parent flush unsupported",)}),
    _copy_result(3, recording=RecordingStatus.DEGRADED,
                 recording_reason=ItemRecordingReason.RECORD_WRITE_FAILED),
])
def test_nonordinary_results_bypass_copy_collection(successor) -> None:
    with _progress_wait(progress_sequence=None) as waiting:
        waiting.registry._tasks[waiting.task_id].session_kind = EXECUTION_KIND
        waiting.service.sink(_copy_result(2))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        waiting.service.sink(successor)
        result = waiting.finish()
        assert result.updates[0].event.sequence == 2
        assert len(result.updates) == 2
        assert waiting.clock() == 0.0


@pytest.fixture(params=[
    pytest.param((EXECUTION_KIND, _copy_result), id="copy"),
    pytest.param(("verify", _integrity_result), id="ordinary-verify"),
])
def collectable_result(request):
    return request.param


def test_full_reliable_queue_bypasses_result_collection_without_loss(collectable_result) -> None:
    session_kind, make_result = collectable_result
    with _progress_wait(progress_sequence=None) as waiting:
        waiting.registry._tasks[waiting.task_id].session_kind = session_kind
        for sequence in range(2, 66):
            waiting.service.sink(make_result(sequence))
        result = waiting.finish()
        assert [update.event.sequence for update in result.updates] == list(range(2, 66))
        assert waiting.clock() == 0.0


def test_result_collection_keeps_outer_drain_deadline(collectable_result) -> None:
    session_kind, make_result = collectable_result
    with _progress_wait(drain_wait=1.0, progress_sequence=None) as waiting:
        waiting.registry._tasks[waiting.task_id].session_kind = session_kind
        waiting.clock.advance_to(0.990)
        waiting.service.sink(make_result(2))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        waiting.clock.advance_to(1.0)
        _wake_task(waiting.registry, waiting.task_id)
        assert waiting.finish().updates[0].event.sequence == 2


def test_result_collection_supersession_and_shutdown_leave_reliable_queue_intact(collectable_result) -> None:
    session_kind, make_result = collectable_result
    with _progress_wait(progress_sequence=None) as waiting:
        task = waiting.registry._tasks[waiting.task_id]
        task.session_kind = session_kind
        waiting.service.sink(make_result(2))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        with pytest.raises(DrainBusyError):
            waiting.registry.drain(waiting.task_id, SESSION, "6" * 32,
                                   replay_from=None)
        assert waiting.finish().updates == ()
        assert [update.sequence for update in task.queue] == [2]
        assert waiting.clock() == 0.0
    with _progress_wait(progress_sequence=None) as waiting:
        task = waiting.registry._tasks[waiting.task_id]
        task.session_kind = session_kind
        waiting.service.sink(make_result(2))
        waiting.clock.wait_for_calls(waiting.baseline_calls + 3)
        waiting.registry.begin_close()
        assert waiting.done.wait(1)
        waiting.thread.join(1)
        assert len(waiting.errors) == 1
        assert isinstance(waiting.errors[0], TaskUnavailableError)
        assert [update.sequence for update in task.queue] == [2]


def test_copy_results_outside_execution_bypass_collection() -> None:
    clock = _ManualClock()
    registry, service = _registry(clock=clock)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    service.sink(_copy_result(2))
    assert registry.drain(start.task_id, SESSION, "5" * 32,
                          replay_from=None).updates[0].event.sequence == 2
    assert clock() == 0.0


def test_replay_bypasses_result_collection(collectable_result) -> None:
    session_kind, make_result = collectable_result
    clock = _ManualClock()

    class Service(_Service):
        def reobserve(self, session_id, sink, from_sequence):
            sink(make_result(from_sequence))
            return self.reobserve_result

    service = Service()
    registry, _ = _registry(service, clock=clock)
    start = _start(registry)
    registry.drain(start.task_id, SESSION, DRAIN, replay_from=None)
    registry._tasks[start.task_id].session_kind = session_kind
    recovered = registry.drain(start.task_id, SESSION, "5" * 32, replay_from=2)
    assert recovered.updates[0].event.sequence == 2
    assert clock() == 0.0


def test_br_g_33_terminal_record_bypasses_progress_linger() -> None:
    with _progress_wait() as waiting:
        terminal = _record()
        waiting.service.sink(terminal)
        result = waiting.finish()

        assert [update.update_type for update in result.updates] == [
            "event",
            "record",
        ]
        assert result.updates[1].record == terminal
        assert (
            waiting.registry._tasks[waiting.task_id].delivered_terminal_record
            == terminal
        )
