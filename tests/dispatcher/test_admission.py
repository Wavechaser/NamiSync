from __future__ import annotations

import gc
from datetime import datetime, timezone
from threading import Event, Thread, current_thread
from time import monotonic
from weakref import ref

import pytest

from namisync.core.evidence import RecordingStatus
from namisync.core.events import Gap, StateChanged, Terminal
from namisync.core.session import (
    OperationResult,
    ResourceId,
    SessionId,
    SessionState,
    StoredSessionRecord,
)
from namisync.dispatcher import (
    AdmissionClosed,
    AdmissionAttachment,
    Dispatcher,
    InProcessResourceLockProvider,
    PreparedSession,
    SessionCleanupPending,
    SessionNotFound,
    WorkflowRegistration,
)
from namisync.dispatcher.store import InMemorySessionStore
from tests.dispatcher._dispatcher_fixtures import (
    Invocation,
    RecordingSessionStore,
    completed,
    registration,
    wait_for,
)


def wait_for_admission_cleanup_attempt(
    dispatcher: Dispatcher,
    timeout: float = 2.0,
) -> None:
    deadline = monotonic() + timeout
    while True:
        with dispatcher._condition:
            attempt = dispatcher._admission_cleanup_attempt
        if attempt is None:
            return
        dispatcher._join_admission_cleanup_worker(attempt, deadline)
        if monotonic() >= deadline:
            raise AssertionError("admission cleanup worker did not retire")


def test_admission_failures_leave_no_live_session() -> None:
    def broken_prepare(request):
        raise ValueError("invalid request")

    dispatcher = Dispatcher(
        {"broken": WorkflowRegistration(prepare=broken_prepare, open=lambda payload: None)}
    )
    with pytest.raises(ValueError, match="invalid request"):
        dispatcher.submit("broken", object())
    assert dispatcher.list() == ()
    assert dispatcher.shutdown().complete


def test_admission_store_accepts_then_raises_and_failed_drop_keeps_metadata_only() -> None:
    original = OSError("admission write accepted then failed")

    class FailingStore(RecordingSessionStore):
        def __init__(self):
            super().__init__()
            self.allow_drop = False
            self.drop_calls = 0

        def put(self, record):
            super().put(record)
            raise original

        def drop(self, session_id):
            self.drop_calls += 1
            if not self.allow_drop:
                raise OSError("drop unavailable")
            super().drop(session_id)

    store = FailingStore()
    published = []
    finalized: list[OperationResult] = []
    attached = []
    rolled_back = []
    opened = []
    observer_closed = Event()

    class Audit:
        def on_event(self, envelope):
            published.append(envelope.body)
            return RecordingStatus.OK

        def flush(self):
            pass

        def finalize(self, result):
            finalized.append(result)
            return RecordingStatus.OK

        def close(self):
            observer_closed.set()

    def open_payload(payload):
        opened.append(payload)
        return Invocation(completed)

    def attach(session_id, stream):
        attached.append(session_id)
        return rollback

    def rollback() -> None:
        rolled_back.append(True)

    dispatcher = Dispatcher(
        {
            "rejected": WorkflowRegistration(
                prepare=lambda request: PreparedSession(
                    request, frozenset({ResourceId("volume", "admission-fault")})
                ),
                open=open_payload,
            )
        },
        store=store,
        lock_provider=InProcessResourceLockProvider(),
        audit_observer_factory=lambda record: Audit(),
    )
    try:
        with pytest.raises(OSError) as caught:
            dispatcher.submit(
                "rejected",
                b"private continuation",
                attach=AdmissionAttachment(attach, rollback),
            )

        assert caught.value is original
        assert len(store.attempted) == 1
        (retained,) = store.snapshot()
        assert retained is store.attempted[0]
        assert type(retained) is StoredSessionRecord
        assert not hasattr(retained, "checkpoint")
        assert retained.state is SessionState.PENDING
        assert retained.result is None
        session_id = retained.session_id
        assert published == attached == rolled_back == opened == []
        assert observer_closed.is_set()
        assert dispatcher.list() == ()
        assert dispatcher._hubs == {}
        assert dispatcher._controls == {}
        assert dispatcher._workers == {}
        assert dispatcher._leases == {}
        assert dispatcher._reserved == {}
        assert not dispatcher._pending
        assert set(dispatcher._admission_cleanups) == {session_id}
        cleanup = dispatcher._admission_cleanups[session_id]

        incomplete = dispatcher.shutdown(timeout=1)

        assert not incomplete.complete
        assert incomplete.custody_released
        assert incomplete.unfinished == (session_id,)
        assert dispatcher._admission_cleanups[session_id] is cleanup
        assert store.snapshot() == (retained,)
        assert store.drop_calls == 2
        assert published == attached == rolled_back == opened == []
    finally:
        store.allow_drop = True
        shutdown = dispatcher.shutdown(timeout=2)

    assert shutdown.complete
    assert shutdown.custody_released
    assert store.snapshot() == ()
    assert dispatcher._admission_cleanups == {}
    assert finalized == []
    assert rolled_back == []
    assert not dispatcher._scheduler.is_alive()


