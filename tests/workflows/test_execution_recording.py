from __future__ import annotations

import gc
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from weakref import ref

import pytest

import namisync.workflows.sync as sync_workflow
from namisync.core.events import (
    ItemOutcome,
    PhaseChanged,
    Progress,
    Terminal,
    TerminalSummary,
)
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import (
    Commitment,
    ExecutionSet,
    RecordingSpec,
    TaskRecordingIssue,
    TaskRecordingIssueReason,
    validated_run_id,
)
from namisync.core.integrity import (
    PostCopyCandidate,
    PostCopyRecordIdentity,
    PostCopySelection,
)
from namisync.core.planning import selection_digest
from namisync.core.session import (
    Canceled,
    Disposition,
    FailureDetail,
    OperationResult,
    PauseRequested,
    PhaseResult,
    PhaseStatus,
    RunContext,
    SessionState,
    run_session,
)
from namisync.workflows.models import (
    ExecuteContinuation,
    ExecutionCheckpoint,
    ExecutionRequest,
    VerifyContinuation,
)
from namisync.workflows.sync import run_execution, settle_canceled_execution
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
    _verify_continuation_fixture,
)


def _assert_recording_spec(
    value: object,
    xset: ExecutionSet,
) -> RecordingSpec:
    assert type(value) is RecordingSpec
    assert value.plan is xset.plan
    assert value.selection is xset.selection
    assert value.run_id is xset.run_id
    assert value.commitment is xset.commitment
    assert not hasattr(value, "__dict__")
    assert not hasattr(value, "status")
    assert not hasattr(value, "published_evidence")
    assert not hasattr(value, "recording_reasons")
    return value


def test_recording_spec_rejects_invalid_shallow_shape() -> None:
    xset = _execution_set(_operation(122, 5))

    class _SelectionSubclass(frozenset):
        pass

    class _RunIdSubclass(str):
        pass

    cases = (
        (
            (SimpleNamespace(), xset.selection, xset.run_id, xset.commitment),
            TypeError,
            "plan has the wrong type",
        ),
        (
            (
                xset.plan,
                _SelectionSubclass(xset.selection),
                xset.run_id,
                xset.commitment,
            ),
            TypeError,
            "selection must be an exact frozenset",
        ),
        (
            (
                xset.plan,
                xset.selection,
                _RunIdSubclass(str(xset.run_id)),
                xset.commitment,
            ),
            TypeError,
            "run id must be exact text",
        ),
        (
            (xset.plan, xset.selection, "A" * 32, xset.commitment),
            ValueError,
            "32 lowercase hex digits",
        ),
        (
            (xset.plan, xset.selection, xset.run_id, SimpleNamespace()),
            TypeError,
            "commitment has the wrong type",
        ),
    )

    for arguments, error_type, match in cases:
        with pytest.raises(error_type, match=match):
            RecordingSpec(*arguments)


@pytest.mark.parametrize("owner", ("execute", "verify"))
def test_recording_boundary_exposes_one_immutable_identity_preserving_spec(
    owner: str,
) -> None:
    operation = _operation(123, 5)
    if owner == "execute":
        continuation: ExecuteContinuation | VerifyContinuation = (
            ExecuteContinuation(_execution_set(operation))
        )
    else:
        continuation = _verify_continuation_fixture(operation)
    xset = continuation.execution_set
    seams: list[tuple[str, RecordingSpec]] = []

    class InspectingRecording(_Recording):
        def __init__(self, spec: RecordingSpec) -> None:
            super().__init__()
            self.spec = spec

        def __enter__(self):
            seams.append(("enter", self.spec))
            return super().__enter__()

        def finish(
            self,
            status: SessionState,
            recording: RecordingStatus,
        ) -> None:
            super().finish(status, recording)
            seams.append(("finish", self.spec))

        def __exit__(self, exc_type, exc, traceback) -> None:
            seams.append(("exit", self.spec))
            return super().__exit__(exc_type, exc, traceback)

    opened: list[RecordingSpec] = []

    def open_recording(value: object) -> InspectingRecording:
        spec = _assert_recording_spec(value, xset)
        with pytest.raises(AttributeError):
            setattr(spec, "run_id", validated_run_id("b" * 32))
        with pytest.raises(AttributeError):
            setattr(spec, "status", {})
        opened.append(spec)
        return InspectingRecording(spec)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    dependencies = _deps(
        executor=(
            executor
            if owner == "execute"
            else lambda *args: pytest.fail("execution phase repeated")
        ),
        verifier=_verify_all,
        recordings=[],
    )
    dependencies.open_recording = open_recording

    result = run_execution(
        continuation,
        RunContext(lambda _body: None, lambda: None),
        dependencies,
        resumed=owner == "verify",
    )

    assert result.error is None
    assert [item.item_id for item in result.items] == [str(operation.op_id)]
    assert result.items[0].path == operation.target_rel_path
    assert len(opened) == 1
    assert [name for name, _spec in seams] == ["enter", "finish", "exit"]
    assert all(spec is opened[0] for _name, spec in seams)
    if owner == "execute":
        assert result.status is SessionState.COMPLETED
        assert result.bytes_done == operation.content_bytes
        assert result.bytes_total == operation.content_bytes
        assert xset.status == {operation.op_id: Outcome.SUCCEEDED}
    else:
        assert result.status is SessionState.COMPLETED
        assert result.phases[-1].status is PhaseStatus.COMPLETED
        assert result.phases[-1].items_done == 1
        assert result.phases[-1].bytes_done == operation.content_bytes
        assert result.phases[-1].bytes_total == operation.content_bytes


