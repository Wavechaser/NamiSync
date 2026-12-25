from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import sleep

import pytest

from namisync.core.events import ItemOutcome, PhaseChanged, Progress
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import ItemRecordingReason, RecordingSpec
from namisync.core.integrity import (
    IntegrityOutcome,
    IntegrityReason,
    IntegrityResult,
    RecordDisposition,
)
from namisync.core.pathing import to_extended_length_path
from namisync.core.preflight import Refusal, RefusalCode, Verdict
from namisync.core.session import (
    Disposition,
    OperationResult,
    PauseRequested,
    PhaseStatus,
    RunContext,
    SessionState,
)
from namisync.db.connections import connect_ledger_reader
from namisync.dispatcher import Dispatcher, InProcessResourceLockProvider
from namisync.interfaces.service import _workflow_registry
from namisync.modules.verifier import verify_post_copy
from namisync.workflows.models import (
    ExecuteContinuation,
    ExecutionCheckpoint,
    PlanRequest,
    VerifyContinuation,
)
from namisync.workflows.runtime import EXECUTION_KIND, PLAN_KIND, LocalWorkflowRuntime
from namisync.workflows.views import operation_result_view
from tests.workflows._post_execution_fixtures import (
    NOW,
    _evidence,
    _wait_for_session,
)


