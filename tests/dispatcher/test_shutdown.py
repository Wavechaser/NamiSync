from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event, Thread
from time import monotonic, sleep
from weakref import ref

import pytest

from namisync.core.events import PhaseChanged, StateChanged, Terminal, TerminalSummary
from namisync.core.evidence import RecordingStatus
from namisync.core.session import (
    Disposition,
    FailureDetail,
    OperationResult,
    ResourceId,
    SessionState,
)
from namisync.dispatcher import (
    AdmissionAttachment,
    AdmissionClosed,
    ControlCode,
    Dispatcher,
    SessionCleanupPending,
)
from namisync.dispatcher.custody import InProcessResourceLockProvider
from tests.dispatcher._dispatcher_fixtures import (
    HANG_GUARD,
    GatedAcquireProvider,
    checkpoint_loop,
    completed,
    registration,
    unique_resource,
    wait_for,
)


@pytest.mark.parametrize("queued", [True, False])
def test_exit_pauses_before_a_late_admission_and_holds_it_until_stay(queued) -> None:
    running, committing, release = Event(), Event(), Event()
    opened = []

    def commit(record):
        committing.set()
        assert release.wait(HANG_GUARD)
        return queued

    def rollback():
        pytest.fail("admission rolled back")

    def attach(key, stream):
        stream.close()
        return rollback

    dispatcher = Dispatcher({
        "work": registration(lambda _: checkpoint_loop(running), supports_pause=True),
        "late": registration(lambda data: opened.append(data) or completed, supports_pause=queued),
    })
    writes = []
    dispatcher.bind_queue(lambda keys, action: writes.append(action), save_pause=lambda *_: True)
    try:
        key = dispatcher.submit("work", b"running")
        assert running.wait(HANG_GUARD)
        with ThreadPoolExecutor(2) as pool:
            late = pool.submit(dispatcher.submit, "late", b"late",
                               attach=AdmissionAttachment(attach, rollback, commit=commit))
            assert committing.wait(HANG_GUARD)
            exit_work = pool.submit(dispatcher.prepare_exit)
            try:
                wait_for(dispatcher, key, SessionState.PAUSED)
                assert not exit_work.done()
                with pytest.raises(AdmissionClosed):
                    dispatcher.submit("late", b"new")
                assert not dispatcher.resume(key).accepted
                assert dispatcher.resume_all().resumed == 0
            finally:
                release.set()
            later = late.result(HANG_GUARD)
            summary = exit_work.result(HANG_GUARD)
        assert summary.active == 2 and summary.paused == 1
        assert summary.held == int(queued) and summary.stopping == int(not queued)
        assert dispatcher.get(later).state is SessionState.PAUSED
        assert not opened and not writes
        assert not dispatcher.resume(later).accepted and dispatcher.resume_all().resumed == 0
        dispatcher.stay_open()
        assert dispatcher.resume(later).accepted
        wait_for(dispatcher, later, SessionState.COMPLETED)
        wait_for(dispatcher, dispatcher.submit("late", b"new"), SessionState.COMPLETED)
        assert opened == [b"late", b"new"]
    finally:
        release.set()
        assert dispatcher.shutdown(HANG_GUARD).complete


def test_confirmed_exit_cuts_short_an_existing_pause_and_shares_the_deadline() -> None:
    running = {b"first": Event(), b"second": Event()}
    flushing, release = Event(), Event()
    saved = {}

    class Blocked:
        def on_event(self, envelope):
            return RecordingStatus.OK

        def flush(self):
            flushing.set()
            assert release.wait(HANG_GUARD)

        def finalize(self, result):
            return result.audit

        def close(self):
            pass

    def save(record, items, gap):
        saved[record.session_id] = gap
        return True

    dispatcher = Dispatcher(
        {"work": registration(lambda key: checkpoint_loop(running[key]), supports_pause=True)},
        audit_observer_factory=lambda _: Blocked(), audit_flush_interval=30, audit_timeout=10,
    )
    dispatcher.bind_queue(lambda *_: None, save_pause=save)
    try:
        first, second = [dispatcher.submit("work", key) for key in running]
        assert all(ready.wait(HANG_GUARD) for ready in running.values())
        assert dispatcher.pause(first).accepted and flushing.wait(HANG_GUARD)
        assert not saved
        # The first pause owns its publication lock. The second cannot even
        # be requested until the first is saved. Neither gets a fresh budget.
        dispatcher.limit_exit_audit(monotonic())
        dispatcher.limit_exit_audit(monotonic() + 10)
        with ThreadPoolExecutor(1) as pool:
            try:
                summary = pool.submit(dispatcher.prepare_exit).result(timeout=2)
                assert summary.paused == 2 and not summary.unsaved
                assert saved == {first: True, second: True}
            finally:
                release.set()
    finally:
        release.set()
        assert dispatcher.shutdown(HANG_GUARD).complete


