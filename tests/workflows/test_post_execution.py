from __future__ import annotations

import gc
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from weakref import ref

import pytest

import namisync.dispatcher.event_bus as dispatcher_event_bus
import namisync.modules.executor.runtime as executor_runtime
import namisync.workflows.sync as sync_workflow
from namisync.core.events import ItemOutcome, Progress, Terminal, TerminalSummary
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import Commitment, ExecutionSet, TaskRecordingIssueReason
from namisync.core.planning import OpId, OperationKind, selection_digest
from namisync.core.session import (
    Canceled,
    Disposition,
    FailureDetail,
    OperationResult,
    PauseRequested,
    PhaseStatus,
    RunContext,
    SessionState,
    StoredSessionRecord,
    run_session,
)
from namisync.db.connections import connect_ledger_reader
from namisync.dispatcher import (
    Dispatcher,
    InMemorySessionStore,
    InProcessResourceLockProvider,
)
from namisync.interfaces.service import _workflow_registry
from namisync.workflows.models import (
    ExecuteContinuation,
    ExecutionCheckpoint,
    ExecutionRequest,
    PlanRequest,
    VerifyContinuation,
)
from namisync.workflows.sync import run_execution
from namisync.workflows.runtime import EXECUTION_KIND, LocalWorkflowRuntime
from tests.workflows._post_execution_fixtures import (
    NOW,
    _PrivateWorkflowFrameValue,
    _Recording,
    _UnrenderableRecordingError,
    _deps,
    _evidence,
    _execution_set,
    _operation,
    _raise_with_private_workflow_frame,
    _settle,
    _verify_all,
    _wait_for_session,
)


def test_sync_dependencies_requires_existing_recording_finisher() -> None:
    with pytest.raises(TypeError, match="finish_existing_recording"):
        sync_workflow.SyncDependencies(
            scanner=object(),
            planner=object(),
            correspondence=object(),
            observation_fs=object(),
            observer=object(),
            preflight=object(),
            executor=object(),
            executor_policies=object(),
            executor_fs=object(),
            verifier=object(),
            verifier_context=object(),
            open_recording=object(),
            save_plan=object(),
            save_execution_details=object(),
        )


def test_xv_7_execute_verify_keeps_phase_bytes_separate() -> None:
    operation = _operation(1, 7)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []
    recorder_ids: list[int] = []

    def executor(execution_set, context, recorder, policies, fs):
        del policies, fs
        recorder_ids.append(id(recorder))
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation),
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=7,
            bytes_total=7,
        )

    def verifier(selection, context, recorder):
        recorder_ids.append(id(recorder))
        return _verify_all(selection, context, recorder)

    events: list[object] = []
    continuations: list[object] = []
    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(events.append, lambda: None),
        _deps(
            executor=executor,
            verifier=verifier,
            recordings=recordings,
        ),
        continuation_sink=continuations.append,
    )

    assert result.status is SessionState.COMPLETED
    assert [item.item_type for item in result.items] == ["operation", "integrity"]
    assert [item.phase for item in result.items] == ["execute", "verify"]
    assert [phase.bytes_done for phase in result.phases] == [7, 7]
    assert [phase.bytes_total for phase in result.phases] == [7, 7]
    assert len(recordings) == 1
    assert recorder_ids[0] == recorder_ids[1] == id(recordings[0].recorder)
    assert recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.OK)
    ]
    assert isinstance(continuations[-1], VerifyContinuation)