@pytest.mark.parametrize("owner", ("execute", "verify"))
@pytest.mark.parametrize("route", ("paused-cancel", "fallback-finish"))
def test_cancel_and_fallback_recording_callbacks_receive_only_spec(
    owner: str,
    route: str,
) -> None:
    operation = _operation(132, 5)
    if owner == "execute":
        xset = _execution_set(operation)
        xset.status[operation.op_id] = Outcome.SUCCEEDED
        xset.note_bytes_done(operation.content_bytes)
        continuation: ExecuteContinuation | VerifyContinuation = ExecuteContinuation(
            xset,
            verify_after_execute=True,
        )
    else:
        continuation = _verify_continuation_fixture(operation)
        continuation.candidates.note_bytes_processed(operation.content_bytes)
        continuation.candidates.mark_completed(
            str(operation.op_id),
            operation.content_bytes,
        )
        xset = continuation.execution_set
    seams: list[tuple[str, RecordingSpec]] = []

    if route == "paused-cancel":
        class InspectingRecording(_Recording):
            def __init__(self, spec: RecordingSpec) -> None:
                super().__init__()
                self.spec = spec

            def __enter__(self):
                seams.append(("enter", self.spec))
                return super().__enter__()

            def finish(self, status, recording):
                super().finish(status, recording)
                seams.append(("finish", self.spec))

            def __exit__(self, exc_type, exc, traceback) -> None:
                seams.append(("exit", self.spec))
                return super().__exit__(exc_type, exc, traceback)

        def open_recording(value: object) -> InspectingRecording:
            spec = _assert_recording_spec(value, xset)
            seams.append(("open", spec))
            return InspectingRecording(spec)

        result = settle_canceled_execution(
            continuation,
            Disposition.RAN,
            SimpleNamespace(open_recording=open_recording),
        )
    else:
        dependencies = _deps(
            executor=lambda *args: pytest.fail("execution unexpectedly started"),
            verifier=lambda *args: pytest.fail("verification unexpectedly started"),
            recordings=[],
        )
        dependencies.observer = lambda *args: (_ for _ in ()).throw(
            OSError("preflight unavailable")
        )

        def finish_existing_recording(
            value: object,
            status: SessionState,
            recording: RecordingStatus,
        ) -> None:
            spec = _assert_recording_spec(value, xset)
            seams.append(("fallback", spec))

        dependencies.finish_existing_recording = finish_existing_recording
        result = run_execution(
            continuation,
            RunContext(lambda _body: None, lambda: None),
            dependencies,
            resumed=True,
        )

    assert seams
    assert all(spec is seams[0][1] for _name, spec in seams)
    if route == "paused-cancel":
        assert [name for name, _spec in seams] == [
            "open",
            "enter",
            "finish",
            "exit",
        ]
        assert result.canceled
        assert result.error is None
        assert result.status is (
            SessionState.CANCELED
            if owner == "execute"
            else SessionState.COMPLETED
        )
    else:
        assert [name for name, _spec in seams] == ["fallback"]
        assert not result.canceled
        assert result.error == FailureDetail(
            "OSError",
            "preflight unavailable",
        )
        assert result.status is (
            SessionState.FAILED
            if owner == "execute"
            else SessionState.COMPLETED
        )


