"""The desktop's live audit warning over a real dispatcher, service and registry.

The session's audit pump keeps the degraded fact; its stream exposes it and the
desktop task observer latches it into the task snapshot. The warning is
advisory: no terminal lifecycle state or result ever shows it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Event
from time import monotonic

import pytest

from namisync.core.events import PhaseChanged, StateChanged
from namisync.core.evidence import RecordingStatus
from namisync.core.session import OperationResult, SessionState
from namisync.dispatcher import Dispatcher, PreparedSession, WorkflowRegistration
from namisync.interfaces import service as service_module
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.session_observer import SessionObserver
from namisync.interfaces.task_port import TaskObservationSink
from namisync.interfaces.web import drain as drain_module
from namisync.interfaces.web.task_snapshot import TaskPresentationState
from namisync.workflows import PLAN_KIND
from tests.interfaces.web._drain_fixtures import (
    _make_registry,
    _release_terminal,
    _start,
    _wait_terminal,
    _wait_terminal_snapshot,
)


_TERMINAL = frozenset({"completed", "failed", "canceled", "refused"})


class _Audit:
    """A History stand-in that fails where the scenario places the failure."""

    def __init__(
        self, *, fail_first_event: bool = False, gate: Event | None = None,
        fail_finalize: bool = False, fail_close: bool = False,
    ) -> None:
        self.fail_first_event = fail_first_event
        self.gate = gate
        self.fail_finalize = fail_finalize
        self.fail_close = fail_close

    def on_event(self, envelope) -> RecordingStatus:
        if self.fail_first_event and isinstance(envelope.body, PhaseChanged):
            if self.gate is not None:
                assert self.gate.wait(10)
            raise OSError("history write failed")
        return RecordingStatus.OK

    def flush(self) -> None:
        pass

    def finalize(self, _result: OperationResult) -> RecordingStatus:
        if self.fail_finalize:
            raise OSError("history finalize failed")
        return RecordingStatus.OK

    def close(self) -> None:
        if self.fail_close:
            raise OSError("history close failed")


@dataclass
class _Run:
    """Emits one phase, stays quiet until released, optionally floods, ends."""

    flood: int = 0
    entered: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)
    flood_done: Event = field(default_factory=Event)
    finish: Event = field(default_factory=Event)

    def run(self, context):
        context.emit(PhaseChanged("execute"))
        self.entered.set()
        while not self.release.wait(0.01):
            context.checkpoint()
        for index in range(self.flood):
            context.emit(PhaseChanged(f"phase-{index}"))
        self.flood_done.set()
        while not self.finish.wait(0.01):
            context.checkpoint()
        return OperationResult(SessionState.COMPLETED)

    def snapshot(self) -> object:
        return "live-audit"


@pytest.fixture
def notices(monkeypatch: pytest.MonkeyPatch) -> list[tuple[TaskPresentationState, TaskPresentationState]]:
    """Every latch the registry applied, as (before, after)."""

    calls: list[tuple[TaskPresentationState, TaskPresentationState]] = []
    original = TaskPresentationState.note_audit_degraded

    def spy(state: TaskPresentationState) -> TaskPresentationState:
        latched = original(state)
        calls.append((state, latched))
        return latched

    monkeypatch.setattr(TaskPresentationState, "note_audit_degraded", spy)
    return calls


def _assert_never_live_after_terminal(notices) -> None:
    for before, after in notices:
        if (before.lifecycle_state in _TERMINAL or before.terminal_observed
                or before.session_state != "active"):
            assert after.revision == before.revision
            assert after.snapshot()["live_audit_degraded"] is False


def _snapshot_until(registry, start, predicate, *, timeout: float = 5.0) -> dict[str, object]:
    revision = None
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        snapshot = registry.read_task_snapshot(start.task_id, start.session_id, after_revision=revision)
        if predicate(snapshot):
            return snapshot
        revision = snapshot["revision"]
    raise AssertionError("the expected task snapshot was not observed")


def _live(snapshot: dict[str, object]) -> bool:
    return snapshot["live_audit_degraded"] is True


@pytest.fixture
def composition(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """Start one Setup plan on a real Dispatcher with the given audit and run."""

    opened: list[tuple[NamiSyncService, object]] = []

    def start(audit: _Audit, run: _Run, **dispatcher_options):
        dispatcher = Dispatcher(
            {PLAN_KIND: WorkflowRegistration(lambda _: PreparedSession("live-audit"), lambda _: run)},
            audit_observer_factory=lambda _record: audit,
            **dispatcher_options,
        )
        monkeypatch.setattr(service_module, "_dispatcher", lambda _runtime: dispatcher)
        source, target = tmp_path / "source", tmp_path / "target"
        source.mkdir()
        target.mkdir()
        service = NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db")
        registry = _make_registry(service, snapshot_wait=0.1)
        opened.append((service, registry))
        started = _start(registry, source=str(source), target=str(target),
                         options=registry.read_setup_options())
        assert run.entered.wait(5)
        return dispatcher, service, registry, started

    yield start
    for service, registry in opened:
        registry.begin_close()
        assert service.close(timeout=5).complete


def _finish(run: _Run) -> None:
    run.release.set()
    run.finish.set()


def test_audit_failing_while_the_run_is_quiet_warns_without_another_event(composition, notices) -> None:
    gate = Event()
    run = _Run()
    dispatcher, _service, registry, start = composition(_Audit(fail_first_event=True, gate=gate), run)
    try:
        quiet = _snapshot_until(registry, start, lambda value: value["phase"] == "execute")
        assert not _live(quiet)
        assert not dispatcher._hubs[start.session_id].audit_degraded

        detected_from = monotonic()
        gate.set()
        warned = _snapshot_until(registry, start, _live)

        # Detected by the observer's interval re-check, not by a domain event.
        assert monotonic() - detected_from < 4
        assert warned["revision"] == quiet["revision"] + 1
        assert warned["phase"] == "execute" and warned["lifecycle_state"] == "running"
        _finish(run)
        final = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
    finally:
        _finish(run)
    assert final["terminal_result"]["audit"] == "degraded"
    assert not _live(final)
    _assert_never_live_after_terminal(notices)


def test_observer_that_subscribes_after_degradation_warns(composition, monkeypatch, notices) -> None:
    gate = Event()
    run = _Run()
    offer = drain_module._TaskState._offer
    lost = Event()

    def lose_first_phase(task, generation, update):
        if getattr(update, "body_type", None) == "PhaseChanged" and not lost.is_set():
            lost.set()
            raise RuntimeError("observer delivery failed")
        offer(task, generation, update)

    monkeypatch.setattr(drain_module._TaskState, "_offer", lose_first_phase)
    dispatcher, _service, registry, start = composition(_Audit(fail_first_event=True, gate=gate), run)
    task = registry._tasks[start.task_id]
    try:
        with task.condition:
            assert task.condition.wait_for(lambda: task.observer_failed, timeout=5)
        gate.set()
        deadline = monotonic() + 5
        while not dispatcher._hubs[start.session_id].audit_degraded:
            assert monotonic() < deadline
            Event().wait(0.005)
        assert notices == []

        # The next read reattaches; the replacement subscription reports the
        # fact it finds, not an event that announced it.
        warned = _snapshot_until(registry, start, _live)
        assert warned["loss_count"] >= 1
        assert [after.snapshot()["live_audit_degraded"] for _before, after in notices] == [True]
    finally:
        _finish(run)
    final = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
    assert final["terminal_result"]["audit"] == "degraded" and not _live(final)


def test_subscription_opened_after_degradation_reports_it_before_any_event() -> None:
    run = _Run()
    audit = _Audit(fail_first_event=True)
    dispatcher = Dispatcher(
        {PLAN_KIND: WorkflowRegistration(lambda _: PreparedSession("late"), lambda _: run)},
        audit_observer_factory=lambda _record: audit,
    )
    observer = SessionObserver(dispatcher)
    session_id = str(dispatcher.submit(PLAN_KIND, "late"))
    try:
        assert run.entered.wait(5)
        deadline = monotonic() + 5
        while not dispatcher._hubs[session_id].audit_degraded:
            assert monotonic() < deadline
            Event().wait(0.005)
        order: list[str] = []
        reported = Event()

        def degraded(observed: str) -> None:
            order.append(f"audit:{observed == session_id}")
            reported.set()

        sink = TaskObservationSink(
            lambda update: order.append(getattr(update, "body_type", "record")),
            lambda _record: None, lambda _session: order.append("fail"), degraded,
        )
        observer.observe(session_id, sink)
        assert reported.wait(5)
        _finish(run)
        observer.wait(session_id)
        assert order[0] == "audit:True"
        assert order.count("audit:True") == 1 and "fail" not in order
        assert order[-2:] == ["Terminal", "record"]
    finally:
        _finish(run)
        observer.close()
        assert dispatcher.shutdown().complete


def test_warning_survives_ejection_and_resubscription(composition, monkeypatch, notices) -> None:
    run = _Run(flood=199)
    replacements: list[int | None] = []
    dispatcher, service, registry, start = composition(
        _Audit(fail_first_event=True), run, audit_capacity=512,
    )
    subscribe = dispatcher.subscribe

    def record_subscription(session_id, from_seq=None):
        replacements.append(from_seq)
        return subscribe(session_id, from_seq)

    monkeypatch.setattr(dispatcher, "subscribe", record_subscription)
    task = registry._tasks[start.task_id]
    try:
        _snapshot_until(registry, start, _live)
        original = service._observer._subscriptions[start.session_id].stream
        # Hold the task so the observer stalls on its next offer while the
        # workflow floods past the subscriber bound.
        with task.condition:
            run.release.set()
            assert run.flood_done.wait(10)
            assert original.ejected
        resumed = _snapshot_until(
            registry, start, lambda value: value["phase"] == "phase-198" and value["gap_first_missed_seq"] is not None,
        )
        assert replacements and all(from_seq is not None for from_seq in replacements)
        assert _live(resumed)
    finally:
        _finish(run)
    final = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
    assert final["terminal_result"]["audit"] == "degraded" and not _live(final)
    _assert_never_live_after_terminal(notices)


def test_audit_failing_during_finalization_reports_only_in_the_terminal_result(
    composition, notices,
) -> None:
    run = _Run()
    dispatcher, _service, registry, start = composition(_Audit(fail_finalize=True), run)
    try:
        running = _snapshot_until(registry, start, lambda value: value["phase"] == "execute")
        assert not _live(running)
    finally:
        _finish(run)
    final = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
    assert final["terminal_result"]["audit"] == "degraded"
    assert not _live(final)
    assert all(after.snapshot()["live_audit_degraded"] is False for _before, after in notices)
    _assert_never_live_after_terminal(notices)


def test_cancel_after_degradation_shows_cancellation_and_degraded_audit(composition, notices) -> None:
    run = _Run()
    _dispatcher, service, registry, start = composition(_Audit(fail_first_event=True), run)
    try:
        _snapshot_until(registry, start, _live)
        assert service.cancel(start.session_id).accepted
        final = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
    finally:
        _finish(run)
    assert final["session_state"] == "canceled"
    assert final["terminal_result"]["canceled"] is True
    assert final["terminal_result"]["audit"] == "degraded"
    assert not _live(final)
    _assert_never_live_after_terminal(notices)


def test_close_failure_after_successful_finalization_never_warns_after_the_terminal_state(
    composition, monkeypatch, notices,
) -> None:
    run = _Run()
    holder: dict[str, object] = {}
    offer = drain_module._TaskState._offer

    def hold_terminal_state(task, generation, update):
        # Deliver the terminal state only once the failing close has set the
        # pump's fact, so the observer's next check finds it before Terminal.
        if (getattr(update, "body_type", None) == "StateChanged"
                and update.body["state"] in _TERMINAL):
            hub = holder["dispatcher"]._hubs[update.session_id]
            deadline = monotonic() + 5
            while not hub.audit_degraded:
                assert monotonic() < deadline
                Event().wait(0.005)
        offer(task, generation, update)

    monkeypatch.setattr(drain_module._TaskState, "_offer", hold_terminal_state)
    dispatcher, _service, registry, start = composition(_Audit(fail_close=True), run)
    holder["dispatcher"] = dispatcher
    try:
        running = _snapshot_until(registry, start, lambda value: value["phase"] == "execute")
        assert not _live(running)
    finally:
        _finish(run)
    final = _wait_terminal_snapshot(registry, start.task_id, start.session_id)
    assert final["terminal_result"]["audit"] == "ok"
    assert not _live(final)
    assert notices, "the observer did not report the close failure's fact"
    assert all(before.lifecycle_state in _TERMINAL for before, _after in notices)
    _assert_never_live_after_terminal(notices)


def test_new_run_on_the_same_task_starts_without_the_old_warning(tmp_path, notices) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "copy.txt").write_text("copy", encoding="utf-8")
    service = NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db")
    dispatcher = service._dispatcher
    history = dispatcher._audit_factory

    class FailingHistory:
        # Fails every event; delegates the rest to History when it observes.
        def __init__(self, observer) -> None:
            self._observer = observer

        def on_event(self, _envelope) -> RecordingStatus:
            raise OSError("history write failed")

        def flush(self) -> None:
            if self._observer is not None:
                self._observer.flush()

        def finalize(self, result: OperationResult) -> RecordingStatus:
            return RecordingStatus.OK if self._observer is None else self._observer.finalize(result)

        def close(self) -> None:
            if self._observer is not None:
                self._observer.close()

    def plan_audit_fails(record):
        observer = history(record)
        return FailingHistory(observer) if record.kind == PLAN_KIND else observer

    dispatcher._audit_factory = plan_audit_fails
    registry = _make_registry(service, snapshot_wait=0.1)
    try:
        planned = _start(registry, source=str(source), target=str(target),
                         options=registry.read_setup_options())
        _wait_terminal(dispatcher, planned.session_id)
        plan = _wait_terminal_snapshot(registry, planned.task_id, planned.session_id)
        assert plan["terminal_result"]["audit"] == "degraded"
        _release_terminal(registry, planned.task_id, planned.session_id)
        registry.open_plan_view(planned.task_id)
        execution = registry.start_execution(
            planned.task_id, request_id=planned.request_id, expected_revision=0,
            destructive_acknowledged=False, command_id="5" * 32,
            wire_intent=(planned.task_id, planned.request_id, 0, False),
        )
        assert execution.task_id == planned.task_id
        first = registry.read_task_snapshot(execution.task_id, execution.session_id, after_revision=None)
        assert not _live(first)
        _wait_terminal(dispatcher, execution.session_id)
        final = _wait_terminal_snapshot(registry, execution.task_id, execution.session_id)
        assert final["terminal_result"]["audit"] == "ok" and not _live(final)
        assert all(before.session_id == planned.session_id for before, _after in notices)
    finally:
        registry.begin_close()
        assert service.close(timeout=5).complete