def test_exit_counts_a_prior_stop_and_waits_for_only_the_pause_save() -> None:
    running, canceling, saving, release_save, release_stop = (Event() for _ in range(5))

    def save(*_):
        saving.set()
        assert release_save.wait(HANG_GUARD)
        return True

    def stop(context):
        canceling.set()
        assert release_stop.wait(HANG_GUARD)
        context.checkpoint()

    dispatcher = Dispatcher({
        "work": registration(lambda _: checkpoint_loop(running), supports_pause=True),
        "prior": registration(lambda _: stop, supports_pause=True),
    })
    dispatcher.bind_queue(lambda *_: None, save_pause=save)
    try:
        saved = dispatcher.submit("work", b"saved")
        prior = dispatcher.submit("prior", b"stop")
        assert running.wait(HANG_GUARD) and canceling.wait(HANG_GUARD)
        assert dispatcher.cancel(prior).accepted
        with ThreadPoolExecutor(1) as pool:
            preparing = pool.submit(dispatcher.prepare_exit)
            try:
                assert saving.wait(HANG_GUARD)
                assert not preparing.done()
            finally:
                release_save.set()
            summary = preparing.result(HANG_GUARD)
        assert (summary.active, summary.paused, summary.held, summary.unsaved) == (2, 1, 0, 0)
        assert summary.stopping == dispatcher.stopping_count() == 1
        release_stop.set()
        wait_for(dispatcher, prior, SessionState.CANCELED)
        assert dispatcher.stopping_count() == 0
        assert dispatcher.get(saved).state is SessionState.PAUSED
    finally:
        release_stop.set()
        release_save.set()
        assert dispatcher.shutdown(HANG_GUARD).complete


def test_shutdown_deadline_does_not_wait_for_a_blocked_publication_lock() -> None:
    entered = Event()
    release_work = Event()

    def run(context):
        del context
        entered.set()
        assert release_work.wait(2)
        return OperationResult(SessionState.COMPLETED)

    dispatcher = Dispatcher({"blocked": registration(lambda payload: run)})
    session_id = dispatcher.submit("blocked", b"payload")
    assert entered.wait(2)
    publication_lock = dispatcher._state_publication_locks[session_id]
    assert publication_lock.acquire(timeout=1)
    results = []
    failures = []
    stopped = Event()

    def shutdown() -> None:
        try:
            results.append(dispatcher.shutdown(timeout=0.05))
        except BaseException as error:
            failures.append(error)
        finally:
            stopped.set()

    thread = Thread(target=shutdown)
    thread.start()
    try:
        assert stopped.wait(0.5)
    finally:
        publication_lock.release()
        release_work.set()
        thread.join(2)

    assert not thread.is_alive()
    assert failures == []
    assert len(results) == 1
    assert not results[0].complete
    assert results[0].unfinished == (session_id,)
    wait_for(dispatcher, session_id, SessionState.COMPLETED)
    assert dispatcher.shutdown(timeout=2).complete


def test_shutdown_deadline_includes_a_hub_blocked_on_audit_delivery() -> None:
    audit_entered = Event()
    release_audit = Event()
    workflow_emit_started = Event()

    class BlockingAudit:
        def on_event(self, envelope) -> None:
            del envelope
            audit_entered.set()
            assert release_audit.wait(2)

        def flush(self) -> None:
            pass

        def finalize(self, result) -> None:
            del result

        def close(self) -> None:
            pass

    def run(context):
        workflow_emit_started.set()
        context.emit(PhaseChanged("blocked-offer"))
        return OperationResult(SessionState.COMPLETED)

    dispatcher = Dispatcher(
        {"blocked-audit": registration(lambda payload: run)},
        audit_observer_factory=lambda record: BlockingAudit(),
        audit_capacity=1,
        audit_offer_timeout=1.0,
    )
    session_id = dispatcher.submit("blocked-audit", b"payload")
    assert audit_entered.wait(2)
    assert workflow_emit_started.wait(2)
    hub = dispatcher._hubs[session_id]
    unexpectedly_reserved = hub._reserve_publication(0.05)
    if unexpectedly_reserved:
        hub._release_publication()
    assert not unexpectedly_reserved

    started = monotonic()
    result = dispatcher.shutdown(timeout=0.05)
    elapsed = monotonic() - started

    assert not result.complete
    assert result.unfinished == (session_id,)
    assert elapsed < 0.5

    release_audit.set()
    wait_for(dispatcher, session_id, SessionState.COMPLETED)
    assert dispatcher.shutdown(timeout=2).complete