def test_admission_cleanup_releases_graphs_and_refuses_recursive_submit() -> None:
    class PrivateGraph:
        pass

    completed_owner_refs = []
    failure_refs = []
    recursive_errors: list[tuple[type[BaseException], str]] = []
    reader_done = Event()
    prepare_calls = 0

    class Audit:
        def __init__(self):
            self.graph = PrivateGraph()
            completed_owner_refs.append(ref(self.graph))

        def on_event(self, envelope):
            del envelope
            return RecordingStatus.OK

        def flush(self):
            pass

        def finalize(self, result):
            del result
            return RecordingStatus.OK

        def close(self):
            pass

    class FailingStore(InMemorySessionStore):
        def __init__(self):
            super().__init__()
            self.allow_drop = False

        def drop(self, session_id):
            if not self.allow_drop:
                graph = PrivateGraph()
                failure_refs.append(ref(graph))
                error = OSError("drop unavailable")
                error.private_graph = graph
                raise error
            super().drop(session_id)

    calls = 0

    class FailingClock:
        def now(self):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("pending clock failed")
            return datetime.now(timezone.utc)

    def prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        return PreparedSession(request)

    def recursive_submit() -> None:
        try:
            dispatcher.submit("observed", b"must remain unpublished")
        except BaseException as error:
            recursive_errors.append((type(error), str(error)))

    def attach(session_id, stream):
        del session_id
        graph = PrivateGraph()
        completed_owner_refs.append(ref(graph))
        recursive_submit()

        def read() -> None:
            try:
                stream.next()
            except StopIteration:
                pass
            finally:
                reader_done.set()

        thread = Thread(target=read)
        thread.start()

        def rollback() -> None:
            assert graph is not None
            recursive_submit()
            stream.close()
            thread.join(1)
            assert not thread.is_alive()

        return rollback

    store = FailingStore()
    dispatcher = Dispatcher(
        {
            "observed": WorkflowRegistration(
                prepare=prepare,
                open=lambda _payload: Invocation(completed),
            )
        },
        store=store,
        clock=FailingClock(),
        audit_observer_factory=lambda _record: Audit(),
    )
    try:
        with pytest.raises(RuntimeError, match="pending clock failed"):
            dispatcher.submit("observed", b"private continuation", attach=attach)

        assert prepare_calls == 1
        assert len(recursive_errors) == 2
        assert all(
            error_type is SessionCleanupPending
            for error_type, _detail in recursive_errors
        )
        assert all(
            "another admission" in detail
            for _error_type, detail in recursive_errors
        )
        assert len(dispatcher._admission_cleanups) == 1
        (cleanup,) = dispatcher._admission_cleanups.values()
        assert cleanup.failure_seen
        assert cleanup.rollback is None
        assert cleanup.stream is None
        assert cleanup.hub is None
        assert cleanup.store_pending
        assert reader_done.wait(1)

        with pytest.raises(SessionCleanupPending, match="another admission"):
            dispatcher.submit("observed", b"must not be admitted")
        wait_for_admission_cleanup_attempt(dispatcher)
        assert prepare_calls == 1
        gc.collect()
        assert all(graph() is None for graph in completed_owner_refs)
        assert len(failure_refs) == 2
        assert all(graph() is None for graph in failure_refs)
    finally:
        store.allow_drop = True
        assert dispatcher.shutdown().complete