@pytest.mark.parametrize("owner", ("execute", "verify"))
@pytest.mark.parametrize("seam", ("finish", "exit"))
def test_captured_alias_mutation_at_recording_boundary_preserves_truth(
    owner: str,
    seam: str,
) -> None:
    operation = _operation(123, 5)
    if owner == "execute":
        continuation: ExecuteContinuation | VerifyContinuation = (
            ExecuteContinuation(_execution_set(operation))
        )
    else:
        continuation = _verify_continuation_fixture(operation)

    def mutate_captured_alias() -> None:
        if owner == "execute":
            continuation.execution_set.status.clear()
            continuation.execution_set.bytes_done_high_water = 0
        else:
            assert isinstance(continuation, VerifyContinuation)
            continuation.candidates._completed_bytes.clear()
            continuation.candidates._processed_bytes = 0

    class MutatingRecording(_Recording):
        def finish(
            self,
            status: SessionState,
            recording: RecordingStatus,
        ) -> None:
            super().finish(status, recording)
            if seam == "finish":
                mutate_captured_alias()

        def __exit__(self, exc_type, exc, traceback) -> None:
            if seam == "exit":
                mutate_captured_alias()
            return super().__exit__(exc_type, exc, traceback)

    recording = MutatingRecording()

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    dependencies = _deps(
        executor=(
            executor
            if owner == "execute"
            else lambda *args: pytest.fail("execution phase repeated")
        ),
        verifier=_verify_all,
        recordings=[],
    )
    dependencies.open_recording = lambda _spec: recording

    result = run_execution(
        continuation,
        RunContext(lambda _body: None, lambda: None),
        dependencies,
        resumed=owner == "verify",
    )

    assert [item.item_id for item in result.items] == [str(operation.op_id)]
    assert result.items[0].path == operation.target_rel_path
    assert result.error is not None
    assert result.error.type_name == "ValueError"
    if owner == "execute":
        assert result.status is SessionState.FAILED
        assert result.bytes_done == operation.content_bytes
        assert result.bytes_total == operation.content_bytes
        assert result.error.message == "executor changed an existing settlement"
    else:
        assert result.status is SessionState.COMPLETED
        assert result.phases[-1].status is PhaseStatus.INCOMPLETE
        assert result.phases[-1].items_done == 1
        assert result.phases[-1].bytes_done == operation.content_bytes
        assert result.phases[-1].bytes_total == operation.content_bytes
        assert result.error.message == (
            "post-copy prior completion changed during collaboration"
        )


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        ("issues", "execution recording issues changed before execution"),
        ("omitted", "execution omission witness changed before execution"),
    ),
)
def test_finish_alias_mutation_preserves_safe_terminal_projection(
    mutation: str,
    message: str,
) -> None:
    operation = _operation(4019, 4)
    xset = _execution_set(operation)
    initial_issue = TaskRecordingIssue(
        TaskRecordingIssueReason.FINAL_FLUSH_FAILED,
        "flush unavailable",
    )
    xset.recording_issues = (initial_issue,)
    xset.omitted_detail_count = 1
    continuation = ExecuteContinuation(xset)

    def mutate_captured_alias() -> None:
        if mutation == "issues":
            xset.recording_issues = (
                *xset.recording_issues,
                TaskRecordingIssue(
                    TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
                    "hostile suffix",
                ),
            )
        else:
            xset.omitted_detail_count += 1

    class MutatingRecording(_Recording):
        def finish(self, status, recording):
            super().finish(status, recording)
            mutate_captured_alias()

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        execution_set.note_bytes_done(operation.content_bytes)
        return OperationResult(
            SessionState.COMPLETED,
            recording=RecordingStatus.DEGRADED,
            recording_issues=execution_set.recording_issues,
            omitted_detail_count=execution_set.omitted_detail_count,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    dependencies = _deps(
        executor=executor,
        verifier=_verify_all,
        recordings=[],
    )
    dependencies.open_recording = lambda _spec: MutatingRecording()

    result = run_execution(
        continuation,
        RunContext(lambda _body: None, lambda: None),
        dependencies,
    )

    assert result.status is SessionState.FAILED
    assert result.bytes_done == operation.content_bytes
    assert result.recording_issues == (initial_issue,)
    assert result.omitted_detail_count == 1
    assert result.error == FailureDetail("ValueError", message)


@pytest.mark.parametrize("owner", ("execute", "verify"))
@pytest.mark.parametrize("route", ("paused-cancel", "fallback-finish"))
def test_captured_alias_mutation_preserves_cancel_and_fallback_truth(
    owner: str,
    route: str,
) -> None:
    operation = _operation(132, 5)
    if owner == "execute":
        xset = _execution_set(operation)
        xset.status[operation.op_id] = Outcome.SUCCEEDED
        xset.note_bytes_done(operation.content_bytes)
        continuation: ExecuteContinuation | VerifyContinuation = ExecuteContinuation(
            xset,
            verify_after_execute=True,
        )
    else:
        continuation = _verify_continuation_fixture(operation)
        continuation.candidates.note_bytes_processed(operation.content_bytes)
        continuation.candidates.mark_completed(
            str(operation.op_id),
            operation.content_bytes,
        )
        xset = continuation.execution_set

    def mutate_captured_alias() -> None:
        if owner == "execute":
            xset.status.clear()
            xset.bytes_done_high_water = 0
        else:
            assert isinstance(continuation, VerifyContinuation)
            continuation.candidates._completed_bytes.clear()
            continuation.candidates._processed_bytes = 0

    if route == "paused-cancel":
        class MutatingRecording(_Recording):
            def finish(self, status, recording):
                super().finish(status, recording)
                mutate_captured_alias()

        result = settle_canceled_execution(
            continuation,
            Disposition.RAN,
            SimpleNamespace(
                open_recording=lambda _spec: MutatingRecording()
            ),
        )
    else:
        dependencies = _deps(
            executor=lambda *args: pytest.fail("execution unexpectedly started"),
            verifier=lambda *args: pytest.fail("verification unexpectedly started"),
            recordings=[],
        )
        dependencies.observer = lambda *args: (_ for _ in ()).throw(
            OSError("preflight unavailable")
        )
        dependencies.finish_existing_recording = (
            lambda _spec, status, recording: mutate_captured_alias()
        )
        result = run_execution(
            continuation,
            RunContext(lambda _body: None, lambda: None),
            dependencies,
            resumed=True,
        )

    assert not result.canceled
    assert result.error is not None
    assert result.error.type_name == "ValueError"
    if owner == "execute":
        assert result.status is SessionState.FAILED
        assert result.phases[-1].status is PhaseStatus.FAILED
        assert result.phases[-1].items_done == 1
        assert result.phases[-1].bytes_done == operation.content_bytes
        assert result.bytes_done == operation.content_bytes
        assert result.error.message == "executor changed an existing settlement"
    else:
        assert result.status is SessionState.COMPLETED
        assert result.phases[-1].status is PhaseStatus.INCOMPLETE
        assert result.phases[-1].items_done == 1
        assert result.phases[-1].bytes_done == operation.content_bytes
        assert result.error.message == (
            "post-copy prior completion changed during collaboration"
        )


def test_recording_finish_failure_preserves_already_failed_resume_projection() -> None:
    xset = _execution_set(_operation(65))
    finished: list[tuple[SessionState, RecordingStatus]] = []

    def fail_preflight(*args):
        raise OSError("preflight failure")

    def fail_existing_recording(
        _spec: RecordingSpec,
        status: SessionState,
        recording: RecordingStatus,
    ) -> None:
        finished.append((status, recording))
        raise RuntimeError("existing recording finish failure")

    deps = _deps(executor=lambda *args: None, verifier=lambda *args: None, recordings=[])
    deps.observer = fail_preflight
    deps.open_recording = lambda *_args: pytest.fail("recording unexpectedly opened")
    deps.finish_existing_recording = fail_existing_recording
    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert finished == [(SessionState.FAILED, RecordingStatus.OK)]
    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail("OSError", "preflight failure")
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in result.recording_issues) == (
        TaskRecordingIssueReason.FINISH_FAILED,
    )