@pytest.mark.parametrize(
    ("message", "expected_error", "expected_omissions"),
    [
        ("x" * 1021, f"T: {'x' * 1021}", 0),
        ("x" * 1022, None, 1),
        ("é" * 510 + "a", f"T: {'é' * 510}a", 0),
        ("é" * 510 + "aa", None, 1),
    ],
)
def test_verify_continuation_bounds_the_complete_execute_error(
    message: str,
    expected_error: str | None,
    expected_omissions: int,
) -> None:
    operation = _operation(79, 7)
    xset = _execution_set(operation)
    captured: list[VerifyContinuation] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation),
        )
        return OperationResult(
            SessionState.FAILED,
            items=(item,),
            bytes_done=7,
            bytes_total=7,
            error=FailureDetail("T", message),
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
        continuation_sink=captured.append,
    )

    assert captured[0].execute_phase.error == expected_error
    assert result.phases[0].error == expected_error
    assert result.status is SessionState.FAILED
    assert result.phases[0].items_done == result.phases[0].items_total == 1
    assert result.phases[0].bytes_done == result.phases[0].bytes_total == 7
    assert result.omitted_detail_count == xset.omitted_detail_count
    assert result.omitted_detail_count == expected_omissions


def test_execute_diagnostic_omissions_survive_verify_pause_resume_once() -> None:
    operation = _operation(80, 9)
    xset = _execution_set(operation)
    xset.omitted_detail_count = 2
    captured: list[VerifyContinuation] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation),
        )
        return OperationResult(
            SessionState.FAILED,
            items=(item,),
            bytes_done=9,
            bytes_total=9,
            error=FailureDetail("T", "x" * 1025),
            omitted_detail_count=2,
        )

    def pause_verifier(*args):
        raise PauseRequested()

    with pytest.raises(PauseRequested):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=True),
            RunContext(lambda _body: None, lambda: None),
            _deps(executor=executor, verifier=pause_verifier, recordings=[]),
            continuation_sink=captured.append,
        )

    paused = captured[-1]
    assert paused.execute_phase.error is None
    assert paused.execution_set.omitted_detail_count == 3
    restored = ExecutionCheckpoint(
        ExecutionRequest(paused, NOW)
    ).materialize().continuation
    assert isinstance(restored, VerifyContinuation)
    assert restored.execution_set.omitted_detail_count == 3

    result = run_execution(
        restored,
        RunContext(lambda _body: None, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=_verify_all,
            recordings=[],
        ),
        resumed=True,
    )

    assert result.status is SessionState.FAILED
    assert result.phases[0].error is None
    assert result.omitted_detail_count == 3


def test_verify_continuation_refuses_executor_omission_count_mismatch() -> None:
    operation = _operation(81, 5)
    xset = _execution_set(operation)
    captured: list[VerifyContinuation] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation),
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=5,
            bytes_total=5,
            omitted_detail_count=1,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=lambda *args: pytest.fail("verification unexpectedly started"),
            recordings=[],
        ),
        continuation_sink=captured.append,
    )

    assert not captured
    assert result.status is SessionState.FAILED
    assert result.error is not None
    assert result.error.type_name == "ValueError"
    assert "omitted detail count" in result.error.message
    assert result.omitted_detail_count == xset.omitted_detail_count == 0


def test_normalized_executor_result_is_released_before_continuation_sink(
) -> None:
    class TrackableResult(OperationResult):
        pass

    operation = _operation(82, 6)
    xset = _execution_set(operation)
    producer_refs = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation),
        )
        result = TrackableResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=6,
            bytes_total=6,
        )
        producer_refs.append(ref(result))
        return result

    def inspect_continuation(value):
        assert isinstance(value, VerifyContinuation)
        gc.collect()
        assert producer_refs[-1]() is None

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
        continuation_sink=inspect_continuation,
    )

    assert result.status is SessionState.COMPLETED