def test_admission_liability_refuses_concurrent_submit_without_waiting() -> None:
    attach_entered = Event()
    release_attach = Event()
    prepare_calls = 0
    submitted: list[SessionId] = []
    errors: list[BaseException] = []

    def prepare(request):
        nonlocal prepare_calls
        prepare_calls += 1
        return PreparedSession(request)

    def attach(session_id, stream):
        del session_id
        attach_entered.set()
        assert release_attach.wait(2)
        return stream.close

    dispatcher = Dispatcher(
        {
            "work": WorkflowRegistration(
                prepare=prepare,
                open=lambda _payload: Invocation(completed),
            )
        }
    )

    def submit() -> None:
        try:
            submitted.append(
                dispatcher.submit("work", b"first", attach=attach)
            )
        except BaseException as error:
            errors.append(error)

    thread = Thread(target=submit)
    thread.start()
    try:
        assert attach_entered.wait(1)
        started = monotonic()
        with pytest.raises(SessionCleanupPending, match="another admission"):
            dispatcher.submit("work", b"second")
        assert monotonic() - started < 0.2
        assert prepare_calls == 1

        release_attach.set()
        thread.join(2)
        assert not thread.is_alive()
        assert errors == []
        assert len(submitted) == 1
        session_id = submitted[0]
        wait_for(dispatcher, session_id, SessionState.COMPLETED)
        dispatcher.close(session_id)
        assert dispatcher._workers == {}
        assert dispatcher._current_workers == {}
        assert dispatcher._retiring_workers == set()
    finally:
        release_attach.set()
        assert dispatcher.shutdown().complete


def test_failed_admission_cleanup_caps_churn_retries_and_releases() -> None:
    class FailingStore(InMemorySessionStore):
        def __init__(self):
            super().__init__()
            self.allow_put = False
            self.allow_drop = False
            self.put_calls = 0
            self.drop_calls = 0

        def put(self, record):
            self.put_calls += 1
            super().put(record)
            if not self.allow_put:
                raise OSError("admission write accepted then failed")

        def drop(self, session_id):
            self.drop_calls += 1
            if not self.allow_drop:
                raise OSError("drop unavailable")
            super().drop(session_id)

    store = FailingStore()
    dispatcher = Dispatcher(
        {"work": registration(lambda _payload: completed)},
        store=store,
    )
    try:
        with pytest.raises(OSError, match="admission write accepted then failed"):
            dispatcher.submit("work", b"first")
        (failed_session_id,) = dispatcher._admission_cleanups

        for _ in range(12):
            with pytest.raises(SessionCleanupPending, match="another admission"):
                dispatcher.submit("work", b"must not be admitted")
            wait_for_admission_cleanup_attempt(dispatcher)

        assert tuple(dispatcher._admission_cleanups) == (failed_session_id,)
        assert store.put_calls == 1
        assert store.drop_calls == 13
        assert len(store.snapshot()) == 1
        assert dispatcher.list() == ()
        assert dispatcher._workers == {}

        with pytest.raises(SessionNotFound):
            dispatcher.close(failed_session_id)

        store.allow_drop = True
        store.allow_put = True
        with pytest.raises(SessionCleanupPending, match="another admission"):
            dispatcher.submit("work", b"cleanup trigger")
        wait_for_admission_cleanup_attempt(dispatcher)
        assert dispatcher._admission_cleanups == {}
        assert not dispatcher._admission_liability_claimed

        session_id = dispatcher.submit("work", b"admitted after cleanup")
        wait_for(dispatcher, session_id, SessionState.COMPLETED)
        dispatcher.close(session_id)
        assert dispatcher._workers == {}
        assert dispatcher._current_workers == {}
        assert dispatcher._retiring_workers == set()
    finally:
        store.allow_drop = True
        store.allow_put = True
        assert dispatcher.shutdown().complete