def test_existing_recording_finish_contains_spec_failure_inside_guard(monkeypatch) -> None:
    xset = _execution_set(_operation(65))
    deps = _deps(executor=lambda *args: None, verifier=lambda *args: None, recordings=[])
    deps.observer = lambda *args: (_ for _ in ()).throw(OSError("preflight failure"))
    finished: list[RecordingSpec] = []
    deps.finish_existing_recording = lambda spec, _status, _recording: finished.append(spec)

    monkeypatch.setattr(
        sync_workflow,
        "_recording_spec",
        lambda _xset: (_ for _ in ()).throw(ValueError("recording spec failure")),
    )
    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert finished == []
    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail("OSError", "preflight failure")
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in result.recording_issues) == (
        TaskRecordingIssueReason.FINISH_FAILED,
    )


def test_verify_present_close_failure_retains_execution_task_issue() -> None:
    operation = _operation(65)
    xset = _execution_set(operation)
    recording = _Recording(exit_fails=True)

    def executor(execution_set, context, *args):
        item = _settle(execution_set, context, operation, evidence=_evidence(operation))
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    deps = _deps(executor=executor, verifier=_verify_all, recordings=[])
    deps.open_recording = lambda _spec: recording
    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        deps,
    )

    assert result.status is SessionState.COMPLETED
    assert len(result.phases) == 2
    assert result.recording is xset.recording is RecordingStatus.DEGRADED
    assert result.recording_issues == xset.recording_issues
    assert tuple(issue.reason for issue in result.recording_issues) == (
        TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
    )


def test_canceled_open_failure_passes_degraded_axis_to_fallback_finisher() -> None:
    xset = _execution_set(_operation(65))
    finished: list[tuple[SessionState, RecordingStatus]] = []

    def fail_open(*args):
        raise OSError("recording open failure")

    result = settle_canceled_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        Disposition.RAN,
        SimpleNamespace(
            open_recording=fail_open,
            finish_existing_recording=lambda _spec, status, recording: (
                finished.append((status, recording))
            ),
        ),
    )

    assert result.status is SessionState.CANCELED
    assert result.recording is RecordingStatus.DEGRADED
    assert finished == [(SessionState.CANCELED, RecordingStatus.DEGRADED)]
    assert tuple(issue.reason for issue in result.recording_issues) == (
        TaskRecordingIssueReason.RECORDING_OPEN_FAILED,
    )


@pytest.mark.parametrize("boundary", ["enter", "exit"])
def test_recording_boundary_failure_preserves_execution_truth(boundary: str) -> None:
    operation = _operation(65, 9)
    xset = _execution_set(operation)
    xset.note_bytes_done(4)
    recording = _Recording(
        enter_fails=boundary == "enter",
        exit_fails=boundary == "exit",
    )
    executor_calls = 0
    finished_without_open: list[tuple[SessionState, RecordingStatus]] = []

    def executor(execution_set, context, recorder, policies, fs):
        nonlocal executor_calls
        del recorder, policies, fs
        executor_calls += 1
        item = _settle(execution_set, context, operation)
        execution_set.note_bytes_done(9)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=9,
            bytes_total=9,
        )

    deps = _deps(
        executor=executor,
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = lambda _spec: recording
    deps.finish_existing_recording = (
        lambda _spec, status, recording_status: finished_without_open.append(
            (status, recording_status)
        )
    )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert executor_calls == (0 if boundary == "enter" else 1)
    assert result.status is (
        SessionState.FAILED if boundary == "enter" else SessionState.COMPLETED
    )
    assert result.phases == ()
    assert result.bytes_done == (4 if boundary == "enter" else 9)
    assert result.bytes_total == 9
    assert result.recording is RecordingStatus.DEGRADED
    assert result.error is not None
    assert result.error.type_name == "OSError"
    assert result.error.message == f"recording {boundary} failed"
    assert xset.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        (
            TaskRecordingIssueReason.RECORDING_OPEN_FAILED
            if boundary == "enter"
            else TaskRecordingIssueReason.RECORDING_CLOSE_FAILED
        ),
    )
    assert finished_without_open == (
        [(SessionState.FAILED, RecordingStatus.DEGRADED)]
        if boundary == "enter"
        else []
    )