def test_shutdown_cancels_other_sessions_before_waiting_on_a_blocked_hub() -> None:
    first_entered = Event()
    second_entered = Event()
    release_first = Event()

    def run_first(context):
        del context
        first_entered.set()
        assert release_first.wait(2)
        return OperationResult(SessionState.COMPLETED)

    def run_second(context):
        second_entered.set()
        while True:
            context.checkpoint()
            sleep(0.005)

    dispatcher = Dispatcher(
        {
            "first": registration(lambda payload: run_first),
            "second": registration(lambda payload: run_second),
        }
    )
    first = dispatcher.submit("first", b"first")
    second = dispatcher.submit("second", b"second")
    assert first_entered.wait(2)
    assert second_entered.wait(2)
    first_hub = dispatcher._hubs[first]
    assert first_hub._reserve_publication(1.0)
    try:
        started = monotonic()
        result = dispatcher.shutdown(timeout=0.1)
        assert monotonic() - started < 0.5
    finally:
        first_hub._release_publication()

    assert not result.complete
    wait_for(dispatcher, second, SessionState.CANCELED)
    release_first.set()
    wait_for(dispatcher, first, SessionState.COMPLETED)
    assert dispatcher.shutdown(timeout=2).complete


def test_shutdown_gates_subscriptions_before_terminal_hub_cleanup(
    monkeypatch,
) -> None:
    dispatcher = Dispatcher({"short": registration(lambda payload: completed)})
    session_id = dispatcher.submit("short", b"payload")
    wait_for(dispatcher, session_id, SessionState.COMPLETED)
    hub = dispatcher._hubs[session_id]
    original_close = hub.close
    close_entered = Event()
    release_close = Event()
    stopped = Event()
    results = []
    failures = []

    def blocking_close(timeout: float):
        close_entered.set()
        assert release_close.wait(2)
        return original_close(timeout)

    def shutdown() -> None:
        try:
            results.append(dispatcher.shutdown(timeout=1.0))
        except BaseException as error:
            failures.append(error)
        finally:
            stopped.set()

    monkeypatch.setattr(hub, "close", blocking_close)
    thread = Thread(target=shutdown)
    thread.start()
    assert close_entered.wait(2)
    try:
        with pytest.raises(SessionCleanupPending):
            dispatcher.subscribe(session_id)
        assert hub._subscribers == []
    finally:
        release_close.set()
        thread.join(2)

    assert not thread.is_alive()
    assert stopped.is_set()
    assert failures == []
    assert len(results) == 1
    assert results[0].complete


def test_orderly_shutdown_cancels_and_releases() -> None:
    entered = Event()

    def run(context):
        entered.set()
        while True:
            context.checkpoint()
            sleep(0.005)

    dispatcher = Dispatcher(
        {
            "long": registration(
                lambda payload: run,
                resources=(ResourceId("volume", "one"),),
            )
        }
    )
    dispatcher.submit("long", b"payload")
    assert entered.wait(2)
    result = dispatcher.shutdown(timeout=2)
    assert result.complete
    assert result.custody_released
    assert not result.unfinished


def test_shutdown_deadline_reports_noncooperative_session_then_recovers() -> None:
    entered = Event()
    release = Event()

    def run(context):
        entered.set()
        release.wait(2)
        return OperationResult(SessionState.COMPLETED)

    dispatcher = Dispatcher(
        {
            "blocked": registration(
                lambda payload: run,
                resources=(ResourceId("volume", "noncooperative"),),
            )
        }
    )
    session_id = dispatcher.submit("blocked", b"payload")
    assert entered.wait(2)
    incomplete = dispatcher.shutdown(timeout=0.05)
    assert not incomplete.complete
    assert incomplete.unfinished == (session_id,)
    assert not incomplete.custody_released
    release.set()
    wait_for(dispatcher, session_id, SessionState.COMPLETED)
    assert dispatcher.shutdown(timeout=2).complete