def test_shutdown_joins_one_blocked_admission_cleanup_worker_to_deadline() -> None:
    cleanup_entered = Event()
    release_cleanup = Event()

    class BlockingStore(InMemorySessionStore):
        def __init__(self):
            super().__init__()
            self.put_calls = 0
            self.drop_calls = 0

        def put(self, record):
            self.put_calls += 1
            super().put(record)
            raise OSError("admission write accepted then failed")

        def drop(self, session_id):
            self.drop_calls += 1
            cleanup_entered.set()
            release_cleanup.wait(2)
            super().drop(session_id)

    store = BlockingStore()
    dispatcher = Dispatcher(
        {"work": registration(lambda _payload: completed)},
        store=store,
        audit_timeout=0.02,
    )
    try:
        started = monotonic()
        with pytest.raises(OSError, match="admission write accepted then failed"):
            dispatcher.submit("work", b"first")
        assert monotonic() - started < 0.2
        assert cleanup_entered.is_set()
        (failed_session_id,) = dispatcher._admission_cleanups
        attempt = dispatcher._admission_cleanup_attempt
        assert attempt is not None
        assert attempt.thread.is_alive()

        with pytest.raises(SessionNotFound):
            dispatcher.close(failed_session_id)

        for _ in range(2):
            started = monotonic()
            incomplete = dispatcher.shutdown(0.03)
            assert monotonic() - started < 0.2
            assert not incomplete.complete
            assert incomplete.unfinished == (failed_session_id,)
            assert incomplete.custody_released
            assert dispatcher._admission_cleanup_attempt is attempt
            assert attempt.thread.is_alive()
            assert store.drop_calls == 1

        release_cleanup.set()
        assert dispatcher.shutdown(2).complete
        assert store.put_calls == 1
        assert store.drop_calls == 1
        assert store.snapshot() == ()
        assert dispatcher._admission_cleanups == {}
        assert dispatcher._admission_cleanup_attempt is None
        assert not dispatcher._admission_liability_claimed
    finally:
        release_cleanup.set()
        dispatcher.shutdown(2)


@pytest.mark.parametrize("accepted_before_failure", (False, True))
def test_admission_cleanup_worker_start_failure_preserves_exact_owner(
    monkeypatch,
    accepted_before_failure: bool,
) -> None:
    original_start = Thread.start
    cleanup_start_calls = 0

    def start(thread):
        nonlocal cleanup_start_calls
        if thread.name.startswith("namisync-admission-cleanup-"):
            cleanup_start_calls += 1
            if cleanup_start_calls == 1:
                if accepted_before_failure:
                    original_start(thread)
                raise OSError("cleanup worker start failed")
        original_start(thread)

    class FailingStore(InMemorySessionStore):
        def put(self, record):
            super().put(record)
            raise RuntimeError("initiating admission failure")

    monkeypatch.setattr(Thread, "start", start)
    dispatcher = Dispatcher(
        {"work": registration(lambda _payload: completed)},
        store=FailingStore(),
    )
    try:
        with pytest.raises(RuntimeError, match="initiating admission failure"):
            dispatcher.submit("work", b"payload")

        if not accepted_before_failure:
            assert len(dispatcher._admission_cleanups) == 1
            assert dispatcher._admission_cleanup_attempt is None
            with pytest.raises(SessionCleanupPending, match="another admission"):
                dispatcher.submit("work", b"retry trigger")
            wait_for_admission_cleanup_attempt(dispatcher)

        assert dispatcher._admission_cleanups == {}
        assert dispatcher._admission_cleanup_attempt is None
        assert not dispatcher._admission_liability_claimed
        assert cleanup_start_calls == (1 if accepted_before_failure else 2)
    finally:
        assert dispatcher.shutdown().complete