class _FatalRecordingDiagnosticError(RuntimeError):
    def __init__(
        self,
        diagnostic: str,
        failure: BaseException,
        references: list[ref[_PrivateWorkflowFrameValue]],
    ) -> None:
        super().__init__("recorder failed")
        self.diagnostic = diagnostic
        self.failure = failure
        self.references = references

    def __str__(self) -> str:
        if self.diagnostic == "str":
            _raise_with_private_workflow_frame(
                self.failure,
                self.references,
            )
        return super().__str__()

    @property
    def filename(self) -> str:
        if self.diagnostic == "filename":
            _raise_with_private_workflow_frame(
                self.failure,
                self.references,
            )
        return "recording.db"


class _HostileNotePause(PauseRequested):
    def add_note(self, note: str) -> None:
        del note
        raise AssertionError("dynamic add_note was invoked")


class _CorruptNotesPause(PauseRequested):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.__notes__ = "caller-owned corrupt notes"


@pytest.mark.parametrize("diagnostic", ["str", "logical"])
@pytest.mark.parametrize("boundary", ["factory", "enter", "finish", "exit"])
def test_recording_diagnostic_failure_preserves_workflow_truth(
    boundary: str, diagnostic: str
) -> None:
    xset = _execution_set(_operation(65, 9))
    xset.note_bytes_done(4)
    primary = _UnrenderableRecordingError(diagnostic)
    references: list[ref[_PrivateWorkflowFrameValue]] = []

    class Recording(_Recording):
        def __enter__(self):
            if boundary == "enter":
                _raise_with_private_workflow_frame(primary, references)
            return self

        def __exit__(self, exc_type, exc, traceback) -> None:
            if boundary == "exit":
                _raise_with_private_workflow_frame(primary, references)

        def finish(self, status, recording_status) -> None:
            super().finish(status, recording_status)
            if boundary == "finish":
                _raise_with_private_workflow_frame(primary, references)

    recording = Recording()

    def open_recording(_spec):
        if boundary == "factory":
            _raise_with_private_workflow_frame(primary, references)
        return recording

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, xset.plan.operations[0])
        execution_set.note_bytes_done(9)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=9,
            bytes_total=9,
        )

    deps = _deps(
        executor=executor,
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = open_recording
    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    open_failed = boundary in {"factory", "enter"}
    reason = (
        TaskRecordingIssueReason.RECORDING_OPEN_FAILED if open_failed else
        TaskRecordingIssueReason.FINISH_FAILED if boundary == "finish" else
        TaskRecordingIssueReason.RECORDING_CLOSE_FAILED
    )
    assert result.status is (
        SessionState.FAILED if open_failed else SessionState.COMPLETED
    )
    assert result.bytes_done == (4 if open_failed else 9)
    assert result.bytes_total == 9
    assert result.recording is xset.recording is RecordingStatus.DEGRADED
    assert tuple((issue.reason, issue.detail) for issue in result.recording_issues) == (
        (reason, None),
    )
    assert result.recording_issues == xset.recording_issues
    assert result.omitted_detail_count == xset.omitted_detail_count == 0
    if boundary == "finish":
        assert result.error is None
    else:
        assert result.error is not None
        assert result.error.type_name == type(primary).__name__
        assert result.error.message == "recording diagnostic unavailable"
    gc.collect()
    assert references and all(reference() is None for reference in references)


@pytest.mark.parametrize("diagnostic", ["str", "filename"])
def test_recording_process_fatal_diagnostic_cannot_mask_primary(
    diagnostic: str,
) -> None:
    xset = _execution_set(_operation(65, 9))
    xset.note_bytes_done(4)
    primary_references: list[ref[_PrivateWorkflowFrameValue]] = []
    diagnostic_references: list[ref[_PrivateWorkflowFrameValue]] = []
    diagnostic_failure = KeyboardInterrupt("diagnostic interrupted")
    primary = _FatalRecordingDiagnosticError(
        diagnostic,
        diagnostic_failure,
        diagnostic_references,
    )

    def fail_open(*args: object) -> None:
        del args
        _raise_with_private_workflow_frame(primary, primary_references)

    deps = _deps(
        executor=lambda *args: pytest.fail("execution unexpectedly started"),
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = fail_open

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail(
        "_FatalRecordingDiagnosticError",
        "recording diagnostic unavailable",
    )
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple((issue.reason, issue.detail) for issue in result.recording_issues) == (
        (TaskRecordingIssueReason.RECORDING_OPEN_FAILED, None),
    )
    gc.collect()
    assert primary_references and all(
        reference() is None for reference in primary_references
    )
    assert diagnostic_references and all(
        reference() is None for reference in diagnostic_references
    )


def test_recording_exit_truth_tests_once_and_retires_suppressed_failure() -> None:
    xset = _execution_set(_operation(66, 8))
    primary = KeyboardInterrupt("suppressed finish failure")
    references: list[ref[_PrivateWorkflowFrameValue]] = []
    truth_tests = 0

    class Truthy:
        def __bool__(self) -> bool:
            nonlocal truth_tests
            truth_tests += 1
            return True

    class Recording(_Recording):
        def finish(self, status, recording_status) -> None:
            del status, recording_status
            _raise_with_private_workflow_frame(primary, references)

        def __exit__(self, exc_type, exc, traceback) -> object:
            assert exc is primary
            return Truthy()

    result = settle_canceled_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        Disposition.RAN,
        SimpleNamespace(open_recording=lambda _spec: Recording()),
    )

    assert result.status is SessionState.CANCELED
    assert result.error is None
    assert truth_tests == 1
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_recording_exit_truthiness_failure_preserves_python_behavior() -> None:
    xset = _execution_set(_operation(67, 8))
    primary = PauseRequested("execution paused")
    truth_failure = LookupError("recording exit truthiness failed")
    references: list[ref[_PrivateWorkflowFrameValue]] = []
    truth_tests = 0

    class HostileTruth:
        def __bool__(self) -> bool:
            nonlocal truth_tests
            truth_tests += 1
            _raise_with_private_workflow_frame(truth_failure, references)

    class Recording(_Recording):
        def __exit__(self, exc_type, exc, traceback) -> object:
            assert exc is primary
            return HostileTruth()

    def pause_executor(*args: object) -> None:
        del args
        raise primary

    deps = _deps(
        executor=pause_executor,
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = lambda _spec: Recording()

    with pytest.raises(LookupError) as raised:
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            RunContext(lambda body: None, lambda: None),
            deps,
        )

    assert raised.value is truth_failure
    assert truth_tests == 1
    assert truth_failure.__context__ is None
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_recording_close_diagnostic_failure_preserves_primary_filesystem_error() -> None:
    primary = OSError("primary filesystem error")

    class Recording(_Recording):
        def __exit__(self, exc_type, exc, traceback) -> None:
            raise _UnrenderableRecordingError()

    def executor(*args):
        raise primary

    deps = _deps(executor=executor, verifier=lambda *args: None, recordings=[])
    deps.open_recording = lambda _spec: Recording()
    result = run_execution(
        ExecuteContinuation(_execution_set(_operation(65)), verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
    )

    assert result.status is SessionState.FAILED
    assert result.error is not None
    assert result.error.type_name == "OSError"
    assert result.error.message == "primary filesystem error"
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple((issue.reason, issue.detail) for issue in result.recording_issues) == (
        (TaskRecordingIssueReason.RECORDING_CLOSE_FAILED, None),
    )


@pytest.mark.parametrize(
    "primary_type",
    [PauseRequested, _HostileNotePause, _CorruptNotesPause, KeyboardInterrupt],
)
def test_recording_diagnostic_failure_cannot_mask_escaping_primary(
    primary_type: type[BaseException],
) -> None:
    xset = _execution_set(_operation(65))
    primary = primary_type("primary execution failure")
    references: list[ref[_PrivateWorkflowFrameValue]] = []

    class Recording(_Recording):
        def __exit__(self, exc_type, exc, traceback) -> None:
            raise _UnrenderableRecordingError()

    def executor(*args):
        _raise_with_private_workflow_frame(primary, references)

    def capture(value):
        if value.execution_set.recording is RecordingStatus.DEGRADED:
            raise _UnrenderableRecordingError()

    deps = _deps(executor=executor, verifier=lambda *args: None, recordings=[])
    deps.open_recording = lambda _spec: Recording()
    with pytest.raises(primary_type) as raised:
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            RunContext(lambda body: None, lambda: None),
            deps,
            continuation_sink=capture,
        )

    assert raised.value is primary
    assert xset.recording is RecordingStatus.DEGRADED
    assert tuple((issue.reason, issue.detail) for issue in xset.recording_issues) == (
        (TaskRecordingIssueReason.RECORDING_CLOSE_FAILED, None),
    )
    if isinstance(primary, _CorruptNotesPause):
        assert primary.__notes__ == "caller-owned corrupt notes"
    else:
        assert primary.__notes__ == [
            "recording degradation continuation capture also failed: "
            "_UnrenderableRecordingError: recording diagnostic unavailable",
            "recording context exit also failed: "
            "_UnrenderableRecordingError: recording diagnostic unavailable",
        ]
    gc.collect()
    assert references and all(reference() is None for reference in references)


@pytest.mark.parametrize("boundary", ["enter", "finish", "exit"])
def test_recording_diagnostic_failure_preserves_canceled_settlement(boundary: str) -> None:
    xset = _execution_set(_operation(66, 8))
    xset.note_bytes_done(5)
    primary = _UnrenderableRecordingError()

    class Recording(_Recording):
        def __enter__(self):
            if boundary == "enter":
                raise primary
            return self

        def __exit__(self, exc_type, exc, traceback) -> None:
            if boundary == "exit":
                raise primary

        def finish(self, status, recording_status) -> None:
            if boundary == "finish":
                raise primary

    result = settle_canceled_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        Disposition.RAN,
        SimpleNamespace(
            open_recording=lambda _spec: Recording(),
            finish_existing_recording=lambda _spec, _status, _recording: None,
        ),
    )

    reason = {
        "enter": TaskRecordingIssueReason.RECORDING_OPEN_FAILED,
        "finish": TaskRecordingIssueReason.FINISH_FAILED,
        "exit": TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
    }[boundary]
    assert result.status is SessionState.CANCELED
    assert result.canceled
    assert result.bytes_done == 5
    assert result.bytes_total == 8
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple((issue.reason, issue.detail) for issue in result.recording_issues) == (
        (reason, None),
    )
    if boundary == "finish":
        assert result.error is None
    else:
        assert result.error is not None
        assert result.error.type_name == type(primary).__name__
        assert result.error.message == "recording diagnostic unavailable"