def test_shutdown_reports_canceled_acquisition_until_owner_retires() -> None:
    provider = GatedAcquireProvider()
    dispatcher = Dispatcher(
        {
            "blocked-acquire": registration(
                lambda payload: completed,
                resources=(ResourceId("volume", "blocked-acquire"),),
            )
        },
        lock_provider=provider,
    )
    session_id = dispatcher.submit("blocked-acquire", b"payload")
    assert provider.entered.wait(2)

    incomplete = dispatcher.shutdown(timeout=0.05)
    assert not incomplete.complete
    assert incomplete.unfinished == (session_id,)
    assert not incomplete.custody_released

    provider.release.set()
    wait_for(dispatcher, session_id, SessionState.CANCELED)
    complete = dispatcher.shutdown(timeout=2)
    assert complete.complete
    assert complete.custody_released
    assert complete.unfinished == ()


@pytest.mark.parametrize("accepted_before_failure", (False, True))
def test_worker_thread_start_failure_settles_or_preserves_actual_ownership(
    monkeypatch,
    accepted_before_failure: bool,
) -> None:
    class PrivateGraph:
        pass

    retained = []
    errors = []
    error_references = []
    thread_graph_references = []
    opened = []
    first_entered = Event()
    follower_entered = Event()
    release_first = Event()
    original_start = Thread.start
    start_failed = False
    resource = ResourceId("volume", "thread-start-retirement")

    def fail_start() -> None:
        graph = PrivateGraph()
        retained.append(ref(graph))
        try:
            cause = LookupError("private worker-start cause")
            cause.graph = graph
            raise cause
        except LookupError as cause:
            error = OSError("worker thread start failed")
            if accepted_before_failure:
                errors.append(error)
            else:
                error_graph = PrivateGraph()
                error.private_graph = error_graph
                error_references.append(ref(error_graph))
            raise error from cause

    def start(thread) -> None:
        nonlocal start_failed
        if thread.name.startswith("namisync-session-") and not start_failed:
            start_failed = True
            thread_graph = PrivateGraph()
            thread.private_graph = thread_graph
            thread_graph_references.append(ref(thread_graph))
            if accepted_before_failure:
                original_start(thread)
            fail_start()
        original_start(thread)

    def run_for(payload):
        opened.append(payload)
        if payload == b"first":
            def hold(context):
                del context
                first_entered.set()
                assert release_first.wait(2)
                return OperationResult(SessionState.COMPLETED)

            return hold

        def follow(context):
            del context
            follower_entered.set()
            return OperationResult(SessionState.COMPLETED)

        return follow

    monkeypatch.setattr(Thread, "start", start)
    dispatcher = Dispatcher(
        {"work": registration(run_for, resources=(resource,))}
    )
    first = dispatcher.submit("work", b"first")
    first_closed = False

    try:
        if accepted_before_failure:
            assert first_entered.wait(2)
            follower = dispatcher.submit("work", b"follower")
            assert not follower_entered.wait(0.05)
            release_first.set()
            first_record = wait_for(
                dispatcher,
                first,
                SessionState.COMPLETED,
            )
        else:
            first_record = wait_for(dispatcher, first, SessionState.FAILED)
            assert not first_entered.is_set()
            assert b"first" not in opened
            assert first_record.started_at is None
            assert first_record.result is not None
            assert first_record.result.disposition is Disposition.UNRUN
            assert first_record.result.error == FailureDetail(
                "RuntimeError",
                "session worker could not start",
            )
            dispatcher.close(first)
            first_closed = True
            assert error_references[0]() is None
            assert thread_graph_references[0]() is None
            follower = dispatcher.submit("work", b"follower")
            assert follower_entered.wait(2)

        assert first_record.result is not None
        follower_record = wait_for(
            dispatcher,
            follower,
            SessionState.COMPLETED,
        )
        assert follower_record.result is not None
        if not first_closed:
            dispatcher.close(first)
        dispatcher.close(follower)
        shutdown = dispatcher.shutdown(2)
        assert shutdown.complete
        assert shutdown.custody_released
        assert shutdown.unfinished == ()
    finally:
        release_first.set()
        dispatcher.shutdown(2)

    if accepted_before_failure:
        assert len(errors) == 1
        assert errors[0].__traceback__ is None
        assert errors[0].__cause__ is None
        assert errors[0].__context__ is None
    else:
        assert len(error_references) == 1
        assert error_references[0]() is None
    assert retained[0]() is None
    assert thread_graph_references[0]() is None