def test_continuation_sink_failure_finishes_once_as_execute_failure() -> None:
    operation = _operation(62, 9)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []
    failure = RuntimeError("continuation publication failed")
    references: list[ref[_PrivateWorkflowFrameValue]] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation),
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=9,
            bytes_total=9,
            error=FailureDetail("T", "x" * 1022),
        )

    def reject_continuation(value) -> None:
        del value
        _raise_with_private_workflow_frame(failure, references)

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=lambda *args: pytest.fail("verification unexpectedly started"),
            recordings=recordings,
        ),
        continuation_sink=reject_continuation,
    )

    assert result.status is SessionState.FAILED
    assert len(result.phases) == 1
    assert result.phases[0].phase == "execute"
    assert result.phases[0].status is PhaseStatus.FAILED
    assert result.error is not None
    assert result.error.type_name == "RuntimeError"
    assert result.omitted_detail_count == xset.omitted_detail_count == 1
    assert recordings[0].finishes == [
        (SessionState.FAILED, RecordingStatus.OK)
    ]
    gc.collect()
    assert references and all(reference() is None for reference in references)


@pytest.mark.parametrize(
    "owner",
    ("execution-details", "observer", "preflight", "executor", "verifier"),
)
def test_execution_retires_consumed_callback_failure_frames(owner: str) -> None:
    operation = _operation(83, 9)
    xset = _execution_set(operation)
    if owner == "execution-details":
        xset = replace(xset, commitment=None)
    failure = RuntimeError(f"{owner} failed")
    references: list[ref[_PrivateWorkflowFrameValue]] = []
    recordings: list[_Recording] = []

    def fail(*args: object, **kwargs: object) -> None:
        del args, kwargs
        _raise_with_private_workflow_frame(failure, references)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        if owner == "executor":
            fail()
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation),
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=9,
            bytes_total=9,
        )

    deps = _deps(
        executor=executor,
        verifier=fail if owner == "verifier" else _verify_all,
        recordings=recordings,
    )
    if owner == "execution-details":
        deps.save_execution_details = fail
    elif owner == "observer":
        deps.observer = fail
    elif owner == "preflight":
        deps.preflight = fail

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=owner == "verifier"),
        RunContext(lambda body: None, lambda: None),
        deps,
    )

    assert result.status is (
        SessionState.COMPLETED if owner == "verifier" else SessionState.FAILED
    )
    assert result.error == FailureDetail("RuntimeError", f"{owner} failed")
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_execution_retires_consumed_cancellation_frames() -> None:
    operation = _operation(84, 9)
    xset = _execution_set(operation)
    cancellation = Canceled("executor canceled")
    references: list[ref[_PrivateWorkflowFrameValue]] = []

    def cancel_executor(*args: object) -> None:
        del args
        _raise_with_private_workflow_frame(cancellation, references)

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=cancel_executor,
            verifier=lambda *args: pytest.fail("verification unexpectedly started"),
            recordings=[],
        ),
    )

    assert result.status is SessionState.CANCELED
    assert result.canceled
    assert result.disposition is Disposition.RAN
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_noncompound_execute_exception_uses_execution_checkpoint_counters() -> None:
    first = _operation(63, 5)
    second = _operation(64, 7)
    xset = _execution_set(first, second)
    recordings: list[_Recording] = []
    events: list[object] = []

    def fail_after_unemitted_work(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        context.emit(
            Progress(
                "execute",
                items_done=0,
                items_total=2,
                bytes_done=2,
                bytes_total=12,
                current_path=first.target_rel_path,
                item_id=str(first.op_id),
                item_type="operation",
                item_attempt_id="c" * 32,
                item_bytes_done=2,
                item_bytes_total=first.content_bytes,
            )
        )
        execution_set.note_bytes_done(6)
        raise RuntimeError("executor escaped after authoritative work")

    outcome = run_session(
        lambda context: run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            context,
            _deps(
                executor=fail_after_unemitted_work,
                verifier=lambda *args: pytest.fail(
                    "verification unexpectedly started"
                ),
                recordings=recordings,
            ),
        ),
        emit=events.append,
        checkpoint=lambda: None,
        settle=lambda state, result: None,
        finalize_audit=lambda result: RecordingStatus.OK,
        publish_result=lambda result: None,
    )

    assert outcome.result is not None
    result = outcome.result
    assert result.status is SessionState.FAILED
    assert result.phases == ()
    assert result.bytes_done == 6
    assert result.bytes_total == 12
    assert result.error is not None
    assert result.error.type_name == "RuntimeError"
    assert result.error.message == "executor escaped after authoritative work"
    assert [event.bytes_done for event in events if isinstance(event, Progress)] == [2]
    assert isinstance(events[-1], Terminal)
    assert events[-1].result == TerminalSummary.from_result(result)
    assert recordings[0].finishes == [
        (SessionState.FAILED, RecordingStatus.OK)
    ]


