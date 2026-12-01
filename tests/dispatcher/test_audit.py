from __future__ import annotations

from threading import Event
from weakref import ref

import pytest

from namisync.core.evidence import RecordingStatus
from namisync.core.events import PhaseChanged
from namisync.core.session import (
    Disposition,
    OperationResult,
    ResourceId,
    SessionState,
    StoredSessionRecord,
)
from namisync.dispatcher import Dispatcher, SessionAdmissionRefused, SessionNotTerminal
from tests.dispatcher._dispatcher_fixtures import (
    RecordingSessionStore,
    assert_stored_record_matches,
    completed,
    registration,
    wait_for,
)


def test_queued_discard_is_finalized_by_audit_before_explicit_close() -> None:
    finalized = Event()
    observed_results = []

    class Audit:
        def on_event(self, envelope) -> RecordingStatus:
            return RecordingStatus.OK

        def flush(self):
            pass

        def finalize(self, result) -> RecordingStatus:
            observed_results.append(result)
            finalized.set()
            return RecordingStatus.OK

        def close(self):
            pass

    release = Event()
    entered = Event()

    def run_for(payload):
        if payload == b"first":
            def hold(context):
                entered.set()
                release.wait(2)
                return OperationResult(SessionState.COMPLETED)
            return hold
        return completed

    resource = ResourceId("volume", "discard-audit")
    dispatcher = Dispatcher(
        {"hold": registration(run_for, resources=(resource,))},
        audit_observer_factory=lambda record: Audit(),
    )
    first = dispatcher.submit("hold", b"first")
    second = dispatcher.submit("hold", b"second")
    assert entered.wait(2)
    assert dispatcher.cancel(second).accepted
    wait_for(dispatcher, second, SessionState.CANCELED)
    assert finalized.wait(2)
    discarded = [
        result
        for result in observed_results
        if result.status is SessionState.CANCELED
    ]
    assert discarded and discarded[0].disposition is Disposition.UNRUN
    dispatcher.close(second)
    release.set()
    wait_for(dispatcher, first, SessionState.COMPLETED)
    assert dispatcher.shutdown().complete


def test_observer_failure_degrades_audit_without_rewriting_filesystem_status() -> None:
    class BrokenObserver:
        def on_event(self, envelope):
            raise RuntimeError("history unavailable")

        def flush(self):
            raise RuntimeError("history unavailable")

        def finalize(self, result):
            raise RuntimeError("history unavailable")

        def close(self):
            pass

    def run(context):
        context.emit(PhaseChanged("one"))
        return OperationResult(SessionState.COMPLETED)

    dispatcher = Dispatcher(
        {"observed": registration(lambda payload: run)},
        audit_observer_factory=lambda record: BrokenObserver(),
        audit_timeout=0.05,
    )
    session_id = dispatcher.submit("observed", b"payload")
    record = wait_for(dispatcher, session_id, SessionState.COMPLETED)
    assert record.result is not None
    assert record.result.status is SessionState.COMPLETED
    assert record.result.audit is RecordingStatus.DEGRADED
    assert dispatcher.shutdown().complete


def test_late_history_after_caller_timeout_matches_live_degraded_axis() -> None:
    event_entered = Event()
    release_event = Event()
    finalized = Event()
    retained_results = []

    class LateObserver:
        def on_event(self, envelope) -> RecordingStatus:
            del envelope
            event_entered.set()
            assert release_event.wait(2)
            return RecordingStatus.OK

        def flush(self):
            pass

        def finalize(self, result) -> RecordingStatus:
            retained_results.append(result)
            finalized.set()
            return RecordingStatus.OK

        def close(self):
            pass

    def run(context):
        context.emit(PhaseChanged("one"))
        return OperationResult(SessionState.COMPLETED)

    dispatcher = Dispatcher(
        {"observed": registration(lambda payload: run)},
        audit_observer_factory=lambda record: LateObserver(),
        audit_timeout=0.05,
    )
    session_id = dispatcher.submit("observed", b"payload")
    assert event_entered.wait(2)

    record = wait_for(dispatcher, session_id, SessionState.COMPLETED)

    assert record.result is not None
    assert record.result.audit is RecordingStatus.DEGRADED
    release_event.set()
    assert finalized.wait(2)
    assert retained_results[0].audit is record.result.audit
    assert dispatcher.shutdown().complete