def test_canceling_a_provably_unstarted_worker_settles_canceled_unrun(
    monkeypatch,
) -> None:
    start_entered = Event()
    release_start = Event()
    opened = []
    original_start = Thread.start
    failed = False

    def start(thread) -> None:
        nonlocal failed
        if thread.name.startswith("namisync-session-") and not failed:
            failed = True
            start_entered.set()
            assert release_start.wait(2)
            raise OSError("worker thread start failed")
        original_start(thread)

    def open_work(payload):
        opened.append(payload)
        return completed

    monkeypatch.setattr(Thread, "start", start)
    dispatcher = Dispatcher({"work": registration(open_work)})
    session_id = dispatcher.submit("work", b"payload")
    stream = dispatcher.subscribe(session_id, from_seq=1)
    try:
        assert start_entered.wait(2)
        assert dispatcher.cancel(session_id).code is ControlCode.ACCEPTED
        release_start.set()
        record = wait_for(dispatcher, session_id, SessionState.CANCELED)

        assert opened == []
        assert record.started_at is None
        assert record.result is not None
        assert record.result.disposition is Disposition.UNRUN
        assert record.result.canceled
        terminals = []
        while True:
            try:
                envelope = stream.next(0.05)
            except (TimeoutError, StopIteration):
                break
            if isinstance(envelope.body, Terminal):
                terminals.append(envelope.body)
        assert len(terminals) == 1
        assert terminals[0].result == TerminalSummary.from_result(record.result)
        dispatcher.close(session_id)
        assert dispatcher.shutdown(2).complete
    finally:
        release_start.set()
        dispatcher.shutdown(2)


def test_canceling_a_resumed_unstarted_worker_preserves_ran_settlement(
    monkeypatch,
) -> None:
    first_entered = Event()
    start_entered = Event()
    release_start = Event()
    settled = []

    def pauseable(context):
        first_entered.set()
        while True:
            context.checkpoint()
            sleep(0.005)

    def settle_canceled(payload, disposition):
        settled.append((payload, disposition))
        return OperationResult(
            SessionState.CANCELED,
            disposition=disposition,
            canceled=True,
        )

    dispatcher = Dispatcher(
        {
            "work": registration(
                lambda _payload: pauseable,
                supports_pause=True,
                settle_canceled=settle_canceled,
            )
        }
    )
    session_id = dispatcher.submit("work", b"payload")
    try:
        assert first_entered.wait(2)
        assert dispatcher.pause(session_id).code is ControlCode.ACCEPTED
        wait_for(dispatcher, session_id, SessionState.PAUSED)

        original_start = Thread.start
        failed = False

        def start(thread) -> None:
            nonlocal failed
            if thread.name.startswith("namisync-session-") and not failed:
                failed = True
                start_entered.set()
                assert release_start.wait(2)
                raise OSError("resumed worker thread start failed")
            original_start(thread)

        monkeypatch.setattr(Thread, "start", start)
        assert dispatcher.resume(session_id).code is ControlCode.ACCEPTED
        assert start_entered.wait(2)
        assert dispatcher.cancel(session_id).code is ControlCode.ACCEPTED
        release_start.set()
        record = wait_for(dispatcher, session_id, SessionState.CANCELED)

        assert settled == [(b"continued", Disposition.RAN)]
        assert record.result is not None
        assert record.result.disposition is Disposition.RAN
        assert record.result.canceled
        dispatcher.close(session_id)
        assert dispatcher.shutdown(2).complete
    finally:
        release_start.set()
        dispatcher.shutdown(2)