@pytest.mark.parametrize("fallback", ["entry-cancel", "preflight"])
def test_recording_diagnostic_failure_contains_fallback_finish(fallback: str) -> None:
    xset = _execution_set(_operation(66, 8))

    def fail_finish(*args):
        raise _UnrenderableRecordingError()

    def cancel_open(*args):
        raise Canceled()

    def fail_preflight(*args):
        raise OSError("preflight unavailable")

    deps = _deps(
        executor=lambda *args: pytest.fail("execution unexpectedly started"),
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    if fallback == "entry-cancel":
        deps.open_recording = cancel_open
    else:
        deps.observer = fail_preflight
    deps.finish_existing_recording = fail_finish

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert result.status is (
        SessionState.CANCELED if fallback == "entry-cancel" else SessionState.FAILED
    )
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple((issue.reason, issue.detail) for issue in result.recording_issues) == (
        (TaskRecordingIssueReason.FINISH_FAILED, None),
    )
    if fallback != "entry-cancel":
        assert result.error is not None
        assert result.error.type_name == "OSError"
        assert result.error.message == "preflight unavailable"


def test_recording_open_primary_survives_secondary_emission_diagnostic_failure() -> None:
    selected, excluded = _operation(65), _operation(66)
    initial = _execution_set(selected, excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset({excluded.op_id}),
        commitment=Commitment(initial.plan.fingerprint, selection_digest(selection), NOW),
    )

    def fail_open(*args):
        raise OSError("recording unavailable")

    def fail_exclusion(body):
        if isinstance(body, ItemOutcome):
            raise _UnrenderableRecordingError()

    deps = _deps(
        executor=lambda *args: pytest.fail("execution unexpectedly started"),
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = fail_open
    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(fail_exclusion, lambda: None),
        deps,
    )

    assert result.status is SessionState.FAILED
    assert result.error is not None
    assert result.error.type_name == "OSError"
    assert result.error.message == "recording unavailable"
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in result.recording_issues) == (
        TaskRecordingIssueReason.RECORDING_OPEN_FAILED,
    )
    assert result.phases[0].error == (
        "OSError: recording unavailable; outcome emission also failed: "
        "_UnrenderableRecordingError: recording diagnostic unavailable"
    )