def test_admission_cleanup_worker_does_not_join_itself_during_shutdown() -> None:
    calls = 0
    attached_session_ids = []
    shutdown_results = []
    shutdown_errors: list[BaseException] = []
    cleanup_threads = []
    rollback_steps = []
    rollback_finished = Event()

    class FailingClock:
        def now(self):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("pending clock failed")
            return datetime.now(timezone.utc)

    def attach(session_id, stream):
        attached_session_ids.append(session_id)

        def rollback() -> None:
            try:
                rollback_steps.append("entered")
                cleanup_threads.append(current_thread())
                try:
                    result = dispatcher.shutdown(0.0)
                except BaseException as error:
                    shutdown_errors.append(error)
                else:
                    shutdown_results.append(result)
                rollback_steps.append("shutdown-returned")
                stream.close()
            finally:
                rollback_finished.set()

        return rollback

    dispatcher = Dispatcher(
        {"observed": registration(lambda _payload: completed)},
        clock=FailingClock(),
        audit_timeout=0.2,
    )

    with pytest.raises(RuntimeError, match="pending clock failed"):
        dispatcher.submit("observed", b"private continuation", attach=attach)

    assert rollback_finished.wait(1)
    assert rollback_steps == ["entered", "shutdown-returned"]
    assert shutdown_errors == []
    assert len(shutdown_results) == 1
    assert not shutdown_results[0].complete
    assert shutdown_results[0].unfinished == (attached_session_ids[0],)
    assert cleanup_threads[0].name.startswith("namisync-admission-cleanup-")
    assert dispatcher._admission_cleanups == {}
    assert dispatcher._admission_cleanup_attempt is None
    assert not dispatcher._admission_liability_claimed
    assert dispatcher.shutdown(2).complete


@pytest.mark.parametrize("failure", ["attach", "commit", None])
def test_commit_follows_attachment_and_precedes_first_event(failure):
    events = []
    streams = []

    def attach(session_id, stream):
        streams.append(stream)
        events.append("attach")
        if failure == "attach":
            raise RuntimeError("attach")
        return rollback

    def rollback():
        events.append("rollback")

    def commit(session_id):
        assert dispatcher.list() == ()
        events.append("commit")
        if failure == "commit":
            raise RuntimeError("commit")

    def run(context):
        events.append("run")
        return completed(context)

    dispatcher = Dispatcher({"task": registration(lambda payload: run)})
    attachment = AdmissionAttachment(attach, rollback, commit=commit)
    try:
        if failure:
            with pytest.raises(RuntimeError, match=failure):
                dispatcher.submit("task", b"", attach=attachment)
            assert not dispatcher.list()
            assert events == ["attach", *(["commit"] if failure == "commit" else []), "rollback"]
        else:
            session = dispatcher.submit("task", b"", attach=attachment)
            assert streams[0].next().body.state is SessionState.PENDING
            wait_for(dispatcher, session, SessionState.COMPLETED)
            assert events == ["attach", "commit", "run"]
            dispatcher.close(session)
    finally:
        assert dispatcher.shutdown().complete