class IdleSessions:
    """Leave one session idle: neither queued nor owned by a worker.

    ``settled`` lists the retained-checkpoint cancellations and ``audits`` every
    event and finalized result per session.
    """

    def __init__(self, *, settle=None) -> None:
        self.settled: list[Disposition] = []
        self.audits: dict[str, list[object]] = {}
        self.finalized: dict[str, list[OperationResult]] = {}
        self.entered = Event()
        self.blocking = Event()
        self.unblock = Event()
        self.running = Event()
        resource = unique_resource("idle-shutdown")

        def settle_canceled(checkpoint, disposition):
            del checkpoint
            self.settled.append(disposition)
            if settle is not None:
                settle()
            return OperationResult(
                SessionState.CANCELED, disposition=disposition, canceled=True
            )

        def block(context):
            del context
            self.blocking.set()
            assert self.unblock.wait(HANG_GUARD)
            return OperationResult(SessionState.COMPLETED)

        self.dispatcher = Dispatcher(
            {
                "idle": registration(
                    lambda payload: checkpoint_loop(self.entered),
                    supports_pause=True,
                    resources=(resource,),
                    settle_canceled=settle_canceled,
                ),
                "blocker": registration(lambda payload: block, resources=(resource,)),
                "running": registration(lambda payload: checkpoint_loop(self.running)),
            },
            lock_provider=InProcessResourceLockProvider(),
            audit_observer_factory=self._audit,
        )

    def _audit(self, record):
        events = self.audits.setdefault(record.session_id, [])
        finalized = self.finalized.setdefault(record.session_id, [])

        class Audit:
            def on_event(self, envelope) -> RecordingStatus:
                events.append(envelope.body)
                return RecordingStatus.OK

            def flush(self) -> None:
                pass

            def finalize(self, result) -> RecordingStatus:
                finalized.append(result)
                return RecordingStatus.OK

            def close(self) -> None:
                pass

        return Audit()

    def place(self, name: str):
        """Return the idle session, and the running one for ``mixed``."""

        dispatcher = self.dispatcher
        running = None
        if name == "mixed":
            # Admitted first, so shutdown cancels it first and its worker can
            # retire while the idle session still waits for its own cancel.
            running = dispatcher.submit("running", b"running")
            assert self.running.wait(HANG_GUARD)
        if name == "held":
            self._hold_behind_blocker(lambda: dispatcher.submit("idle", b"idle"))
            return self.held, running
        target = dispatcher.submit("idle", b"idle")
        assert self.entered.wait(HANG_GUARD)
        assert dispatcher.pause(target).accepted
        wait_for(dispatcher, target, SessionState.PAUSED, HANG_GUARD)
        if name == "resumed-held":

            def resume():
                assert dispatcher.resume(target).accepted
                return target

            self._hold_behind_blocker(resume)
        if name == "interrupted":
            # No running dispatcher produces this state yet, so it is placed.
            with dispatcher._condition:
                record = dispatcher._records[target]
                dispatcher._records[target] = type(record)._from_stored(
                    replace(record.stored, state=SessionState.INTERRUPTED),
                    record.checkpoint,
                )
        return target, running

    def _hold_behind_blocker(self, queue) -> None:
        """Hold a pending session, then let the blocker that queued it finish."""

        blocker = self.dispatcher.submit("blocker", b"blocker")
        assert self.blocking.wait(HANG_GUARD)
        self.held = queue()
        self.dispatcher.pause_all()
        assert self.dispatcher.get(self.held).state is SessionState.PAUSED
        self.unblock.set()
        wait_for(self.dispatcher, blocker, SessionState.COMPLETED, HANG_GUARD)

    def delay_idle_cancel(self, target) -> list[bool]:
        """Hold shutdown's cancel of ``target`` until the scheduler has decided.

        Admission is closed and no worker is left when the hold ends, and the
        scheduler has either gone back to waiting or exited. The returned list
        says, per hold, whether admission still refused a new session.
        """

        dispatcher = self.dispatcher
        select = dispatcher._select_locked
        cancel = dispatcher._cancel_before_deadline
        alone = Event()
        refused: list[bool] = []

        def selecting(readings):
            selection = select(readings)
            if not dispatcher._accepting and not dispatcher._workers:
                alone.set()
            return selection

        def canceling(session_id, deadline, *, wait):
            if session_id == target and not refused:
                assert alone.wait(HANG_GUARD)
                # The pass keeps the condition until it waits or exits.
                with dispatcher._condition:
                    pass
                with pytest.raises(AdmissionClosed):
                    dispatcher.submit("idle", b"late")
                refused.append(True)
            return cancel(session_id, deadline, wait=wait)

        dispatcher._select_locked = selecting
        dispatcher._cancel_before_deadline = canceling
        return refused