@pytest.mark.parametrize("boundary", ["factory", "enter"])
def test_recording_entry_pause_remains_cooperative_control(boundary: str) -> None:
    operation = _operation(70, 9)
    xset = _execution_set(operation)
    xset.note_bytes_done(5)
    events: list[object] = []
    open_calls = 0
    executor_calls = 0
    finished_without_open: list[tuple[SessionState, RecordingStatus]] = []

    class PauseOnEnter:
        def __enter__(self):
            raise PauseRequested()

        def __exit__(self, exc_type, exc, traceback) -> None:
            pytest.fail("recording exit unexpectedly reached")

    def open_recording(spec):
        nonlocal open_calls
        _assert_recording_spec(spec, xset)
        open_calls += 1
        if boundary == "factory":
            raise PauseRequested()
        return PauseOnEnter()

    def executor(execution_set, context, recorder, policies, fs):
        nonlocal executor_calls
        del execution_set, context, recorder, policies, fs
        executor_calls += 1
        pytest.fail("executor unexpectedly started")

    deps = _deps(
        executor=executor,
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = open_recording
    deps.finish_existing_recording = (
        lambda _spec, status, recording_status: finished_without_open.append(
            (status, recording_status)
        )
    )

    with pytest.raises(PauseRequested):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            RunContext(events.append, lambda: None),
            deps,
            resumed=True,
        )

    assert open_calls == 1
    assert executor_calls == 0
    assert finished_without_open == []
    assert xset.bytes_done_high_water == 5
    assert not any(isinstance(event, Terminal) for event in events)


@pytest.mark.parametrize("boundary", ["factory", "enter"])
def test_recording_entry_cancel_uses_continuation_authority_without_reopen(
    boundary: str,
) -> None:
    operation = _operation(71, 9)
    xset = _execution_set(operation)
    xset.note_bytes_done(5)
    events: list[object] = []
    settled: list[tuple[SessionState, OperationResult | None]] = []
    published: list[OperationResult] = []
    open_calls = 0
    executor_calls = 0
    finished_without_open: list[tuple[SessionState, RecordingStatus]] = []

    class CancelOnEnter:
        def __enter__(self):
            raise Canceled()

        def __exit__(self, exc_type, exc, traceback) -> None:
            pytest.fail("recording exit unexpectedly reached")

    def open_recording(spec):
        nonlocal open_calls
        _assert_recording_spec(spec, xset)
        open_calls += 1
        if boundary == "factory":
            raise Canceled()
        return CancelOnEnter()

    def executor(execution_set, context, recorder, policies, fs):
        nonlocal executor_calls
        del execution_set, context, recorder, policies, fs
        executor_calls += 1
        pytest.fail("executor unexpectedly started")

    deps = _deps(
        executor=executor,
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = open_recording
    deps.finish_existing_recording = (
        lambda _spec, status, recording_status: finished_without_open.append(
            (status, recording_status)
        )
    )

    def work(context: RunContext) -> OperationResult:
        context.emit(PhaseChanged("execute"))
        context.emit(
            Progress(
                "execute",
                items_done=0,
                items_total=1,
                bytes_done=1,
                bytes_total=9,
                current_path=operation.target_rel_path,
                item_id=str(operation.op_id),
                item_type="operation",
                item_attempt_id="d" * 32,
                item_bytes_done=1,
                item_bytes_total=9,
            )
        )
        return run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            context,
            deps,
            resumed=True,
        )

    outcome = run_session(
        work,
        emit=events.append,
        checkpoint=lambda: None,
        settle=lambda state, result: settled.append((state, result)),
        finalize_audit=lambda result: RecordingStatus.OK,
        publish_result=published.append,
    )

    assert not outcome.paused
    assert outcome.result is not None
    assert outcome.result.status is SessionState.CANCELED
    assert outcome.result.canceled
    assert outcome.result.disposition is Disposition.RAN
    assert outcome.result.error is None
    assert outcome.result.bytes_done == 5
    assert outcome.result.bytes_total == 9
    assert open_calls == 1
    assert executor_calls == 0
    assert finished_without_open == [
        (SessionState.CANCELED, RecordingStatus.OK)
    ]
    assert settled == [(SessionState.CANCELED, outcome.result)]
    assert published == [outcome.result]
    assert isinstance(events[-1], Terminal)
    assert events[-1].result == TerminalSummary.from_result(outcome.result)
    assert [event.bytes_done for event in events if isinstance(event, Progress)] == [1]