def test_observed_admission_emits_pending_before_workflow_can_enter() -> None:
    attached = Event()
    pending_seen = Event()
    workflow_entered = Event()
    reader_done = Event()
    bodies: list[object] = []

    def run(context):
        del context
        assert attached.is_set()
        workflow_entered.set()
        assert pending_seen.wait(1)
        return OperationResult(SessionState.COMPLETED)

    def attach(session_id, stream):
        attached.set()

        def read() -> None:
            try:
                while True:
                    envelope = stream.next()
                    assert envelope.session_id == session_id
                    bodies.append(envelope.body)
                    if (
                        isinstance(envelope.body, StateChanged)
                        and envelope.body.state is SessionState.PENDING
                    ):
                        pending_seen.set()
                    if isinstance(envelope.body, Terminal):
                        return
            finally:
                reader_done.set()

        thread = Thread(target=read, daemon=True)
        thread.start()

        def rollback() -> None:
            stream.close()
            thread.join(1)

        return rollback

    dispatcher = Dispatcher({"observed": registration(lambda payload: run)})
    session_id = dispatcher.submit("observed", b"payload", attach=attach)

    assert workflow_entered.wait(1)
    wait_for(dispatcher, session_id, SessionState.COMPLETED)
    assert reader_done.wait(1)
    assert isinstance(bodies[0], StateChanged)
    assert bodies[0].state is SessionState.PENDING
    assert not any(isinstance(body, Gap) for body in bodies)
    assert dispatcher.shutdown().complete


def test_observed_attach_failure_is_never_published_or_scheduled() -> None:
    ran = Event()
    captured = []

    def run(context):
        del context
        ran.set()
        return OperationResult(SessionState.COMPLETED)

    def reject(session_id, stream):
        captured.append((session_id, stream))
        raise ValueError("attach refused")

    store = InMemorySessionStore()
    dispatcher = Dispatcher(
        {"observed": registration(lambda payload: run)},
        store=store,
    )

    with pytest.raises(ValueError, match="attach refused"):
        dispatcher.submit("observed", b"payload", attach=reject)

    assert not ran.wait(0.05)
    assert dispatcher.list() == ()
    assert store.snapshot() == ()
    with pytest.raises(StopIteration):
        captured[0][1].next()
    assert dispatcher.shutdown().complete


def test_failed_attach_retains_registered_rollback_for_dispatcher_retry() -> None:
    initiating_failure = RuntimeError("attachment failed after ownership")
    owner_retained = True
    allow_retirement = False
    rollback_attempts = 0

    def attach(session_id, stream):
        del session_id, stream
        raise initiating_failure

    def rollback() -> None:
        nonlocal owner_retained, rollback_attempts
        rollback_attempts += 1
        if not allow_retirement:
            raise TimeoutError("attachment owner did not retire")
        owner_retained = False

    dispatcher = Dispatcher(
        {
            "observed": registration(
                lambda _payload: completed
            )
        },
        audit_timeout=0.05,
    )

    with pytest.raises(RuntimeError) as raised:
        dispatcher.submit(
            "observed",
            b"payload",
            attach=AdmissionAttachment(attach, rollback),
        )

    assert raised.value is initiating_failure
    assert owner_retained
    assert rollback_attempts == 1
    assert dispatcher.list() == ()

    allow_retirement = True
    with pytest.raises(SessionCleanupPending):
        dispatcher.submit("observed", b"retry cleanup")
    wait_for_admission_cleanup_attempt(dispatcher)

    assert not owner_retained
    assert rollback_attempts == 2
    successor = dispatcher.submit("observed", b"successor")
    wait_for(dispatcher, successor, SessionState.COMPLETED)
    dispatcher.close(successor)
    assert dispatcher.shutdown().complete