@pytest.mark.parametrize(
    ("name", "disposition"),
    (
        ("paused", Disposition.RAN),
        ("held", Disposition.UNRUN),
        ("resumed-held", Disposition.RAN),
        ("interrupted", Disposition.RAN),
        ("mixed", Disposition.RAN),
    ),
)
def test_shutdown_settles_an_idle_session_canceled_after_the_queue_is_empty(
    name: str, disposition: Disposition
) -> None:
    sessions = IdleSessions()
    dispatcher = sessions.dispatcher
    target, running = sessions.place(name)
    refused = sessions.delay_idle_cancel(target)

    result = dispatcher.shutdown(HANG_GUARD)

    assert refused == [True]
    assert result.complete
    assert result.custody_released
    assert result.unfinished == ()
    assert not dispatcher._scheduler.is_alive()
    assert not dispatcher._workers
    expected = [(target, disposition)]
    if running is not None:
        expected.append((running, Disposition.RAN))
    for session_id, ended in expected:
        record = dispatcher.get(session_id)
        assert record.state is SessionState.CANCELED
        assert record.result.canceled
        assert record.result.disposition is ended
        assert sessions.finalized[session_id] == [record.result]
        states = [
            body.state
            for body in sessions.audits[session_id]
            if isinstance(body, StateChanged)
        ]
        assert states[-2:] == [SessionState.CANCELING, SessionState.CANCELED]
        assert states.count(SessionState.CANCELING) == 1
        assert states.count(SessionState.CANCELED) == 1
    assert sessions.settled == (
        [Disposition.RAN] if disposition is Disposition.RAN else []
    )
    assert dispatcher.shutdown(HANG_GUARD).complete


def test_shutdown_that_expired_before_canceling_an_idle_session_can_be_retried() -> None:
    sessions = IdleSessions()
    dispatcher = sessions.dispatcher
    target, _ = sessions.place("paused")
    refused = sessions.delay_idle_cancel(target)

    expired = dispatcher.shutdown(0)

    # Nothing can settle the untouched session, and the deadline still holds.
    assert not expired.complete
    assert expired.unfinished == (target,)
    assert refused == []
    assert dispatcher.get(target).state is SessionState.PAUSED

    assert dispatcher.shutdown(HANG_GUARD).complete
    assert refused == [True]
    assert dispatcher.get(target).state is SessionState.CANCELED
    assert sessions.settled == [Disposition.RAN]
    assert not dispatcher._scheduler.is_alive()


def test_shutdown_deadline_bounds_an_idle_session_whose_settlement_hangs() -> None:
    settling = Event()
    release = Event()

    def hang() -> None:
        settling.set()
        assert release.wait(HANG_GUARD)

    sessions = IdleSessions(settle=hang)
    dispatcher = sessions.dispatcher
    target, _ = sessions.place("paused")
    sessions.delay_idle_cancel(target)
    try:
        started = monotonic()
        incomplete = dispatcher.shutdown(1.0)
        assert monotonic() - started < HANG_GUARD / 2
        assert not incomplete.complete
        assert incomplete.unfinished == (target,)
        assert settling.wait(HANG_GUARD)
        assert dispatcher.get(target).state is SessionState.CANCELING
    finally:
        release.set()

    assert dispatcher.shutdown(HANG_GUARD).complete
    assert sessions.settled == [Disposition.RAN]
    assert dispatcher.get(target).state is SessionState.CANCELED
    assert not dispatcher._scheduler.is_alive()


def test_shutdown_completes_when_an_idle_session_settlement_raises() -> None:
    def fail() -> None:
        raise OSError("settlement failed")

    sessions = IdleSessions(settle=fail)
    dispatcher = sessions.dispatcher
    target, _ = sessions.place("paused")
    sessions.delay_idle_cancel(target)

    assert dispatcher.shutdown(HANG_GUARD).complete
    record = dispatcher.get(target)
    assert record.state is SessionState.FAILED
    assert record.result.disposition is Disposition.RAN
    assert sessions.settled == [Disposition.RAN]
    assert sessions.finalized[target] == [record.result]
    assert not dispatcher._scheduler.is_alive()