def test_real_runtime_copy_readback_uses_one_finished_run(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    content = b"one real execute-to-verify handoff"
    (source / "file.bin").write_bytes(content)
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    original_verifier_context = runtime._deps.verifier_context
    runtime._deps = replace(
        runtime._deps,
        executor_policies=replace(
            runtime._deps.executor_policies,
            progress_interval_seconds=0,
        ),
        verifier_context=lambda context: replace(
            original_verifier_context(context),
            progress_interval_seconds=0,
        ),
    )
    events: list[object] = []
    context = RunContext(events.append, lambda: None)
    try:
        plan_request = PlanRequest(
            request_id="c" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        plan_result = runtime.open_plan(
            runtime.prepare_plan(plan_request).checkpoint
        ).run(context)
        assert plan_result.status is SessionState.COMPLETED
        execution = runtime.commit_plan(
            plan_request.request_id,
            run_id="d" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        result = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        ).run(context)
    finally:
        runtime.close()

    assert result.status is SessionState.COMPLETED
    assert [phase.phase for phase in result.phases] == ["execute", "verify"]
    assert [phase.bytes_done for phase in result.phases] == [
        len(content),
        len(content),
    ]
    assert [item.item_type for item in result.items] == [
        "operation",
        "integrity",
    ]
    operation = result.items[0]
    assert isinstance(operation, ItemOutcome)
    execute_phase = next(
        index
        for index, event in enumerate(events)
        if isinstance(event, PhaseChanged) and event.phase == "execute"
    )
    verify_phase = next(
        index
        for index, event in enumerate(events)
        if isinstance(event, PhaseChanged) and event.phase == "verify"
    )
    execute_progress = [
        event
        for event in events[execute_phase + 1 : verify_phase]
        if isinstance(event, Progress)
        and event.item_id == operation.item_id
    ]
    verify_progress = [
        event
        for event in events[verify_phase + 1 :]
        if isinstance(event, Progress)
        and event.item_id == operation.item_id
    ]
    assert execute_progress and verify_progress
    assert all(
        event.phase == "execute" and event.item_type == "operation"
        for event in execute_progress
    )
    assert all(
        event.phase == "verify" and event.item_type == "operation"
        for event in verify_progress
    )
    integrity = result.items[1]
    assert isinstance(integrity, IntegrityOutcome)
    assert integrity.item_type == "integrity"
    assert integrity.phase == "verify"
    assert integrity.item_id == operation.item_id
    assert integrity.result is IntegrityResult.VERIFIED
    integrity_index = events.index(integrity)
    verify_active_index = next(
        index
        for index, event in enumerate(events)
        if isinstance(event, Progress)
        and event.phase == "verify"
        and event.item_id == integrity.item_id
    )
    verify_clear_index = next(
        index
        for index, event in enumerate(
            events[integrity_index + 1 :],
            integrity_index + 1,
        )
        if isinstance(event, Progress)
        and event.phase == "verify"
        and event.item_id is None
    )
    assert verify_phase < verify_active_index < integrity_index < verify_clear_index
    assert (target / "file.bin").read_bytes() == content

    connection = connect_ledger_reader(tmp_path / "ledger.db")
    try:
        rows = connection.execute(
            """SELECT run_token, ended_at, filesystem_status, recording_status
                 FROM runs"""
        ).fetchall()
    finally:
        connection.close()
    assert len(rows) == 1
    assert rows[0]["run_token"] == "d" * 32
    assert rows[0]["ended_at"] is not None
    assert rows[0]["filesystem_status"] == SessionState.COMPLETED.value
    assert rows[0]["recording_status"] == RecordingStatus.OK.value


@pytest.mark.skipif(os.name != "nt", reason="Windows extended-length paths")
def test_long_path_plan_preflight_execute_verify_and_rerun_converge(
    tmp_path: Path,
) -> None:
    source = (
        tmp_path
        / "source-root"
        / ("s" * 90)
        / ("t" * 90)
    )
    target = (
        tmp_path
        / "target-root"
        / ("u" * 90)
        / ("v" * 90)
    )
    assert len(str(source)) > 260
    assert len(str(target)) > 260
    os.makedirs(to_extended_length_path(str(source)))
    os.makedirs(to_extended_length_path(str(target)))
    source_payloads = {
        "copied.bin": b"long-path plan to verified publication",
        "updated.bin": b"new long-path update content",
    }
    for relative_path, payload in source_payloads.items():
        with open(
            to_extended_length_path(str(source / relative_path)), "wb"
        ) as stream:
            stream.write(payload)
    target_payloads = {
        "updated.bin": b"displaced update content",
        "removed.bin": b"target-only trash content",
    }
    for relative_path, payload in target_payloads.items():
        with open(
            to_extended_length_path(str(target / relative_path)), "wb"
        ) as stream:
            stream.write(payload)

    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    context = RunContext(lambda body: None, lambda: None)

    def cycle(request_id: str, run_id: str):
        request = PlanRequest(request_id, str(source), str(target))
        planned = runtime.open_plan(
            runtime.prepare_plan(request).checkpoint
        ).run(context)
        assert planned.status is SessionState.COMPLETED
        artifact = runtime.get_plan(request_id)
        assert artifact is not None
        execution = runtime.commit_plan(
            request_id,
            run_id=run_id,
            committed_at=NOW,
            verify_after_execute=True,
        )
        result = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        ).run(context)
        return artifact, runtime.get_plan_review(request_id), result

    try:
        artifact, review, result = cycle("1" * 32, "2" * 32)
        rerun_artifact, rerun_review, rerun = cycle("3" * 32, "4" * 32)
    finally:
        runtime.close()

    assert not artifact.plan.source_root.path.startswith("\\\\?\\")
    assert not artifact.plan.target_root.path.startswith("\\\\?\\")
    assert artifact.plan.trash_on_update
    assert sorted(operation.kind for operation in review.operations) == [
        "copy",
        "trash",
        "update",
    ]
    assert result.status is SessionState.COMPLETED
    integrity = [
        item for item in result.items if isinstance(item, IntegrityOutcome)
    ]
    assert len(integrity) == 2
    assert all(item.result is IntegrityResult.VERIFIED for item in integrity)
    for relative_path, payload in source_payloads.items():
        destination = target / relative_path
        assert len(str(destination)) > 260
        with open(
            to_extended_length_path(str(destination)), "rb"
        ) as stream:
            assert stream.read() == payload
    assert not os.path.exists(
        to_extended_length_path(str(target / "removed.bin"))
    )
    for relative_path, payload in target_payloads.items():
        displaced = target / ".synctrash" / ("2" * 32) / relative_path
        with open(
            to_extended_length_path(str(displaced)), "rb"
        ) as stream:
            assert stream.read() == payload

    assert not rerun_artifact.plan.source_root.path.startswith("\\\\?\\")
    assert not rerun_artifact.plan.target_root.path.startswith("\\\\?\\")
    assert {
        operation.kind for operation in rerun_review.operations
    } == {"noop"}
    assert len(rerun_review.operations) == 2
    assert rerun.status is SessionState.COMPLETED


def test_xv_8_pause_resume_runs_linked_verify_and_retains_terminal_history(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    ledger_path = tmp_path / "ledger.db"
    history_path = tmp_path / "history.db"
    source.mkdir()
    target.mkdir()
    content = b"retained compound history"
    (source / "file.bin").write_bytes(content)
    runtime = LocalWorkflowRuntime(ledger_path, history_path)
    original_executor = runtime._deps.executor
    entered = Event()
    executor_calls = 0

    def pause_once_then_execute(execution_set, context, recorder, policies, fs):
        nonlocal executor_calls
        executor_calls += 1
        if executor_calls == 1:
            entered.set()
            while True:
                context.checkpoint()
                sleep(0.005)
        return original_executor(execution_set, context, recorder, policies, fs)

    runtime._deps = replace(runtime._deps, executor=pause_once_then_execute)
    dispatcher = Dispatcher(
        _workflow_registry(runtime),
        lock_provider=InProcessResourceLockProvider(),
        clock=runtime.clock,
        audit_observer_factory=runtime.audit_observer,
    )
    run_id = "8" * 32
    try:
        request = PlanRequest(
            request_id="7" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        plan_session = dispatcher.submit(PLAN_KIND, request)
        plan_record = _wait_for_session(
            dispatcher,
            plan_session,
            SessionState.COMPLETED,
        )
        assert plan_record.result is not None
        execution = runtime.commit_plan(
            request.request_id,
            run_id=run_id,
            committed_at=NOW,
            verify_after_execute=True,
        )
        execution_session = dispatcher.submit(EXECUTION_KIND, execution)
        assert entered.wait(2)
        assert dispatcher.pause(execution_session).accepted
        _wait_for_session(dispatcher, execution_session, SessionState.PAUSED)
        assert dispatcher.resume(execution_session).accepted
        execution_record = _wait_for_session(
            dispatcher,
            execution_session,
            SessionState.COMPLETED,
        )
        assert execution_record.result is not None
        live = operation_result_view(execution_record.result)
    finally:
        shutdown = dispatcher.shutdown()
        runtime.close()
    assert shutdown.complete
    assert executor_calls == 2
    assert (target / "file.bin").read_bytes() == content
    assert [
        (phase.phase, phase.status, phase.bytes_done, phase.bytes_total)
        for phase in execution_record.result.phases
    ] == [
        ("execute", PhaseStatus.COMPLETED, len(content), len(content)),
        ("verify", PhaseStatus.COMPLETED, len(content), len(content)),
    ]

    connection = connect_ledger_reader(ledger_path)
    try:
        ledger_rows = connection.execute(
            """SELECT run_token, ended_at, filesystem_status, recording_status
                 FROM runs"""
        ).fetchall()
    finally:
        connection.close()
    assert len(ledger_rows) == 1
    ledger = ledger_rows[0]
    assert ledger["run_token"] == run_id
    assert ledger["ended_at"] is not None
    assert ledger["filesystem_status"] == SessionState.COMPLETED.value
    assert ledger["recording_status"] == RecordingStatus.OK.value

    reopened = LocalWorkflowRuntime(ledger_path, history_path)
    try:
        retained = reopened.get_history_summary(run_id)
        retained_items = reopened.get_history_items(run_id)
        listed = reopened.list_history()
    finally:
        reopened.close()

    assert retained.completion_status == "finalized"
    assert retained.filesystem_status == SessionState.COMPLETED.value
    assert retained.recording_status == RecordingStatus.OK.value
    assert retained.canceled is False
    assert retained.integrity_status == live.integrity
    assert retained.headline == live.headline
    assert [
        (
            item.item.item_type,
            item.item.phase,
            item.item.result,
        )
        for item in retained_items.items
    ] == [
        ("operation", "execute", "succeeded"),
        ("integrity", "verify", "verified"),
    ]
    assert [
        (
            phase.phase,
            phase.status,
            phase.items_done,
            phase.items_total,
            phase.bytes_done,
            phase.bytes_total,
            phase.error,
        )
        for phase in retained.phases
    ] == [
        ("execute", "completed", 1, 1, str(len(content)), str(len(content)), None),
        ("verify", "completed", 1, 1, str(len(content)), str(len(content)), None),
    ]
    assert [item.run_token for item in listed] == [run_id]
    assert listed[0].phases == retained.phases
    assert listed[0].item_count == retained.item_count == 2


def test_terminal_history_retains_rolled_back_attempted_byte_high_water(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    ledger_path = tmp_path / "ledger.db"
    history_path = tmp_path / "history.db"
    source.mkdir()
    target.mkdir()
    content = b"rolled back work"
    (source / "file.bin").write_bytes(content)

    class FailBeforePublication:
        def copy(
            self,
            source_stream,
            target_stream,
            *,
            chunk_size: int,
            checkpoint,
            on_chunk,
        ):
            del chunk_size
            checkpoint()
            attempted = source_stream.read(8)
            assert len(attempted) == 8
            assert target_stream.write(attempted) == 8
            on_chunk(8)
            raise OSError("injected failure before publication")

    runtime = LocalWorkflowRuntime(ledger_path, history_path)
    runtime._deps = replace(
        runtime._deps,
        executor_policies=replace(
            runtime._deps.executor_policies,
            copy_backend=FailBeforePublication(),
            progress_interval_seconds=0,
        ),
    )
    dispatcher = Dispatcher(
        _workflow_registry(runtime),
        lock_provider=InProcessResourceLockProvider(),
        clock=runtime.clock,
        audit_observer_factory=runtime.audit_observer,
    )
    run_id = "c" * 32
    try:
        request = PlanRequest(
            request_id="b" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        execution = runtime.commit_plan(
            request.request_id,
            run_id=run_id,
            committed_at=NOW,
            verify_after_execute=False,
        )
        session_id = dispatcher.submit(EXECUTION_KIND, execution)
        record = _wait_for_session(
            dispatcher,
            session_id,
            SessionState.FAILED,
        )
    finally:
        shutdown = dispatcher.shutdown()
        runtime.close()
    assert shutdown.complete

    assert record.result is not None
    assert record.result.status is SessionState.FAILED
    assert record.result.disposition is Disposition.RAN
    assert record.result.phases == ()
    assert (record.result.bytes_done, record.result.bytes_total) == (
        8,
        len(content),
    )
    assert [
        item.outcome
        for item in record.result.items
        if isinstance(item, ItemOutcome)
    ] == [Outcome.FAILED]
    assert not (target / "file.bin").exists()
    assert not tuple(target.glob("*.synctmp-*"))

    reopened = LocalWorkflowRuntime(ledger_path, history_path)
    try:
        retained = reopened.get_history_summary(run_id)
    finally:
        reopened.close()

    assert retained.completion_status == "finalized"
    assert retained.filesystem_status == SessionState.FAILED.value
    assert retained.phases == ()
    assert (retained.bytes_done, retained.bytes_total) == ("8", str(len(content)))


@pytest.mark.parametrize(
    ("drift_kind", "expected"),
    [
        ("stable-bytes", IntegrityResult.MISMATCHED),
        ("stat", IntegrityResult.MODIFIED),
    ],
)
def test_xv_6_readback_keeps_copy_success_for_mismatch_and_stat_drift(
    tmp_path: Path,
    drift_kind: str,
    expected: IntegrityResult,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file.bin").write_bytes(b"abcdef")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )

    def drift_then_verify(selection, context, recorder):
        candidate = selection.pending[0]
        path = candidate.root / candidate.display_path
        if drift_kind == "stable-bytes":
            path.write_bytes(b"ABCDEF")
            os.utime(
                path,
                ns=(
                    candidate.expected_stat.mtime_ns,
                    candidate.expected_stat.mtime_ns,
                ),
            )
        else:
            changed = candidate.expected_stat.mtime_ns + 10_000_000_000
            os.utime(path, ns=(changed, changed))
        return verify_post_copy(selection, context, recorder)

    runtime._deps = replace(runtime._deps, verifier=drift_then_verify)
    context = RunContext(lambda body: None, lambda: None)
    try:
        request = PlanRequest(
            request_id="3" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(context)
        execution = runtime.commit_plan(
            request.request_id,
            run_id="4" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        result = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        ).run(context)
    finally:
        runtime.close()

    operation = next(
        item for item in result.items if isinstance(item, ItemOutcome)
    )
    integrity = next(
        item for item in result.items if isinstance(item, IntegrityOutcome)
    )
    assert result.status is SessionState.COMPLETED
    assert operation.outcome is Outcome.SUCCEEDED
    assert integrity.result is expected
    assert (
        integrity.reason is IntegrityReason.HASH_MISMATCH
        if expected is IntegrityResult.MISMATCHED
        else integrity.reason is IntegrityReason.STAT_CHANGED
    )


def test_xv_6_stale_conditional_recording_degrades_only_recording(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file.bin").write_bytes(b"verified but stale")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )

    class StaleRecorder:
        def record_integrity(self, command):
            del command
            return RecordDisposition.STALE

    def stale_then_verify(selection, context, recorder):
        del recorder
        return verify_post_copy(selection, context, StaleRecorder())

    runtime._deps = replace(runtime._deps, verifier=stale_then_verify)
    context = RunContext(lambda body: None, lambda: None)
    try:
        request = PlanRequest(
            request_id="5" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(context)
        execution = runtime.commit_plan(
            request.request_id,
            run_id="6" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        result = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        ).run(context)
    finally:
        runtime.close()

    operation = next(
        item for item in result.items if isinstance(item, ItemOutcome)
    )
    integrity = next(
        item for item in result.items if isinstance(item, IntegrityOutcome)
    )
    assert result.status is SessionState.COMPLETED
    assert operation.outcome is Outcome.SUCCEEDED
    assert integrity.result is IntegrityResult.VERIFIED
    assert integrity.reason is IntegrityReason.RECORDING_STALE
    assert integrity.record_disposition is RecordDisposition.STALE
    assert integrity.recording is RecordingStatus.DEGRADED
    assert result.recording is RecordingStatus.DEGRADED


def test_xv_2_copy_record_failure_still_builds_rowless_candidate(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file.bin").write_bytes(b"published without ledger row")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    original_open = runtime._open_recording

    class FaultingRecorder:
        def __init__(self, recorder) -> None:
            self._recorder = recorder

        def record_copied(self, op_id, attestation):
            del op_id, attestation
            raise RuntimeError("copy ledger transaction failed")

        def __getattr__(self, name: str):
            return getattr(self._recorder, name)

    class FaultingRecording:
        def __init__(self, inner) -> None:
            self._inner = inner
            self.recorder = None

        def __enter__(self):
            opened = self._inner.__enter__()
            self.recorder = FaultingRecorder(opened.recorder)
            return self

        def __exit__(self, exc_type, exc, traceback) -> None:
            return self._inner.__exit__(exc_type, exc, traceback)

        def finish(self, status, recording) -> None:
            self._inner.finish(status, recording)

    def open_faulting_recording(value: object) -> FaultingRecording:
        assert type(value) is RecordingSpec
        inner = original_open(value)
        assert inner._spec is value
        assert not hasattr(inner, "_xset")
        return FaultingRecording(inner)

    runtime._deps = replace(
        runtime._deps,
        open_recording=open_faulting_recording,
    )
    context = RunContext(lambda body: None, lambda: None)
    try:
        request = PlanRequest(
            request_id="7" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(context)
        execution = runtime.commit_plan(
            request.request_id,
            run_id="8" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        result = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        ).run(context)
    finally:
        runtime.close()

    operation = next(
        item for item in result.items if isinstance(item, ItemOutcome)
    )
    integrity = next(
        item for item in result.items if isinstance(item, IntegrityOutcome)
    )
    assert operation.outcome is Outcome.SUCCEEDED
    assert integrity.result is IntegrityResult.VERIFIED
    assert integrity.row_id is None
    assert integrity.location_id is None
    assert integrity.reason is IntegrityReason.RECORDING_ERROR
    assert result.recording is RecordingStatus.DEGRADED
    assert (target / "file.bin").read_bytes() == b"published without ledger row"


def test_xv_3_verify_pause_reopens_same_unfinished_run(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file.bin").write_bytes(b"pause and reopen")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    current_phase: list[str | None] = [None]
    pause_verify = [True]

    def emit(body: object) -> None:
        if isinstance(body, PhaseChanged):
            current_phase[0] = body.phase

    def checkpoint() -> None:
        if current_phase[0] == "verify" and pause_verify[0]:
            pause_verify[0] = False
            raise PauseRequested()

    context = RunContext(emit, checkpoint)
    try:
        request = PlanRequest(
            request_id="e" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        execution = runtime.commit_plan(
            request.request_id,
            run_id="f" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        invocation = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        )
        with pytest.raises(PauseRequested):
            invocation.run(context)
        snapshot = invocation.snapshot()
        resumed = snapshot.materialize()
        assert isinstance(resumed.continuation, VerifyContinuation)

        connection = connect_ledger_reader(runtime.ledger_path)
        try:
            paused_rows = connection.execute(
                "SELECT run_token, ended_at FROM runs"
            ).fetchall()
        finally:
            connection.close()
        assert [(row["run_token"], row["ended_at"]) for row in paused_rows] == [
            ("f" * 32, None)
        ]

        result = runtime.open_execution(snapshot).run(context)
    finally:
        runtime.close()

    assert result.status is SessionState.COMPLETED
    assert [item.item_type for item in result.items] == ["integrity"]
    connection = connect_ledger_reader(tmp_path / "ledger.db")
    try:
        rows = connection.execute(
            "SELECT run_token, ended_at, filesystem_status FROM runs"
        ).fetchall()
    finally:
        connection.close()
    assert len(rows) == 1
    assert rows[0]["run_token"] == "f" * 32
    assert rows[0]["ended_at"] is not None
    assert rows[0]["filesystem_status"] == SessionState.COMPLETED.value


def test_resumed_execute_preflight_refusal_finishes_existing_partial_run(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "a.bin").write_bytes(b"first")
    (source / "b.bin").write_bytes(b"second!")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    settled: list[ItemOutcome] = []
    pause_once = [True]

    def emit(body: object) -> None:
        if isinstance(body, ItemOutcome) and body.outcome is Outcome.SUCCEEDED:
            settled.append(body)

    def checkpoint() -> None:
        if len(settled) == 1 and pause_once[0]:
            pause_once[0] = False
            raise PauseRequested()

    try:
        request = PlanRequest(
            request_id="3" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        execution = runtime.commit_plan(
            request.request_id,
            run_id="4" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        invocation = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        )
        with pytest.raises(PauseRequested):
            invocation.run(RunContext(emit, checkpoint))
        snapshot = invocation.snapshot()
        paused = snapshot.materialize()
        assert isinstance(paused.continuation, ExecuteContinuation)
        assert len(paused.execution_set.status) == 1
        assert len(settled) == 1

        connection = connect_ledger_reader(runtime.ledger_path)
        try:
            open_row = connection.execute(
                """SELECT run_token, started_at, ended_at
                     FROM runs"""
            ).fetchone()
        finally:
            connection.close()
        assert open_row is not None
        assert open_row["run_token"] == "4" * 32
        assert open_row["ended_at"] is None
        original_started_at = open_row["started_at"]

        runtime._deps = replace(
            runtime._deps,
            preflight=lambda review, world: Verdict(
                False,
                (
                    Refusal(
                        RefusalCode.ROOT_CHANGED,
                        detail="target changed during execute pause",
                    ),
                ),
                world,
            ),
        )
        resumed_events: list[object] = []
        result = runtime.open_execution(snapshot).run(
            RunContext(resumed_events.append, lambda: None)
        )
    finally:
        runtime.close()

    assert result.status is SessionState.FAILED
    assert result.disposition is Disposition.RAN
    assert result.phases[0].status is PhaseStatus.FAILED
    assert result.phases[0].items_done == 1
    assert result.phases[0].items_total == 2
    assert result.error is not None
    assert result.error.type_name == "ExecutionResumePreflightRefused"
    assert not any(
        isinstance(body, PhaseChanged) and body.phase == "verify"
        for body in resumed_events
    )
    assert len(tuple(target.glob("*.bin"))) == 1

    connection = connect_ledger_reader(tmp_path / "ledger.db")
    try:
        rows = connection.execute(
            """SELECT run_token, started_at, ended_at, filesystem_status
                 FROM runs"""
        ).fetchall()
    finally:
        connection.close()
    assert len(rows) == 1
    assert rows[0]["run_token"] == "4" * 32
    assert rows[0]["started_at"] == original_started_at
    assert rows[0]["ended_at"] is not None
    assert rows[0]["filesystem_status"] == SessionState.FAILED.value


@pytest.mark.parametrize(("detail", "message"), [
    ("fault-injected resume refusal", "root_changed: fault-injected resume refusal"),
    ("界" * 330, "root_changed"),
], ids=["short", "long"])
def test_real_resumed_verify_preflight_refusal_finishes_existing_run(
    tmp_path: Path, detail: str, message: str,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file.bin").write_bytes(b"preflight refusal")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    phase: list[str | None] = [None]
    should_pause = [True]

    def emit(body: object) -> None:
        if isinstance(body, PhaseChanged):
            phase[0] = body.phase

    def checkpoint() -> None:
        if phase[0] == "verify" and should_pause[0]:
            should_pause[0] = False
            raise PauseRequested()

    try:
        request = PlanRequest(
            request_id="9" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        execution = runtime.commit_plan(
            request.request_id,
            run_id="a" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        invocation = runtime.open_execution(
            runtime.prepare_execution(execution).checkpoint
        )
        with pytest.raises(PauseRequested):
            invocation.run(RunContext(emit, checkpoint))
        snapshot = invocation.snapshot()

        runtime._deps = replace(
            runtime._deps,
            preflight=lambda review, world: Verdict(
                False,
                (
                    Refusal(
                        RefusalCode.ROOT_CHANGED,
                        detail=detail,
                    ),
                ),
                world,
            ),
        )
        result = runtime.open_execution(snapshot).run(
            RunContext(lambda body: None, lambda: None)
        )
    finally:
        runtime.close()

    assert result.status is SessionState.COMPLETED
    assert not result.canceled
    assert result.phases[0].status is PhaseStatus.COMPLETED
    assert result.phases[1].status is PhaseStatus.INCOMPLETE
    assert result.phases[1].items_done == 0
    assert result.error is not None
    assert result.error.type_name == "VerificationPreflightRefused"
    assert result.error.message == message
    assert result.phases[1].error == f"{result.error.type_name}: {result.error.message}"
    assert len(result.phases[1].error.encode("utf-8")) <= 1024

    connection = connect_ledger_reader(tmp_path / "ledger.db")
    try:
        rows = connection.execute(
            "SELECT run_token, ended_at, filesystem_status FROM runs"
        ).fetchall()
    finally:
        connection.close()
    assert len(rows) == 1
    assert rows[0]["run_token"] == "a" * 32
    assert rows[0]["ended_at"] is not None
    assert rows[0]["filesystem_status"] == SessionState.COMPLETED.value


def test_dispatcher_paused_execute_cancel_finishes_same_run_without_verify(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "a.bin").write_bytes(b"first")
    (source / "b.bin").write_bytes(b"second")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    entered = Event()
    executor_calls = 0

    def pauseable_executor(execution_set, context, recorder, policies, fs):
        nonlocal executor_calls
        del execution_set, recorder, policies, fs
        executor_calls += 1
        entered.set()
        while True:
            context.checkpoint()
            sleep(0.005)

    runtime._deps = replace(runtime._deps, executor=pauseable_executor)
    dispatcher = Dispatcher(
        _workflow_registry(runtime),
        lock_provider=InProcessResourceLockProvider(),
        clock=runtime.clock,
        audit_observer_factory=runtime.audit_observer,
    )
    try:
        request = PlanRequest(
            request_id="5" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        execution = runtime.commit_plan(
            request.request_id,
            run_id="6" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        session_id = dispatcher.submit(EXECUTION_KIND, execution)
        assert entered.wait(2)
        assert dispatcher.pause(session_id).accepted
        _wait_for_session(dispatcher, session_id, SessionState.PAUSED)
        assert dispatcher.cancel(session_id).accepted
        record = _wait_for_session(
            dispatcher,
            session_id,
            SessionState.CANCELED,
        )
        assert not dispatcher.cancel(session_id).accepted
    finally:
        shutdown = dispatcher.shutdown()
        runtime.close()

    assert shutdown.complete
    assert executor_calls == 1
    assert record.result is not None
    assert record.result.status is SessionState.CANCELED
    assert record.result.canceled
    assert record.result.disposition is Disposition.RAN
    assert len(record.result.phases) == 1
    assert record.result.phases[0].phase == "execute"
    assert record.result.phases[0].status is PhaseStatus.CANCELED
    assert record.result.phases[0].items_done == 0
    assert record.result.phases[0].items_total == 2

    connection = connect_ledger_reader(tmp_path / "ledger.db")
    try:
        rows = connection.execute(
            """SELECT run_token, ended_at, filesystem_status
                 FROM runs"""
        ).fetchall()
    finally:
        connection.close()
    assert len(rows) == 1
    assert rows[0]["run_token"] == "6" * 32
    assert rows[0]["ended_at"] is not None
    assert rows[0]["filesystem_status"] == SessionState.CANCELED.value
    assert tuple(target.iterdir()) == ()


def test_dispatcher_pause_resume_retains_v6_item_attribution_and_attestation(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file.bin").write_bytes(b"transient evidence")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    entered = Event()
    executor_calls = 0

    def pause_after_attributed_settlement(
        execution_set, context, recorder, policies, fs
    ):
        nonlocal executor_calls
        del recorder, policies, fs
        executor_calls += 1
        operation = execution_set.plan.operations[0]
        if operation.op_id not in execution_set.status:
            item = ItemOutcome(
                str(operation.op_id),
                operation.kind.value,
                operation.target_rel_path,
                Outcome.SUCCEEDED,
                recording=RecordingStatus.DEGRADED,
                recording_reason=ItemRecordingReason.RECORD_WRITE_FAILED,
            )
            context.emit(item)
            execution_set.published_evidence[operation.op_id] = _evidence(
                operation,
                recorded=False,
            )
            execution_set.status[operation.op_id] = Outcome.SUCCEEDED
            execution_set.note_item_recording_failure(
                operation.op_id,
                ItemRecordingReason.RECORD_WRITE_FAILED,
            )
            entered.set()
            while True:
                context.checkpoint()
                sleep(0.005)
        return OperationResult(
            SessionState.COMPLETED,
            recording=execution_set.recording,
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    runtime._deps = replace(
        runtime._deps,
        executor=pause_after_attributed_settlement,
    )
    dispatcher = Dispatcher(
        _workflow_registry(runtime),
        lock_provider=InProcessResourceLockProvider(),
        clock=runtime.clock,
        audit_observer_factory=runtime.audit_observer,
    )
    try:
        request = PlanRequest(
            request_id="9" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        execution = runtime.commit_plan(
            request.request_id,
            run_id="a" * 32,
            committed_at=NOW,
            verify_after_execute=False,
        )
        session_id = dispatcher.submit(EXECUTION_KIND, execution)
        assert entered.wait(2)
        assert dispatcher.pause(session_id).accepted
        paused = _wait_for_session(
            dispatcher,
            session_id,
            SessionState.PAUSED,
        )
        assert type(paused.checkpoint) is ExecutionCheckpoint
        carried = paused.checkpoint.materialize().execution_set
        operation = carried.plan.operations[0]
        assert carried.recording_reasons == {
            operation.op_id: ItemRecordingReason.RECORD_WRITE_FAILED
        }
        assert carried.published_evidence[
            operation.op_id
        ].recorded_identity is None

        assert dispatcher.resume(session_id).accepted
        terminal = _wait_for_session(
            dispatcher,
            session_id,
            SessionState.COMPLETED,
        )
    finally:
        shutdown = dispatcher.shutdown()
        runtime.close()

    assert shutdown.complete
    assert executor_calls == 2
    assert terminal.checkpoint is None
    assert terminal.result is not None
    assert terminal.result.recording is RecordingStatus.DEGRADED


def test_dispatcher_paused_verify_cancel_uses_runtime_compound_settlement(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "file.bin").write_bytes(b"dispatcher cancel")
    runtime = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    entered = Event()
    verifier_calls = 0

    def pauseable_verifier(selection, context, recorder):
        nonlocal verifier_calls
        del selection, recorder
        verifier_calls += 1
        entered.set()
        while True:
            context.run.checkpoint()
            sleep(0.005)

    runtime._deps = replace(runtime._deps, verifier=pauseable_verifier)
    dispatcher = Dispatcher(
        _workflow_registry(runtime),
        lock_provider=InProcessResourceLockProvider(),
        clock=runtime.clock,
        audit_observer_factory=runtime.audit_observer,
    )
    try:
        request = PlanRequest(
            request_id="1" * 32,
            source_path=str(source),
            target_path=str(target),
        )
        runtime.open_plan(runtime.prepare_plan(request).checkpoint).run(
            RunContext(lambda body: None, lambda: None)
        )
        execution = runtime.commit_plan(
            request.request_id,
            run_id="2" * 32,
            committed_at=NOW,
            verify_after_execute=True,
        )
        session_id = dispatcher.submit(EXECUTION_KIND, execution)
        assert entered.wait(2)
        assert dispatcher.pause(session_id).accepted
        _wait_for_session(dispatcher, session_id, SessionState.PAUSED)
        assert dispatcher.cancel(session_id).accepted
        record = _wait_for_session(
            dispatcher,
            session_id,
            SessionState.CANCELED,
        )
        assert not dispatcher.cancel(session_id).accepted
        assert dispatcher.shutdown().complete
    finally:
        runtime.close()

    assert verifier_calls == 1
    assert record.result is not None
    live = operation_result_view(record.result)
    assert record.result.status is SessionState.COMPLETED
    assert record.result.canceled
    assert [phase.status for phase in record.result.phases] == [
        PhaseStatus.COMPLETED,
        PhaseStatus.CANCELED,
    ]
    assert [item.item_type for item in record.result.items] == ["operation"]

    connection = connect_ledger_reader(tmp_path / "ledger.db")
    try:
        rows = connection.execute(
            "SELECT run_token, ended_at, filesystem_status FROM runs"
        ).fetchall()
    finally:
        connection.close()
    assert len(rows) == 1
    assert rows[0]["run_token"] == "2" * 32
    assert rows[0]["ended_at"] is not None
    assert rows[0]["filesystem_status"] == SessionState.COMPLETED.value

    reopened = LocalWorkflowRuntime(
        tmp_path / "ledger.db",
        tmp_path / "history.db",
    )
    try:
        history = reopened.get_history_summary("2" * 32)
    finally:
        reopened.close()
    assert history.filesystem_status == SessionState.COMPLETED.value
    assert history.canceled is True
    assert history.integrity_status == live.integrity
    assert history.headline == live.headline
    assert [phase.status for phase in history.phases] == [
        PhaseStatus.COMPLETED.value,
        PhaseStatus.CANCELED.value,
    ]