@pytest.mark.parametrize(
    ("execution_exit", "accepted_exclusions", "verify_after_execute", "hostile_sink"),
    [
        (execution_exit, accepted_exclusions, verify_after_execute, False)
        for execution_exit in ("failed", "completed", "canceled")
        for accepted_exclusions in (0, 1)
        for verify_after_execute in (False, True)
    ] + [("completed", 1, True, True)],
)
def test_compound_exclusion_close_failure_retains_terminal_truth(
    execution_exit: str, accepted_exclusions: int, verify_after_execute: bool,
    hostile_sink: bool,
) -> None:
    first, second = _operation(63, 5), _operation(64, 7)
    excluded = (_operation(65, 2), _operation(66, 3))
    initial = _execution_set(first, second, *excluded)
    selection = frozenset({first.op_id, second.op_id})
    xset = replace(
        initial,
        selection=selection,
        commitment=Commitment(initial.plan.fingerprint, selection_digest(selection), NOW),
        user_deselected=frozenset(operation.op_id for operation in excluded),
    )
    recording = _Recording(exit_fails=True)
    events: list[object] = []
    published: list[OperationResult] = []
    rejected = excluded[accepted_exclusions]
    primary = (
        _UnrenderableRecordingError() if hostile_sink
        else RuntimeError("first exclusion sink failure")
    )
    references: list[ref[_PrivateWorkflowFrameValue]] = []
    rejected_calls = 0

    def executor(execution_set, context, *args):
        first_item = _settle(execution_set, context, first, evidence=_evidence(first))
        execution_set.note_bytes_done(6 if execution_exit != "completed" else 12)
        if execution_exit == "failed":
            raise OSError("execution failed before exclusions")
        if execution_exit == "canceled":
            raise Canceled()
        second_item = _settle(execution_set, context, second, evidence=_evidence(second))
        return OperationResult(
            SessionState.COMPLETED,
            items=(first_item, second_item),
            bytes_done=12,
            bytes_total=12,
        )

    def emit(body):
        nonlocal rejected_calls
        if isinstance(body, ItemOutcome) and body.item_id == str(rejected.op_id):
            rejected_calls += 1
            if rejected_calls == 1:
                _raise_with_private_workflow_frame(primary, references)
            raise RuntimeError("later exclusion sink failure")
        events.append(body)

    deps = _deps(
        executor=executor,
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = lambda _spec: recording
    outcome = run_session(
        lambda context: run_execution(
            ExecuteContinuation(xset, verify_after_execute=verify_after_execute),
            context,
            deps,
        ),
        emit=emit,
        checkpoint=lambda: None,
        settle=lambda state, result: None,
        finalize_audit=lambda result: RecordingStatus.OK,
        publish_result=published.append,
    )

    result = outcome.result
    assert result is not None
    assert result.status is SessionState.FAILED
    assert not result.canceled
    assert result.recording is xset.recording is RecordingStatus.DEGRADED
    assert result.recording_issues == xset.recording_issues
    assert tuple(issue.reason for issue in result.recording_issues) == (
        TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
    )
    assert result.error is not None
    assert result.error.type_name == type(primary).__name__
    assert result.error.message == (
        "recording diagnostic unavailable" if hostile_sink
        else "first exclusion sink failure"
    )
    assert rejected_calls == 1
    assert result.bytes_done == (12 if execution_exit == "completed" else 6)
    assert result.bytes_total == 12
    assert len(result.phases) == int(verify_after_execute)
    if verify_after_execute:
        assert result.phases[0].status is PhaseStatus.FAILED
        assert result.phases[0].bytes_done == result.bytes_done
    expected_ids = [str(first.op_id)]
    if execution_exit == "completed":
        expected_ids.append(str(second.op_id))
    expected_ids.extend(str(op.op_id) for op in excluded[:accepted_exclusions])
    assert [item.item_id for item in result.items] == expected_ids
    assert [
        event.item_id for event in events if isinstance(event, ItemOutcome)
    ] == expected_ids
    terminals = [event for event in events if isinstance(event, Terminal)]
    assert len(terminals) == 1
    assert terminals[0].result == TerminalSummary.from_result(result)
    assert published == [result]
    assert recording.finishes == [(SessionState.FAILED, RecordingStatus.OK)]
    gc.collect()
    assert references and all(reference() is None for reference in references)


@pytest.mark.parametrize("verify_after_execute", [False, True])
def test_dispatcher_compound_exclusion_close_failure_survives_checkpoint_scrub(
    tmp_path: Path, monkeypatch, verify_after_execute: bool
) -> None:
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    for name in ("a.bin", "b.bin", "c.bin"):
        (source / name).write_bytes(b"reviewed")
    runtime = LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")
    store = InMemorySessionStore()
    finishes: list[tuple[SessionState, RecordingStatus]] = []
    observed_xsets: list[ExecutionSet] = []
    emitted: list[object] = []
    original_emit = dispatcher_event_bus.EventHub.emit
    original_open = runtime._deps.open_recording

    def fail_executor(execution_set, *args):
        execution_set.note_bytes_done(3)
        observed_xsets.append(execution_set)
        raise OSError("execution failed before exclusions")

    @contextmanager
    def close_failed_recording(spec):
        try:
            with original_open(spec) as recording:
                def finish(status, recording_status):
                    finishes.append((status, recording_status))
                    recording.finish(status, recording_status)

                yield SimpleNamespace(recorder=recording.recorder, finish=finish)
        finally:
            raise OSError("recording close failed")

    def reject_exclusion(hub, body, **kwargs):
        if isinstance(body, ItemOutcome) and body.path == "c.bin":
            raise RuntimeError("exclusion sink failure")
        envelope = original_emit(hub, body, **kwargs)
        emitted.append(body)
        return envelope

    runtime._deps = replace(
        runtime._deps, executor=fail_executor, open_recording=close_failed_recording
    )
    monkeypatch.setattr(dispatcher_event_bus.EventHub, "emit", reject_exclusion)
    dispatcher = Dispatcher(
        _workflow_registry(runtime),
        store=store,
        lock_provider=InProcessResourceLockProvider(),
        clock=runtime.clock,
        audit_observer_factory=runtime.audit_observer,
    )
    try:
        request = PlanRequest(
            request_id="5" * 32, source_path=str(source), target_path=str(target)
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        plan = runtime.get_plan(request.request_id).plan
        execution = runtime.commit_plan(
            request.request_id,
            run_id="6" * 32,
            committed_at=NOW,
            verify_after_execute=verify_after_execute,
            user_deselected=frozenset(
                str(operation.op_id) for operation in plan.operations
                if operation.target_rel_path in {"b.bin", "c.bin"}
            ),
        )
        session_id = dispatcher.submit(EXECUTION_KIND, execution)
        record = _wait_for_session(dispatcher, session_id, SessionState.FAILED)
        stored = next(row for row in store.snapshot() if row.session_id == session_id)
    finally:
        shutdown = dispatcher.shutdown()
        runtime.close()

    assert shutdown.complete
    assert type(stored) is StoredSessionRecord
    assert not hasattr(stored, "checkpoint")
    assert stored.session_id == record.session_id
    assert stored.kind == record.kind
    assert stored.state is record.state
    assert stored.resources == record.resources
    assert stored.supports_pause is record.supports_pause
    assert stored.admission_order == record.admission_order
    assert stored.created_at == record.created_at
    assert stored.started_at == record.started_at
    assert stored.ended_at == record.ended_at
    assert stored.result is record.result
    assert record.checkpoint is None
    result = record.result
    assert result is not None
    assert result.recording is RecordingStatus.DEGRADED
    assert result.recording_issues == observed_xsets[0].recording_issues
    assert tuple(issue.reason for issue in result.recording_issues) == (
        TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
    )
    assert result.error is not None
    assert result.error.message == "exclusion sink failure"
    assert result.bytes_done == 3
    assert result.bytes_total == len(b"reviewed")
    assert [item.path for item in result.items] == ["b.bin"]
    assert [event.path for event in emitted if isinstance(event, ItemOutcome)] == ["b.bin"]
    terminals = [event for event in emitted if isinstance(event, Terminal)]
    assert len(terminals) == 1
    assert terminals[0].result == TerminalSummary.from_result(result)
    assert finishes == [(SessionState.FAILED, RecordingStatus.OK)]


@pytest.mark.parametrize("verify_after_execute", [False, True])
def test_execute_failure_returns_emitted_item_truth(
    verify_after_execute: bool,
) -> None:
    operation = _operation(18, 5)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []
    events: list[object] = []

    def fail_executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        _settle(execution_set, context, operation)
        raise RuntimeError("execution failed after settlement")

    result = run_execution(
        ExecuteContinuation(
            xset,
            verify_after_execute=verify_after_execute,
        ),
        RunContext(events.append, lambda: None),
        _deps(
            executor=fail_executor,
            verifier=lambda *args: pytest.fail(
                "verification started after execution failure"
            ),
            recordings=recordings,
        ),
    )

    result_items = [item for item in result.items if isinstance(item, ItemOutcome)]
    emitted_items = [item for item in events if isinstance(item, ItemOutcome)]
    assert result.status is SessionState.FAILED
    assert emitted_items == result_items
    assert [item.item_id for item in result_items] == [str(operation.op_id)]
    assert result_items[0].outcome is Outcome.SUCCEEDED
    assert len(result.phases) == int(verify_after_execute)


@pytest.mark.parametrize("reject_persistently", [False, True])
def test_committed_copy_receipt_survives_reliable_sink_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reject_persistently: bool,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    content = b"payload"
    (source / "file.bin").write_bytes(content)
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    original_executor = runtime._deps.executor
    execution_sets: list[ExecutionSet] = []

    def observed_executor(execution_set, context, recorder, policies, fs):
        execution_sets.append(execution_set)
        return original_executor(execution_set, context, recorder, policies, fs)

    runtime._deps = replace(
        runtime._deps,
        executor=observed_executor,
        executor_policies=replace(
            runtime._deps.executor_policies,
            progress_interval_seconds=0,
        ),
    )
    retained: list[
        tuple[executor_runtime._EffectJournal, executor_runtime._Settled]
    ] = []
    original_retain = executor_runtime._EffectJournal.retain_pending_settlement

    def tracked_retain(
        journal: executor_runtime._EffectJournal,
        op_id: OpId,
        settled: executor_runtime._Settled,
    ) -> executor_runtime._Settled:
        value = original_retain(journal, op_id, settled)
        retained.append((journal, value))
        return value

    monkeypatch.setattr(
        executor_runtime._EffectJournal,
        "retain_pending_settlement",
        tracked_retain,
    )
    attempted_items: list[ItemOutcome] = []
    accepted: list[object] = []
    published_results: list[OperationResult] = []
    original = OSError("reliable outcome sink failed")
    secondary = OSError("reliable outcome sink still failed")

    def emit(body: object) -> None:
        if isinstance(body, ItemOutcome):
            attempted_items.append(body)
            if len(attempted_items) == 1:
                raise original
            if reject_persistently:
                raise secondary
        accepted.append(body)

    try:
        plan_request = PlanRequest(
            request_id="c" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        plan_result = runtime.open_plan(
            runtime.prepare_plan(plan_request).checkpoint
        ).run(RunContext(lambda _body: None, lambda: None))
        assert plan_result.status is SessionState.COMPLETED
        execution = runtime.commit_plan(
            plan_request.request_id,
            run_id="d" * 32,
            committed_at=NOW,
            verify_after_execute=False,
        )
        invocation = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        )
        session = run_session(
            invocation.run,
            emit=emit,
            checkpoint=lambda: None,
            settle=lambda _state, _result: None,
            finalize_audit=lambda _result: RecordingStatus.OK,
            publish_result=published_results.append,
        )
    finally:
        runtime.close()

    assert len(execution_sets) == 1
    xset = execution_sets[0]
    operation = xset.plan.operations[0]
    assert len(attempted_items) == 2
    assert all(item.outcome is Outcome.SUCCEEDED for item in attempted_items)
    assert all(item.recording is RecordingStatus.OK for item in attempted_items)
    assert len(retained) == 2
    journal, pending = retained[0]
    retry_journal, retry_pending = retained[1]
    assert retry_journal is journal
    assert retry_pending is pending
    assert pending.outcome is Outcome.SUCCEEDED
    assert pending.recording_reason is None
    assert pending.published_evidence is not None
    receipt = pending.published_evidence.recorded_identity
    assert receipt is not None

    assert session.result is not None
    result = session.result
    assert published_results == [result]
    assert result.status is SessionState.FAILED
    assert result.error is not None
    assert result.error.type_name == "OSError"
    assert result.error.message == str(original)
    assert (result.bytes_done, result.bytes_total) == (len(content), len(content))
    accepted_items = tuple(
        body for body in accepted if isinstance(body, ItemOutcome)
    )
    assert result.items == accepted_items
    assert len(accepted_items) == (0 if reject_persistently else 1)
    terminal = next(body for body in accepted if isinstance(body, Terminal))
    assert terminal.result.status is SessionState.FAILED
    assert terminal.result.recording_degraded_items == 0
    final_progress = next(
        body for body in reversed(accepted) if isinstance(body, Progress)
    )
    assert (
        final_progress.items_done,
        final_progress.items_total,
        final_progress.bytes_done,
        final_progress.bytes_total,
    ) == (
        0 if reject_persistently else 1,
        1,
        len(content),
        len(content),
    )

    if reject_persistently:
        assert xset.status == {}
        assert xset.published_evidence == {}
        assert journal.has_active_entry(operation.op_id)
        assert journal.pending_settlement(operation.op_id) is pending
    else:
        assert xset.status == {operation.op_id: Outcome.SUCCEEDED}
        assert xset.published_evidence[operation.op_id].recorded_identity == receipt
        assert not journal.has_active_entry(operation.op_id)
    assert xset.recording_reasons == {}
    assert (target / "file.bin").read_bytes() == content

    connection = connect_ledger_reader(tmp_path / "ledger.db")
    try:
        operations = connection.execute(
            """SELECT operations.op_token, operations.kind, operations.outcome
                 FROM operations
                 JOIN runs ON runs.id = operations.run_id
                WHERE runs.run_token = ?""",
            ("d" * 32,),
        ).fetchall()
        row = connection.execute(
            """SELECT id, location_id, scope_token, rel_path_key
                 FROM inventory WHERE id = ?""",
            (receipt.row_id,),
        ).fetchone()
    finally:
        connection.close()

    assert [
        (value["op_token"], value["kind"], value["outcome"])
        for value in operations
    ] == [(str(operation.op_id), OperationKind.COPY.value, Outcome.SUCCEEDED.value)]
    assert row is not None
    assert str(row["id"]) == receipt.row_id
    assert str(row["location_id"]) == receipt.location_id
    assert row["scope_token"] == receipt.scope_token
    assert row["rel_path_key"] == receipt.rel_path_key