def test_registered_attachment_callbacks_are_snapshotted_before_prepare() -> None:
    original_attach_called = Event()
    replacement_attach_called = Event()

    def rollback() -> None:
        return None

    def replacement_rollback() -> None:
        raise AssertionError("replacement rollback must not gain ownership")

    def attach(session_id, stream):
        del session_id, stream
        original_attach_called.set()
        return rollback

    def replacement_attach(session_id, stream):
        del session_id, stream
        replacement_attach_called.set()
        return replacement_rollback

    attachment = AdmissionAttachment(attach, rollback)

    def prepare(request):
        object.__setattr__(
            attachment,
            "_callbacks",
            (replacement_attach, replacement_rollback),
        )
        return PreparedSession(bytes(request), frozenset())

    dispatcher = Dispatcher(
        {
            "observed": WorkflowRegistration(
                prepare=prepare,
                open=lambda _payload: Invocation(completed),
            )
        }
    )

    session_id = dispatcher.submit(
        "observed",
        b"payload",
        attach=attachment,
    )

    assert original_attach_called.is_set()
    assert not replacement_attach_called.is_set()
    wait_for(dispatcher, session_id, SessionState.COMPLETED)
    dispatcher.close(session_id)
    assert dispatcher.shutdown().complete


def test_registered_attachment_subclasses_are_rejected_before_prepare() -> None:
    class AttachmentSubclass(AdmissionAttachment):
        pass

    prepared = False

    def prepare(request):
        nonlocal prepared
        prepared = True
        return PreparedSession(bytes(request), frozenset())

    def attach(session_id, stream):
        del session_id, stream
        return rollback

    def rollback() -> None:
        return None

    dispatcher = Dispatcher(
        {
            "observed": WorkflowRegistration(
                prepare=prepare,
                open=lambda _payload: Invocation(completed),
            )
        }
    )

    with pytest.raises(TypeError, match="subclasses"):
        dispatcher.submit(
            "observed",
            b"payload",
            attach=AttachmentSubclass(attach, rollback),
        )

    assert not prepared
    assert dispatcher.list() == ()
    assert dispatcher.shutdown().complete


def test_shutdown_racing_observed_attach_rolls_back_without_scheduling() -> None:
    attach_entered = Event()
    release_attach = Event()
    rollback_called = Event()
    ran = Event()
    errors: list[BaseException] = []
    adopted_streams = []

    def run(context):
        del context
        ran.set()
        return OperationResult(SessionState.COMPLETED)

    def attach(session_id, stream):
        del session_id
        adopted_streams.append(stream)
        attach_entered.set()
        assert release_attach.wait(2)

        def rollback() -> None:
            rollback_called.set()
            stream.close()

        return rollback

    dispatcher = Dispatcher({"observed": registration(lambda payload: run)})

    def submit() -> None:
        try:
            dispatcher.submit("observed", b"payload", attach=attach)
        except BaseException as error:
            errors.append(error)

    thread = Thread(target=submit)
    thread.start()
    assert attach_entered.wait(1)
    first_shutdown = dispatcher.shutdown(timeout=0.05)
    assert not first_shutdown.complete
    release_attach.set()
    thread.join(2)

    assert not thread.is_alive()
    assert len(errors) == 1
    assert isinstance(errors[0], AdmissionClosed)
    assert rollback_called.is_set()
    with pytest.raises(StopIteration):
        adopted_streams[0].next()
    assert not ran.is_set()
    assert dispatcher.list() == ()
    assert dispatcher.shutdown(timeout=2).complete