def test_recording_entry_cancel_attributes_fallback_finish_failure() -> None:
    operation = _operation(72, 9)
    xset = _execution_set(operation)

    def cancel_open(spec):
        _assert_recording_spec(spec, xset)
        raise Canceled()

    def fail_finish(spec, status, recording_status):
        _assert_recording_spec(spec, xset)
        assert status is SessionState.CANCELED
        assert recording_status is RecordingStatus.OK
        raise OSError("fallback finish failed")

    deps = _deps(
        executor=lambda *args: pytest.fail("executor unexpectedly started"),
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = cancel_open
    deps.finish_existing_recording = fail_finish

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert result.status is SessionState.CANCELED
    assert result.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        TaskRecordingIssueReason.FINISH_FAILED,
    )


def test_pause_recording_exit_failure_persists_degraded_continuation() -> None:
    operation = _operation(69, 9)
    xset = _execution_set(operation)
    captured: list[ExecuteContinuation] = []
    recording = _Recording(exit_fails=True)

    def pause_executor(execution_set, context, recorder, policies, fs):
        del execution_set, context, recorder, policies, fs
        raise PauseRequested()

    deps = _deps(
        executor=pause_executor,
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = lambda _spec: recording

    with pytest.raises(PauseRequested) as raised:
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            RunContext(lambda body: None, lambda: None),
            deps,
            continuation_sink=lambda value: captured.append(value),
        )

    assert any(
        "recording context exit also failed" in note
        for note in raised.value.__notes__
    )
    assert xset.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,
    )
    assert captured
    assert isinstance(captured[-1], ExecuteContinuation)
    assert captured[-1].execution_set.recording is RecordingStatus.DEGRADED

    restored = ExecutionCheckpoint(
        ExecutionRequest(captured[-1], NOW)
    ).materialize().continuation
    assert isinstance(restored, ExecuteContinuation)
    assert tuple(
        issue.reason for issue in restored.execution_set.recording_issues
    ) == (TaskRecordingIssueReason.RECORDING_CLOSE_FAILED,)
    canceled_recordings: list[_Recording] = []
    canceled = settle_canceled_execution(
        restored,
        Disposition.RAN,
        _deps(
            executor=lambda *args: pytest.fail("execution reopened"),
            verifier=lambda *args: pytest.fail("verification reopened"),
            recordings=canceled_recordings,
        ),
    )

    assert canceled.status is SessionState.CANCELED
    assert canceled.recording is RecordingStatus.DEGRADED
    assert canceled_recordings[0].finishes == [
        (SessionState.CANCELED, RecordingStatus.DEGRADED)
    ]


def test_verify_recording_open_failure_does_not_rewrite_execution_axis() -> None:
    operation = _operation(68, 6)
    xset = _execution_set(operation)
    evidence = _evidence(operation)
    xset.status[operation.op_id] = Outcome.SUCCEEDED
    xset.published_evidence[operation.op_id] = evidence
    identity = evidence.recorded_identity
    assert identity is not None
    continuation = VerifyContinuation(
        execution_set=xset,
        candidates=PostCopySelection(
            (
                PostCopyCandidate(
                    item_id=str(operation.op_id),
                    root=Path(xset.plan.target_root.path),
                    display_path=operation.target_rel_path,
                    expected_stat=evidence.attestation.subject,
                    copy_attestation=evidence.attestation,
                    recorded_identity=PostCopyRecordIdentity(
                        identity.row_id,
                        identity.location_id,
                        identity.scope_token,
                        identity.rel_path_key,
                    ),
                ),
            )
        ),
        filesystem_status=SessionState.COMPLETED,
        recording=RecordingStatus.OK,
        execute_phase=PhaseResult(
            "execute",
            PhaseStatus.COMPLETED,
            1,
            1,
            6,
            6,
        ),
    )
    deps = _deps(
        executor=lambda *args: pytest.fail("execution unexpectedly repeated"),
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=[],
    )
    deps.open_recording = lambda _spec: _Recording(enter_fails=True)

    result = run_execution(
        continuation,
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    assert result.bytes_done == 6
    assert result.bytes_total == 6
    assert result.phases[0] == continuation.execute_phase
    assert result.phases[1].status is PhaseStatus.INCOMPLETE
    assert result.error is not None
    assert result.error.type_name == "OSError"
    assert xset.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        TaskRecordingIssueReason.RECORDING_OPEN_FAILED,
    )