def test_observer_factory_failure_degrades_audit_without_aborting_admission() -> None:
    class PrivateGraph:
        pass

    retained = []
    errors = []
    entered = Event()
    release = Event()

    def unavailable_history(record):
        graph = PrivateGraph()
        retained.append(ref(graph))
        try:
            cause = LookupError("private observer factory cause")
            cause.graph = graph
            raise cause
        except LookupError as cause:
            error = OSError("history database cannot be opened")
            errors.append(error)
            raise error from cause

    def run(context):
        entered.set()
        assert release.wait(2)
        return OperationResult(SessionState.COMPLETED)

    dispatcher = Dispatcher(
        {"observed": registration(lambda payload: run)},
        audit_observer_factory=unavailable_history,
    )
    try:
        session_id = dispatcher.submit("observed", b"payload")
        assert entered.wait(2)
        assert len(retained) == 1
        assert retained[0]() is None
        assert errors[0].__traceback__ is None
        assert errors[0].__cause__ is None
        assert errors[0].__context__ is None
        release.set()
        record = wait_for(dispatcher, session_id, SessionState.COMPLETED)

        assert record.result is not None
        assert record.result.status is SessionState.COMPLETED
        assert record.result.audit is RecordingStatus.DEGRADED
    finally:
        release.set()
        assert dispatcher.shutdown().complete


def test_observer_factory_refusal_refuses_admission_with_nothing_admitted() -> None:
    store = RecordingSessionStore()
    refuse = [True]
    entered = []
    attached = []

    def maintenance_history(record):
        if refuse[0]:
            raise SessionAdmissionRefused("maintenance is in progress; wait, then retry")
        return None

    def attach(session_id, stream):
        attached.append(session_id)
        stream.close()
        return lambda: None

    def run_for(payload):
        def run(context):
            entered.append(payload)
            return OperationResult(SessionState.COMPLETED)

        return run

    dispatcher = Dispatcher(
        {"observed": registration(run_for)},
        store=store,
        audit_observer_factory=maintenance_history,
    )
    try:
        with pytest.raises(SessionAdmissionRefused, match="maintenance is in progress"):
            dispatcher.submit("observed", b"refused", attach=attach)

        assert store.attempted == []
        assert dispatcher.list() == ()
        assert attached == []
        assert not dispatcher._admission_liability_claimed
        assert not dispatcher._admission_cleanups
        assert not dispatcher._pending and not dispatcher._hubs

        refuse[0] = False
        session_id = dispatcher.submit("observed", b"admitted", attach=attach)
        record = wait_for(dispatcher, session_id, SessionState.COMPLETED)
        assert attached == [session_id]
        assert entered == [b"admitted"]
        assert record.result.audit is RecordingStatus.OK
    finally:
        assert dispatcher.shutdown().complete


@pytest.mark.parametrize("setting", ["replay_capacity", "audit_capacity"])
def test_a_refused_hub_configuration_closes_the_admitted_observer(setting) -> None:
    closed = []

    class Audit:
        def on_event(self, envelope):
            return RecordingStatus.OK

        def flush(self):
            pass

        def finalize(self, result):
            return RecordingStatus.OK

        def close(self):
            closed.append(True)

    dispatcher = Dispatcher(
        {"observed": registration(lambda payload: lambda context: None)},
        audit_observer_factory=lambda record: Audit(),
        **{setting: 0},
    )
    try:
        with pytest.raises(ValueError, match="capacity must be positive"):
            dispatcher.submit("observed", b"payload")

        assert closed == [True]
        assert dispatcher.list() == ()
        assert not dispatcher._admission_liability_claimed
    finally:
        assert dispatcher.shutdown().complete


def test_terminal_record_never_exposes_provisional_audit_ok() -> None:
    finalize_entered = Event()
    release_finalize = Event()
    store = RecordingSessionStore()

    class DelayedObserver:
        def on_event(self, envelope) -> RecordingStatus:
            return RecordingStatus.OK

        def flush(self):
            pass

        def finalize(self, result) -> RecordingStatus:
            finalize_entered.set()
            assert release_finalize.wait(2)
            return RecordingStatus.OK

        def close(self):
            pass

    dispatcher = Dispatcher(
        {"observed": registration(lambda payload: completed)},
        store=store,
        audit_observer_factory=lambda record: DelayedObserver(),
        audit_timeout=1,
    )
    session_id = dispatcher.submit("observed", b"payload")
    assert finalize_entered.wait(2)
    provisional = dispatcher.get(session_id)
    assert provisional.state is SessionState.COMPLETED
    assert provisional.result is None
    assert provisional.checkpoint is None
    assert_stored_record_matches(store.snapshot()[0], provisional)
    with pytest.raises(SessionNotTerminal):
        dispatcher.close(session_id)
    release_finalize.set()
    final = wait_for(dispatcher, session_id, SessionState.COMPLETED)
    assert final.checkpoint is None
    assert final.result is not None
    assert final.result.audit is RecordingStatus.OK
    assert_stored_record_matches(store.snapshot()[0], final)
    assert any(
        row.state is SessionState.COMPLETED and row.result is None
        for row in store.attempted
    )
    assert all(type(row) is StoredSessionRecord for row in store.attempted)
    assert all(not hasattr(row, "checkpoint") for row in store.attempted)
    dispatcher.close(session_id)
    assert store.snapshot() == ()
    assert dispatcher.shutdown().complete