def test_pending_emission_failure_preserves_error_and_rolls_back_attach() -> None:
    class PrivateGraph:
        pass

    rollback_attempts = 0
    calls = 0
    attached_session_ids = []
    errors = []
    retained = []

    def fail(error_type, message: str) -> None:
        graph = PrivateGraph()
        retained.append(ref(graph))
        try:
            cause = LookupError("private admission cause")
            cause.graph = graph
            raise cause
        except LookupError as cause:
            error = error_type(message)
            errors.append(error)
            raise error from cause

    class FailingClock:
        def now(self):
            nonlocal calls
            calls += 1
            if calls == 2:
                fail(RuntimeError, "pending clock failed")
            return datetime.now(timezone.utc)

    def attach(session_id, stream):
        attached_session_ids.append(session_id)

        def rollback() -> None:
            nonlocal rollback_attempts
            rollback_attempts += 1
            if rollback_attempts < 3:
                fail(OSError, "rollback cleanup failed")
            stream.close()

        return rollback

    store = InMemorySessionStore()
    dispatcher = Dispatcher(
        {"observed": registration(lambda payload: completed)},
        store=store,
        clock=FailingClock(),
    )

    with pytest.raises(RuntimeError, match="pending clock failed") as raised:
        dispatcher.submit("observed", b"payload", attach=attach)

    assert raised.value is errors[0]
    assert all(error.__cause__ is None for error in errors)
    assert all(error.__context__ is None for error in errors)
    assert all(owner() is None for owner in retained)
    assert rollback_attempts == 1
    assert dispatcher.list() == ()
    assert store.snapshot() == ()
    assert len(dispatcher._admission_cleanups) == 1
    incomplete = dispatcher.shutdown(timeout=1)
    assert not incomplete.complete
    assert incomplete.unfinished == (attached_session_ids[0],)
    assert rollback_attempts == 2
    assert dispatcher.shutdown(timeout=2).complete
    assert rollback_attempts == 3
    assert dispatcher._admission_cleanups == {}
    assert all(error.__cause__ is None for error in errors)
    assert all(error.__context__ is None for error in errors)
    assert all(owner() is None for owner in retained)


def test_admission_cleanup_join_failure_does_not_replace_initiating_error(
    monkeypatch,
) -> None:
    class PrivateGraph:
        pass

    primary = RuntimeError("attach failed")
    join_errors = []
    retained = []
    original_join = Thread.join

    def join(thread, timeout=None) -> None:
        if thread.name.startswith("namisync-admission-cleanup-"):
            graph = PrivateGraph()
            retained.append(ref(graph))
            try:
                cause = LookupError("private cleanup join cause")
                cause.graph = graph
                raise cause
            except LookupError as cause:
                error = OSError("cleanup join failed")
                join_errors.append(error)
                raise error from cause
        original_join(thread, timeout)

    def reject(_session_id, _stream) -> None:
        raise primary

    monkeypatch.setattr(Thread, "join", join)
    dispatcher = Dispatcher({"observed": registration(lambda payload: completed)})
    try:
        with pytest.raises(RuntimeError, match="attach failed") as raised:
            dispatcher.submit("observed", b"payload", attach=reject)

        assert raised.value is primary
        assert dispatcher.list() == ()
        assert len(join_errors) == 1
        assert join_errors[0].__traceback__ is None
        assert join_errors[0].__cause__ is None
        assert join_errors[0].__context__ is None
        assert retained[0]() is None
    finally:
        monkeypatch.setattr(Thread, "join", original_join)
        assert dispatcher.shutdown().complete


def test_shutdown_reports_inflight_admission_and_waits_for_cleanup() -> None:
    prepare_entered = Event()
    release_prepare = Event()
    errors = []

    def prepare(request):
        prepare_entered.set()
        assert release_prepare.wait(2)
        return PreparedSession(b"opaque")

    dispatcher = Dispatcher(
        {
            "slow": WorkflowRegistration(
                prepare=prepare,
                open=lambda payload: Invocation(completed),
            )
        }
    )

    def submit() -> None:
        try:
            dispatcher.submit("slow", object())
        except BaseException as error:
            errors.append(error)

    thread = Thread(target=submit)
    thread.start()
    assert prepare_entered.wait(2)
    incomplete = dispatcher.shutdown(timeout=0.05)
    assert not incomplete.complete
    assert incomplete.custody_released
    release_prepare.set()
    thread.join(2)
    assert len(errors) == 1
    assert isinstance(errors[0], AdmissionClosed)
    assert dispatcher.list() == ()
    assert dispatcher.shutdown(timeout=2).complete
