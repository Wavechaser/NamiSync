from __future__ import annotations

import gc
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from weakref import ref

import pytest
from xxhash import xxh3_128

import namisync.workflows.sync as sync_workflow
from namisync.core.events import ItemOutcome, Progress
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import (
    Commitment,
    ExecutionSet,
    ItemRecordingReason,
    TaskRecordingIssueReason,
    validated_run_id,
)
from namisync.core.integrity import (
    IntegrityOutcome,
    IntegrityResult,
    IntegrityRunResult,
    PostCopyCandidate,
    PostCopyRecordIdentity,
    PostCopySelection,
    ReadStrategy,
    RecordDisposition,
    VerifierContext,
)
from namisync.core.models import VolumeEvidence, VolumeId
from namisync.core.planning import (
    OpId,
    PlanFingerprint,
    plan_fingerprint,
    selection_digest,
)
from namisync.core.preflight import Refusal, RefusalCode, Verdict
from namisync.core.root_authority import RootAuthority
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
)
from namisync.modules.verifier import verify_post_copy
from namisync.workflows.models import (
    ExecuteContinuation,
    ExecutionCheckpoint,
    ExecutionRequest,
    VerifyContinuation,
)
from namisync.workflows.sync import run_execution, settle_canceled_execution
from tests.verifier._verifier_fixtures import (
    _FakeReader,
    _Recorder as _VerifierRecorder,
    _StreamSpec,
)
from tests.workflows._post_execution_fixtures import (
    NOW,
    _PrivateWorkflowFrameValue,
    _Recording,
    _deps,
    _evidence,
    _execution_set,
    _integrity_outcome,
    _observed_world,
    _operation,
    _plan,
    _settle,
    _verify_all,
    _verify_continuation_fixture,
)


def _post_copy_verifier_with(reader, verifier_recorder=None):
    actual_recorder = (
        _VerifierRecorder() if verifier_recorder is None else verifier_recorder
    )

    def verifier(selection, context, recorder):
        del recorder
        return verify_post_copy(
            selection,
            replace(
                context,
                hasher_factory=xxh3_128,
                root_authority=None,
            ),
            actual_recorder,
            reader,
        )

    return verifier


def test_verifier_rejects_aggregate_outcome_missing_from_reliable_emission() -> None:
    class HiddenIntegrityOutcome(IntegrityOutcome):
        pass

    class HiddenRunResult(IntegrityRunResult):
        pass

    class InspectRecording(_Recording):
        def finish(
            self,
            status: SessionState,
            recording: RecordingStatus,
        ) -> None:
            gc.collect()
            assert aggregate_refs[-1]() is None
            super().finish(status, recording)

    operation = _operation(87, 5)
    continuation = _verify_continuation_fixture(operation)
    producer_refs: list[ref[_PrivateWorkflowFrameValue]] = []
    aggregate_refs: list[ref[HiddenRunResult]] = []
    events: list[object] = []

    def verifier(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        hidden = _PrivateWorkflowFrameValue()
        producer_refs.append(ref(hidden))
        item = HiddenIntegrityOutcome(
            item_id=candidate.item_id,
            row_id="forged-row",
            location_id="forged-location",
            path="producer-forged.txt",
            result=IntegrityResult.VERIFIED,
            read_strategy=ReadStrategy.WINDOWS_UNBUFFERED,
            record_disposition=RecordDisposition.APPLIED,
        )
        object.__setattr__(item, "hidden_graph", hidden)
        selection.note_bytes_processed(candidate.expected_stat.size)
        context.run.emit(item)
        object.__setattr__(item, "path", "producer-mutated.txt")
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        unreported = IntegrityOutcome(
            item_id="unreported",
            row_id=None,
            location_id=None,
            path="unreported.txt",
            result=IntegrityResult.ERROR,
            recording=RecordingStatus.DEGRADED,
        )
        aggregate = HiddenRunResult(
            (unreported,),
            RecordingStatus.DEGRADED,
        )
        aggregate_refs.append(ref(aggregate))
        return aggregate

    recordings: list[_Recording] = []
    dependencies = _deps(
        executor=lambda *args: pytest.fail("execution phase repeated"),
        verifier=verifier,
        recordings=recordings,
    )
    dependencies.open_recording = lambda _execution_set: (
        recordings.append(InspectRecording()) or recordings[-1]
    )
    result = run_execution(
        continuation,
        RunContext(events.append, lambda: None),
        dependencies,
        resumed=True,
    )

    integrity_events = [
        body for body in events if isinstance(body, IntegrityOutcome)
    ]
    assert len(integrity_events) == 1
    assert result.items == tuple(integrity_events)
    item = result.items[0]
    assert type(item) is IntegrityOutcome
    assert item.item_id == continuation.candidates.candidates[0].item_id
    assert item.path == operation.target_rel_path
    identity = continuation.candidates.candidates[0].recorded_identity
    assert identity is not None
    assert (item.row_id, item.location_id) == (
        identity.row_id,
        identity.location_id,
    )
    assert item.phase == "verify"
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "ValueError",
        "integrity runner outcomes must match emitted outcomes",
    )
    assert result.recording is RecordingStatus.OK
    gc.collect()
    assert producer_refs and all(reference() is None for reference in producer_refs)
    assert aggregate_refs and all(reference() is None for reference in aggregate_refs)


def test_verifier_aggregate_cannot_erase_emitted_recording_degradation() -> None:
    operation = _operation(90, 5)
    continuation = _verify_continuation_fixture(operation)

    def verifier(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        outcome = _integrity_outcome(
            candidate,
            recording=RecordingStatus.DEGRADED,
            disposition=RecordDisposition.STALE,
        )
        selection.note_bytes_processed(candidate.expected_stat.size)
        context.run.emit(outcome)
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        aggregate = IntegrityRunResult(
            (outcome,),
            RecordingStatus.DEGRADED,
        )
        object.__setattr__(aggregate, "recording", RecordingStatus.OK)
        return aggregate

    recordings: list[_Recording] = []
    result = run_execution(
        continuation,
        RunContext(lambda _body: None, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=recordings,
        ),
        resumed=True,
    )

    assert len(result.items) == 1
    assert result.items[0].recording is RecordingStatus.DEGRADED
    assert result.recording is RecordingStatus.DEGRADED
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "ValueError",
        "integrity runner recording must derive from emitted outcomes",
    )
    assert recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.DEGRADED)
    ]


@pytest.mark.parametrize("corruption", ["missing-completion", "silent-completion"])
def test_verifier_success_requires_exact_emitted_completion(
    corruption: str,
) -> None:
    operation = _operation(95, 5)
    continuation = _verify_continuation_fixture(operation)

    def verifier(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        if corruption == "silent-completion":
            selection.note_bytes_processed(candidate.expected_stat.size)
            selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
            return IntegrityRunResult((), RecordingStatus.OK)
        outcome = _integrity_outcome(candidate)
        context.run.emit(outcome)
        return IntegrityRunResult((outcome,), RecordingStatus.OK)

    result = run_execution(
        continuation,
        RunContext(lambda _body: None, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=[],
        ),
        resumed=True,
    )

    assert result.status is SessionState.COMPLETED
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "ValueError",
        "post-copy verifier completion must match its emitted outcomes",
    )


def test_verifier_pause_cannot_silently_complete_an_unemitted_candidate() -> None:
    operation = _operation(103, 5)
    continuation = _verify_continuation_fixture(operation)

    def verifier(selection, context, recorder):
        del context, recorder
        candidate = selection.pending[0]
        selection.note_bytes_processed(candidate.expected_stat.size)
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        raise PauseRequested()

    result = run_execution(
        continuation,
        RunContext(lambda _body: None, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=[],
        ),
        resumed=True,
    )

    assert result.status is SessionState.COMPLETED
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "ValueError",
        "post-copy verifier completion must match its emitted outcomes",
    )


def test_verify_handoff_rejects_candidate_replacement_before_verifier_entry() -> None:
    operation = _operation(104, 5)
    xset = _execution_set(operation)
    verifier_calls = 0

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
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    def replace_handoff(value):
        if not isinstance(value, VerifyContinuation):
            return
        candidate = value.candidates.candidates[0]
        changed_stat = replace(
            candidate.expected_stat,
            mtime_ns=candidate.expected_stat.mtime_ns + 1,
        )
        value.candidates.candidates = (
            replace(
                candidate,
                expected_stat=changed_stat,
                copy_attestation=replace(
                    candidate.copy_attestation,
                    subject=changed_stat,
                ),
            ),
        )

    def verifier(*args):
        nonlocal verifier_calls
        verifier_calls += 1
        pytest.fail("changed verification candidate was admitted")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=verifier, recordings=[]),
        continuation_sink=replace_handoff,
    )

    assert verifier_calls == 0
    assert result.status is SessionState.COMPLETED
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "ValueError",
        "post-copy candidate changed during collaboration",
    )


def test_verifier_duplicate_refuses_before_reading_hostile_detail() -> None:
    class HostileDuplicate(IntegrityOutcome):
        def __getattribute__(self, name: str):
            if name == "detail" and object.__getattribute__(
                self, "__dict__"
            ).get("hostile", False):
                raise AssertionError("duplicate detail was read")
            return super().__getattribute__(name)

    operation = _operation(89, 3)
    continuation = _verify_continuation_fixture(operation)

    def verifier(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        first = _integrity_outcome(candidate)
        selection.note_bytes_processed(candidate.expected_stat.size)
        context.run.emit(first)
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        identity = candidate.recorded_identity
        assert identity is not None
        duplicate = HostileDuplicate(
            candidate.item_id,
            identity.row_id,
            identity.location_id,
            candidate.display_path,
            IntegrityResult.VERIFIED,
        )
        duplicate.hostile = True
        context.run.emit(duplicate)
        raise AssertionError("duplicate outcome was accepted")

    result = run_execution(
        continuation,
        RunContext(lambda _body: None, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=[],
        ),
        resumed=True,
    )

    assert result.status is SessionState.COMPLETED
    assert len(result.items) == 1
    assert result.error == FailureDetail(
        "ValueError",
        "verifier emitted a duplicate integrity outcome",
    )
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE


def test_verifier_rejects_an_outcome_outside_its_candidates() -> None:
    operation = _operation(136, 4)
    continuation = _verify_continuation_fixture(operation)
    accepted: list[IntegrityOutcome] = []

    def verifier(selection, context, recorder):
        del recorder
        foreign = replace(
            _integrity_outcome(selection.pending[0]),
            item_id="f" * 32,
        )
        context.run.emit(foreign)
        pytest.fail("foreign integrity outcome was accepted")

    result = run_execution(
        continuation,
        RunContext(
            lambda body: accepted.append(body)
            if isinstance(body, IntegrityOutcome)
            else None,
            lambda: None,
        ),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=[],
        ),
        resumed=True,
    )

    assert accepted == []
    assert not any(isinstance(item, IntegrityOutcome) for item in result.items)
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "ValueError",
        "verifier emitted an outcome outside its candidates",
    )


def test_verifier_reliable_outcome_sink_failure_does_not_accept_or_complete(
) -> None:
    operation = _operation(137, 4)
    continuation = _verify_continuation_fixture(operation)
    delivered: list[object] = []

    def verifier(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        selection.note_bytes_processed(candidate.expected_stat.size)
        context.run.emit(_integrity_outcome(candidate))
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        pytest.fail("failed reliable sink unexpectedly returned")

    def fail_reliable_outcome(body: object) -> None:
        if isinstance(body, IntegrityOutcome):
            raise RuntimeError("reliable outcome sink failed")
        delivered.append(body)

    result = run_execution(
        continuation,
        RunContext(fail_reliable_outcome, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=[],
        ),
        resumed=True,
    )

    assert not any(isinstance(body, IntegrityOutcome) for body in delivered)
    assert not any(isinstance(item, IntegrityOutcome) for item in result.items)
    assert dict(continuation.candidates.completed_bytes) == {}
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "RuntimeError",
        "reliable outcome sink failed",
    )


@pytest.mark.parametrize("completion", ("missing", "wrong-sibling"))
def test_verifier_requires_prior_accepted_completion_before_next_outcome(
    completion: str,
) -> None:
    first = _operation(4092, 3)
    second = _operation(4093, 5)
    continuation = _verify_continuation_fixture(first, second)
    accepted: list[IntegrityOutcome] = []

    def verifier(selection, context, recorder):
        del recorder
        first_candidate, second_candidate = selection.pending
        first_outcome = _integrity_outcome(first_candidate)
        context.run.emit(first_outcome)
        if completion == "wrong-sibling":
            selection.note_bytes_processed(
                second_candidate.expected_stat.size
            )
            selection.mark_completed(
                second_candidate.item_id,
                second_candidate.expected_stat.size,
            )
        context.run.emit(_integrity_outcome(second_candidate))
        pytest.fail("a second outcome crossed the first completion boundary")

    result = run_execution(
        continuation,
        RunContext(
            lambda body: accepted.append(body)
            if isinstance(body, IntegrityOutcome)
            else None,
            lambda: None,
        ),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=[],
        ),
        resumed=True,
    )

    assert [item.item_id for item in accepted] == [str(first.op_id)]
    assert [item.item_id for item in result.items] == [str(first.op_id)]
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert result.error == FailureDetail(
        "ValueError",
        "post-copy verifier completion must match its emitted outcomes",
    )


def test_verifier_checkpoint_allows_an_accepted_pending_completion() -> None:
    operation = _operation(4094, 3)
    continuation = _verify_continuation_fixture(operation)
    checkpoint_calls = 0

    def checkpoint() -> None:
        nonlocal checkpoint_calls
        checkpoint_calls += 1

    def verifier(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        selection.note_bytes_processed(candidate.expected_stat.size)
        outcome = _integrity_outcome(candidate)
        context.run.emit(outcome)
        context.run.checkpoint()
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        return IntegrityRunResult((outcome,), RecordingStatus.OK)

    result = run_execution(
        continuation,
        RunContext(lambda _body: None, checkpoint),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verifier,
            recordings=[],
        ),
        resumed=True,
    )

    assert checkpoint_calls == 1
    assert result.status is SessionState.COMPLETED
    assert result.error is None


def test_post_copy_reconciles_items_before_one_terminal_full_revalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full_revalidations = 0
    original = sync_workflow.revalidate_post_copy_selection_authority

    def count_full_revalidation(value, authority, *, allow_progress):
        nonlocal full_revalidations
        if allow_progress:
            full_revalidations += 1
        return original(value, authority, allow_progress=allow_progress)

    monkeypatch.setattr(
        sync_workflow,
        "revalidate_post_copy_selection_authority",
        count_full_revalidation,
    )

    def run_population(size: int, start: int) -> int:
        operations = tuple(_operation(start + index, 1) for index in range(size))
        continuation = _verify_continuation_fixture(*operations)
        before = full_revalidations

        def assert_incremental_boundary(_body: object = None) -> None:
            assert full_revalidations == before

        result = run_execution(
            continuation,
            RunContext(
                assert_incremental_boundary,
                assert_incremental_boundary,
            ),
            _deps(
                executor=lambda *args: pytest.fail("execution phase repeated"),
                verifier=_verify_all,
                recordings=[],
            ),
            resumed=True,
        )
        assert result.status is SessionState.COMPLETED
        return full_revalidations - before

    assert run_population(1, 138) == 1
    assert run_population(4, 139) == 1


def test_verifier_cannot_launder_unselected_status_into_incomplete_result() -> None:
    continuation = _verify_continuation_fixture(_operation(4024, 4))
    xset = continuation.execution_set

    def verifier(selection, context, recorder):
        del selection, context, recorder
        xset.status[OpId("f" * 32)] = Outcome.FAILED
        return IntegrityRunResult((), RecordingStatus.OK)

    with pytest.raises(ValueError, match="status contains unselected operation ids"):
        run_execution(
            continuation,
            RunContext(lambda _body: None, lambda: None),
            _deps(
                executor=lambda *args: pytest.fail("execution phase repeated"),
                verifier=verifier,
                recordings=[],
            ),
            resumed=True,
        )


@pytest.mark.parametrize("corruption", ["mutated", "forged"])
def test_run_execution_revalidates_direct_verify_continuations(
    corruption: str,
) -> None:
    continuation = _verify_continuation_fixture(_operation(83, 4))
    phase = continuation.execute_phase
    if corruption == "mutated":
        object.__setattr__(phase, "items_done", -1)
    else:
        forged = object.__new__(PhaseResult)
        for name, value in (
            ("phase", phase.phase),
            ("status", phase.status),
            ("items_done", -1),
            ("items_total", phase.items_total),
            ("bytes_done", phase.bytes_done),
            ("bytes_total", phase.bytes_total),
            ("error", phase.error),
        ):
            object.__setattr__(forged, name, value)
        object.__setattr__(continuation, "execute_phase", forged)

    with pytest.raises(ValueError, match="phase items_done"):
        run_execution(
            continuation,
            RunContext(lambda _body: None, lambda: None),
            _deps(
                executor=lambda *args: pytest.fail("execution phase repeated"),
                verifier=_verify_all,
                recordings=[],
            ),
            resumed=True,
        )


def test_canceled_settlement_revalidates_direct_verify_continuation() -> None:
    continuation = _verify_continuation_fixture(_operation(84, 5))
    object.__setattr__(continuation.execute_phase, "error", "x" * 1025)
    recordings: list[_Recording] = []

    with pytest.raises(ValueError, match="execute phase error"):
        settle_canceled_execution(
            continuation,
            Disposition.RAN,
            SimpleNamespace(
                open_recording=lambda _spec: (
                    recordings.append(_Recording()) or recordings[-1]
                )
            ),
        )

    assert not recordings


def test_post_copy_verifier_binds_volume_without_optional_device_hint() -> None:
    operation = _operation(71, 7)
    volume_id = VolumeId("A1B2C3D4", "NTFS")
    base_plan = _plan(operation)
    bound_plan = replace(
        base_plan,
        target_volume_id=volume_id,
        target_volume_evidence=VolumeEvidence("Target", None),
        fingerprint=PlanFingerprint("0" * 64),
    )
    bound_plan = replace(
        bound_plan,
        fingerprint=plan_fingerprint(bound_plan),
    )
    selection = frozenset({operation.op_id})
    xset = ExecutionSet(
        bound_plan,
        selection,
        validated_run_id("b" * 32),
        commitment=Commitment(
            bound_plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    recordings: list[_Recording] = []
    contexts: list[VerifierContext] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation, scope_token="b" * 32),
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=7,
            bytes_total=7,
        )

    def verifier(selection, context, recorder):
        contexts.append(context)
        return _verify_all(selection, context, recorder)

    deps = _deps(
        executor=executor,
        verifier=verifier,
        recordings=recordings,
    )
    deps.verifier_context = lambda run: VerifierContext(
        run=run,
        clock=SimpleNamespace(now=lambda: NOW),
        hasher_factory=lambda: None,
    )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        deps,
    )

    assert result.status is SessionState.COMPLETED
    assert contexts[0].root_authority == RootAuthority(
        bound_plan.target_root.path,
        None,
        volume_id,
    )


def test_xv_1_missing_published_evidence_is_named_verification_incomplete() -> None:
    operation = _operation(2, 9)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []
    events: list[object] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=9,
            bytes_total=9,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(events.append, lambda: None),
        _deps(
            executor=executor,
            verifier=verify_post_copy,
            recordings=recordings,
        ),
    )

    assert result.status is SessionState.COMPLETED
    assert result.phases[1].status is PhaseStatus.INCOMPLETE
    assert result.phases[1].items_done == 0
    assert result.phases[1].items_total == 1
    assert result.error is not None
    assert result.error.type_name == "PublishedEvidenceInvariantError"
    assert str(operation.op_id) in result.error.message
    verify_progress = [
        event
        for event in events
        if isinstance(event, Progress) and event.phase == "verify"
    ]
    assert verify_progress
    assert {
        (event.items_total, event.bytes_total) for event in verify_progress
    } == {(1, 9)}
    assert verify_progress[-1].items_done == result.phases[1].items_done
    assert verify_progress[-1].bytes_done == result.phases[1].bytes_done
    assert recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.OK)
    ]


def test_verify_progress_admits_candidates_and_missing_evidence_together() -> None:
    candidate_operation = _operation(75, 5)
    missing_operation = _operation(76, 6)
    xset = _execution_set(candidate_operation, missing_operation)
    recordings: list[_Recording] = []
    events: list[object] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        candidate = _settle(
            execution_set,
            context,
            candidate_operation,
            evidence=_evidence(candidate_operation),
        )
        missing = _settle(execution_set, context, missing_operation)
        return OperationResult(
            SessionState.COMPLETED,
            items=(candidate, missing),
            bytes_done=11,
            bytes_total=11,
        )

    reader = _FakeReader(
        {
            candidate_operation.target_rel_path: _StreamSpec(
                candidate_operation.intended,
                (b"x" * (candidate_operation.content_bytes + 2),),
            )
        }
    )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(events.append, lambda: None),
        _deps(
            executor=executor,
            verifier=_post_copy_verifier_with(reader),
            recordings=recordings,
        ),
    )

    verify_progress = [
        event
        for event in events
        if isinstance(event, Progress) and event.phase == "verify"
    ]
    assert verify_progress
    assert verify_progress[-1].bytes_done == result.phases[1].bytes_done == 7
    assert all(event.items_total == 2 for event in verify_progress)
    assert [event.bytes_total for event in verify_progress] == sorted(
        event.bytes_total for event in verify_progress
    )
    assert verify_progress[0].bytes_total == 11
    assert verify_progress[-1].bytes_total == result.phases[1].bytes_total == 13
    assert verify_progress[-1].items_done == result.phases[1].items_done == 1


def test_verify_progress_retains_missing_evidence_budget_across_pause_resume() -> None:
    candidate_operation = _operation(77, 5)
    missing_operation = _operation(78, 6)
    xset = _execution_set(candidate_operation, missing_operation)
    captured: list[VerifyContinuation] = []
    first_events: list[object] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        candidate = _settle(
            execution_set,
            context,
            candidate_operation,
            evidence=_evidence(candidate_operation),
        )
        missing = _settle(execution_set, context, missing_operation)
        return OperationResult(
            SessionState.COMPLETED,
            items=(candidate, missing),
            bytes_done=11,
            bytes_total=11,
        )

    class PausingStream:
        strategy = ReadStrategy.WINDOWS_UNBUFFERED

        def stat(self):
            return candidate_operation.intended

        def iter_chunks(self, chunk_size):
            assert chunk_size > 0
            yield b"x" * 2
            raise PauseRequested()

    class PausingReader:
        @contextmanager
        def open(self, root, relative_path):
            del root
            assert relative_path == candidate_operation.target_rel_path
            yield PausingStream()

    with pytest.raises(PauseRequested):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=True),
            RunContext(first_events.append, lambda: None),
            _deps(
                executor=executor,
                verifier=_post_copy_verifier_with(PausingReader()),
                recordings=[],
            ),
            continuation_sink=captured.append,
        )

    paused = captured[-1]
    assert paused.candidates.processed_bytes == 2
    first_progress = [
        event
        for event in first_events
        if isinstance(event, Progress) and event.phase == "verify"
    ]
    assert first_progress
    assert all(event.items_total == 2 for event in first_progress)
    assert all(event.bytes_total >= 11 for event in first_progress)
    assert first_progress[-1].bytes_done == 2
    assert first_progress[-1].bytes_total == 13

    restored = ExecutionCheckpoint(
        ExecutionRequest(paused, NOW)
    ).materialize().continuation
    assert isinstance(restored, VerifyContinuation)
    resumed_events: list[object] = []
    reader = _FakeReader(
        {
            candidate_operation.target_rel_path: _StreamSpec(
                candidate_operation.intended,
                (b"y" * candidate_operation.content_bytes,),
            )
        }
    )

    result = run_execution(
        restored,
        RunContext(resumed_events.append, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=_post_copy_verifier_with(reader),
            recordings=[],
        ),
        resumed=True,
    )

    resumed_progress = [
        event
        for event in resumed_events
        if isinstance(event, Progress) and event.phase == "verify"
    ]
    assert resumed_progress
    assert {
        (event.items_total, event.bytes_total) for event in resumed_progress
    } == {(2, 13)}
    assert resumed_progress[0].bytes_done == 2
    assert resumed_progress[-1].bytes_done == result.phases[1].bytes_done == 7
    assert resumed_progress[-1].items_done == result.phases[1].items_done == 1
    assert result.phases[1].items_total == 2
    assert result.phases[1].bytes_total == 13


def test_partial_execution_still_verifies_every_successful_publish() -> None:
    first = _operation(3, 5)
    later = _operation(4, 6)
    xset = _execution_set(first, later)
    recordings: list[_Recording] = []
    verified: list[str] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        succeeded = _settle(
            execution_set,
            context,
            first,
            evidence=_evidence(first),
        )
        failed = _settle(
            execution_set,
            context,
            later,
            outcome=Outcome.FAILED,
        )
        return OperationResult(
            SessionState.FAILED,
            items=(succeeded, failed),
            bytes_done=5,
            bytes_total=11,
        )

    def verifier(selection, context, recorder):
        verified.extend(candidate.item_id for candidate in selection.pending)
        return _verify_all(selection, context, recorder)

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=verifier,
            recordings=recordings,
        ),
    )

    assert result.status is SessionState.FAILED
    assert verified == [str(first.op_id)]
    assert xset.status[first.op_id] is Outcome.SUCCEEDED
    assert [phase.status for phase in result.phases] == [
        PhaseStatus.FAILED,
        PhaseStatus.COMPLETED,
    ]


def test_rowless_matching_readback_keeps_filesystem_success_and_degrades_recording() -> None:
    operation = _operation(5, 4)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        evidence = _evidence(operation, recorded=False)
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=evidence,
            recording_reason=ItemRecordingReason.RECORD_WRITE_FAILED,
        )
        return OperationResult(
            SessionState.COMPLETED,
            recording=RecordingStatus.DEGRADED,
            items=(item,),
            bytes_done=4,
            bytes_total=4,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=_verify_all,
            recordings=recordings,
        ),
    )

    integrity = next(
        item for item in result.items if isinstance(item, IntegrityOutcome)
    )
    assert result.status is SessionState.COMPLETED
    assert integrity.result is IntegrityResult.VERIFIED
    assert integrity.row_id is None
    assert integrity.location_id is None
    assert result.recording is RecordingStatus.DEGRADED
    assert recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.DEGRADED)
    ]


def test_executor_result_degradation_is_frozen_before_verify_handoff() -> None:
    operation = _operation(51, 4)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []
    captured: list[VerifyContinuation] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            operation,
            evidence=_evidence(operation, recorded=False),
            recording_reason=ItemRecordingReason.RECORD_WRITE_FAILED,
        )
        return OperationResult(
            SessionState.COMPLETED,
            recording=RecordingStatus.DEGRADED,
            items=(item,),
            bytes_done=4,
            bytes_total=4,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=_verify_all,
            recordings=recordings,
        ),
        continuation_sink=captured.append,
    )

    assert xset.recording is RecordingStatus.DEGRADED
    assert captured[0].execution_set.recording is RecordingStatus.DEGRADED
    assert captured[0].recording is RecordingStatus.DEGRADED
    assert result.recording is RecordingStatus.DEGRADED
    assert recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.DEGRADED)
    ]


def test_verify_exception_is_phase_visible_without_rewriting_filesystem() -> None:
    operation = _operation(6, 8)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []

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
            bytes_done=8,
            bytes_total=8,
        )

    def explode(selection, context, recorder):
        del selection, context, recorder
        raise RuntimeError("readback exploded")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=explode,
            recordings=recordings,
        ),
    )

    assert result.status is SessionState.COMPLETED
    assert result.phases[1].status is PhaseStatus.INCOMPLETE
    assert result.phases[1].items_done == 0
    assert result.phases[1].error == "RuntimeError: readback exploded"
    assert result.error == FailureDetail("RuntimeError", "readback exploded")
    assert recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.OK)
    ]


def test_verify_phase_counts_reliable_outcome_before_continuation_failure() -> None:
    operation = _operation(67, 8)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []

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
            bytes_done=8,
            bytes_total=8,
        )

    def emit_then_fail_completion(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        context.run.emit(_integrity_outcome(candidate))
        raise RuntimeError("completion bookkeeping failed")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=emit_then_fail_completion,
            recordings=recordings,
        ),
    )

    assert result.status is SessionState.COMPLETED
    assert result.phases[1].status is PhaseStatus.INCOMPLETE
    assert result.phases[1].items_done == 1
    assert result.phases[1].items_total == 1
    assert result.error == FailureDetail(
        "ValueError",
        "post-copy verifier completion must match its emitted outcomes",
    )


def test_degraded_outcome_snapshot_failure_keeps_progress_and_phase_aligned() -> None:
    candidate_operation = _operation(79, 5)
    missing_operation = _operation(80, 6)
    xset = _execution_set(candidate_operation, missing_operation)
    events: list[object] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        candidate = _settle(
            execution_set,
            context,
            candidate_operation,
            evidence=_evidence(candidate_operation),
        )
        missing = _settle(execution_set, context, missing_operation)
        return OperationResult(
            SessionState.COMPLETED,
            items=(candidate, missing),
            bytes_done=11,
            bytes_total=11,
        )

    def reject_degraded_snapshot(value) -> None:
        if (
            isinstance(value, VerifyContinuation)
            and value.recording is RecordingStatus.DEGRADED
        ):
            raise RuntimeError("degraded continuation snapshot failed")

    reader = _FakeReader(
        {
            candidate_operation.target_rel_path: _StreamSpec(
                candidate_operation.intended,
                (b"x" * candidate_operation.content_bytes,),
            )
        }
    )
    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(events.append, lambda: None),
        _deps(
            executor=executor,
            verifier=_post_copy_verifier_with(
                reader,
                _VerifierRecorder(RecordDisposition.STALE),
            ),
            recordings=[],
        ),
        continuation_sink=reject_degraded_snapshot,
    )

    assert not any(isinstance(event, IntegrityOutcome) for event in events)
    verify_progress = [
        event
        for event in events
        if isinstance(event, Progress) and event.phase == "verify"
    ]
    final_progress = verify_progress[-1]
    verify_phase = result.phases[1]
    assert (
        final_progress.items_done,
        final_progress.items_total,
        final_progress.bytes_done,
        final_progress.bytes_total,
    ) == (
        verify_phase.items_done,
        verify_phase.items_total,
        verify_phase.bytes_done,
        verify_phase.bytes_total,
    ) == (0, 2, 5, 16)
    assert final_progress.current_path is None
    assert final_progress.item_id is None
    assert verify_phase.status is PhaseStatus.INCOMPLETE
    assert result.error is not None
    assert result.error.type_name == "RuntimeError"


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("context", "verifier context failed"),
        ("result", "integrity runner must return IntegrityRunResult"),
    ],
)
def test_verify_setup_and_result_errors_finish_once_with_visible_phase(
    fault: str,
    message: str,
) -> None:
    operation = _operation(61, 8)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []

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
            bytes_done=8,
            bytes_total=8,
        )

    deps = _deps(
        executor=executor,
        verifier=(
            (lambda *args: object())
            if fault == "result"
            else lambda *args: pytest.fail("verifier unexpectedly started")
        ),
        recordings=recordings,
    )
    if fault == "context":
        deps.verifier_context = lambda run: (_ for _ in ()).throw(
            RuntimeError(message)
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        deps,
    )

    assert result.status is SessionState.COMPLETED
    assert result.phases[0].status is PhaseStatus.COMPLETED
    assert result.phases[1].status is PhaseStatus.INCOMPLETE
    assert result.phases[1].items_done == 0
    assert message in (result.phases[1].error or "")
    assert result.error is not None
    assert recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.OK)
    ]


def test_verify_cancellation_preserves_execute_truth() -> None:
    operation = _operation(611, 8)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []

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
            bytes_done=8,
            bytes_total=8,
        )

    def verifier(*_args) -> None:
        raise Canceled()

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(executor=executor, verifier=verifier, recordings=recordings),
    )

    assert result.status is SessionState.COMPLETED
    assert result.canceled
    assert result.phases[0].status is PhaseStatus.COMPLETED
    assert result.phases[1].status is PhaseStatus.CANCELED
    assert recordings[0].finishes == [(SessionState.COMPLETED, RecordingStatus.OK)]


def test_executor_setup_failure_cannot_remove_prior_settlement() -> None:
    operation = _operation(4026, 8)
    xset = _execution_set(operation)
    xset.status[operation.op_id] = Outcome.FAILED
    deps = _deps(
        executor=lambda *args: pytest.fail("executor unexpectedly started"),
        verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
        recordings=[],
    )

    def mutate_then_fail(*_args) -> None:
        del xset.status[operation.op_id]
        raise RuntimeError("temporary cleanup failed")

    deps.executor_fs = SimpleNamespace(remove_orphaned_temps=mutate_then_fail)

    result = run_execution(
        ExecuteContinuation(xset),
        RunContext(lambda _body: None, lambda: None),
        deps,
    )

    assert result.error == FailureDetail(
        "ValueError",
        "executor changed an existing settlement",
    )


def test_verifier_context_failure_cannot_remove_prior_settlement() -> None:
    candidate = _operation(4027, 8)
    prior = _operation(4028, 9)
    xset = _execution_set(candidate, prior)
    xset.status[prior.op_id] = Outcome.FAILED

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(
            execution_set,
            context,
            candidate,
            evidence=_evidence(candidate),
        )
        return OperationResult(
            SessionState.FAILED,
            items=(item,),
            bytes_done=candidate.content_bytes,
            bytes_total=candidate.content_bytes + prior.content_bytes,
        )

    deps = _deps(
        executor=executor,
        verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
        recordings=[],
    )

    def mutate_then_fail(_run) -> None:
        del xset.status[prior.op_id]
        raise RuntimeError("verifier context failed")

    deps.verifier_context = mutate_then_fail

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        deps,
    )

    assert result.error == FailureDetail(
        "ValueError",
        "executor changed an existing settlement",
    )
    assert result.phases[1].status is PhaseStatus.INCOMPLETE


def test_verify_base_exception_escapes_and_does_not_finish() -> None:
    operation = _operation(7, 3)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []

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
            bytes_done=3,
            bytes_total=3,
        )

    def interrupt(selection, context, recorder):
        del selection, context, recorder
        raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=True),
            RunContext(lambda body: None, lambda: None),
            _deps(
                executor=executor,
                verifier=interrupt,
                recordings=recordings,
            ),
        )

    assert len(recordings) == 1
    assert recordings[0].finishes == []


def test_xv_4_verify_pause_resumes_remaining_without_duplicates() -> None:
    first = _operation(8, 5)
    second = _operation(9, 5)
    xset = _execution_set(first, second)
    first_recordings: list[_Recording] = []
    captured: list[VerifyContinuation] = []
    events: list[object] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        items = tuple(
            _settle(
                execution_set,
                context,
                operation,
                evidence=_evidence(operation),
            )
            for operation in (first, second)
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=items,
            bytes_done=10,
            bytes_total=10,
        )

    def pause_after_one(selection, context, recorder):
        del recorder
        candidate = selection.pending[0]
        selection.note_bytes_processed(candidate.expected_stat.size)
        outcome = _integrity_outcome(
            candidate,
            recording=RecordingStatus.DEGRADED,
            disposition=RecordDisposition.STALE,
        )
        context.run.emit(outcome)
        selection.mark_completed(candidate.item_id, candidate.expected_stat.size)
        raise PauseRequested()

    with pytest.raises(PauseRequested):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=True),
            RunContext(events.append, lambda: None),
            _deps(
                executor=executor,
                verifier=pause_after_one,
                recordings=first_recordings,
            ),
            continuation_sink=lambda value: captured.append(value),
        )

    assert first_recordings[0].finishes == []
    assert captured[-1].recording is RecordingStatus.DEGRADED
    assert captured[-1].candidates.completed_count == 1

    resumed_request = ExecutionCheckpoint(
        ExecutionRequest(captured[-1], NOW)
    ).materialize()
    assert isinstance(resumed_request.continuation, VerifyContinuation)
    resumed_recordings: list[_Recording] = []
    resumed_ids: list[str] = []
    resumed_contexts: list[VerifierContext] = []

    def verify_remaining(selection, context, recorder):
        resumed_ids.extend(candidate.item_id for candidate in selection.pending)
        resumed_contexts.append(context)
        return _verify_all(selection, context, recorder)

    resumed = run_execution(
        resumed_request.continuation,
        RunContext(events.append, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verify_remaining,
            recordings=resumed_recordings,
        ),
    )

    outcomes = [item for item in events if isinstance(item, IntegrityOutcome)]
    assert resumed_ids == [str(second.op_id)]
    resumed_plan = resumed_request.continuation.execution_set.plan
    target_evidence = resumed_plan.target_volume_evidence
    assert resumed_contexts[0].root_authority == RootAuthority(
        resumed_plan.target_root.path,
        None if target_evidence is None else target_evidence.device_id,
        resumed_plan.target_volume_id,
    )
    assert [item.item_id for item in outcomes] == [
        str(first.op_id),
        str(second.op_id),
    ]
    assert resumed.recording is RecordingStatus.DEGRADED
    assert resumed.phases[1].bytes_done == 10
    assert resumed.phases[1].bytes_total == 10
    assert resumed_recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.DEGRADED)
    ]


def test_verify_phase_total_counts_completed_physical_read_overrun() -> None:
    first = _operation(71, 2)
    second = _operation(72, 5)
    xset = _execution_set(first, second)
    recordings: list[_Recording] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        items = tuple(
            _settle(
                execution_set,
                context,
                operation,
                evidence=_evidence(operation),
            )
            for operation in (first, second)
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=items,
            bytes_done=7,
            bytes_total=7,
        )

    def verify_with_physical_reads(selection, context, recorder):
        del recorder
        outcomes: list[IntegrityOutcome] = []
        for candidate, bytes_read in zip(
            selection.pending,
            (4, 0),
            strict=True,
        ):
            selection.note_bytes_processed(bytes_read)
            outcome = _integrity_outcome(candidate)
            context.run.emit(outcome)
            selection.mark_completed(candidate.item_id, bytes_read)
            outcomes.append(outcome)
        return IntegrityRunResult(tuple(outcomes), RecordingStatus.OK)

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=verify_with_physical_reads,
            recordings=recordings,
        ),
    )

    assert result.phases[1].bytes_done == 4
    assert result.phases[1].bytes_total == 9


def test_verify_phase_total_retains_abandoned_attempt_work_across_resume() -> None:
    first = _operation(73, 2)
    second = _operation(74, 5)
    xset = _execution_set(first, second)
    captured: list[VerifyContinuation] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        items = tuple(
            _settle(
                execution_set,
                context,
                operation,
                evidence=_evidence(operation),
            )
            for operation in (first, second)
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=items,
            bytes_done=7,
            bytes_total=7,
        )

    def pause_after_abandoned_read(selection, context, recorder):
        del context, recorder
        selection.note_bytes_processed(1)
        raise PauseRequested()

    with pytest.raises(PauseRequested):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=True),
            RunContext(lambda body: None, lambda: None),
            _deps(
                executor=executor,
                verifier=pause_after_abandoned_read,
                recordings=[],
            ),
            continuation_sink=captured.append,
        )

    restored = ExecutionCheckpoint(
        ExecutionRequest(captured[-1], NOW)
    ).materialize().continuation
    assert isinstance(restored, VerifyContinuation)
    assert restored.candidates.processed_bytes == 1

    def verify_with_physical_reads(selection, context, recorder):
        del recorder
        outcomes: list[IntegrityOutcome] = []
        for candidate, bytes_read in zip(
            selection.pending,
            (4, 0),
            strict=True,
        ):
            selection.note_bytes_processed(bytes_read)
            outcome = _integrity_outcome(candidate)
            context.run.emit(outcome)
            selection.mark_completed(candidate.item_id, bytes_read)
            outcomes.append(outcome)
        return IntegrityRunResult(tuple(outcomes), RecordingStatus.OK)

    resumed = run_execution(
        restored,
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=verify_with_physical_reads,
            recordings=[],
        ),
        resumed=True,
    )

    assert resumed.phases[1].bytes_done == 5
    assert resumed.phases[1].bytes_total == 10


def test_xv_5_execute_pause_preserves_exact_evidence_then_verifies_all() -> None:
    first = _operation(13, 5)
    second = _operation(14, 5)
    xset = _execution_set(first, second)
    continuation = ExecuteContinuation(xset, verify_after_execute=True)
    first_recordings: list[_Recording] = []
    events: list[object] = []
    expected_evidence = _evidence(first)

    def pause_after_publish(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        _settle(
            execution_set,
            context,
            first,
            evidence=expected_evidence,
        )
        execution_set.note_bytes_done(7)
        context.emit(
            Progress(
                "execute",
                items_done=1,
                items_total=2,
                bytes_done=7,
                bytes_total=10,
                current_path=second.target_rel_path,
                item_id=str(second.op_id),
                item_type="operation",
                item_attempt_id="a" * 32,
                item_bytes_done=2,
                item_bytes_total=second.content_bytes,
            )
        )
        raise PauseRequested()

    with pytest.raises(PauseRequested):
        run_execution(
            continuation,
            RunContext(events.append, lambda: None),
            _deps(
                executor=pause_after_publish,
                verifier=lambda *args: pytest.fail("verify started after pause"),
                recordings=first_recordings,
            ),
        )

    assert first_recordings[0].finishes == []
    assert continuation.execution_set.bytes_done_high_water == 7
    resumed_request = ExecutionCheckpoint(
        ExecutionRequest(continuation, NOW)
    ).materialize()
    assert isinstance(resumed_request.continuation, ExecuteContinuation)
    resumed_xset = resumed_request.execution_set
    assert resumed_xset.status == {first.op_id: Outcome.SUCCEEDED}
    assert resumed_xset.published_evidence[first.op_id] == expected_evidence
    assert resumed_xset.bytes_done_high_water == 7

    resumed_recordings: list[_Recording] = []
    verified: list[str] = []

    def finish_execution(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        assert execution_set.published_evidence[first.op_id] == expected_evidence
        second_item = _settle(
            execution_set,
            context,
            second,
            evidence=_evidence(second),
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=(second_item,),
            bytes_done=10,
            bytes_total=10,
        )

    def verify_both(selection, context, recorder):
        verified.extend(candidate.item_id for candidate in selection.pending)
        return _verify_all(selection, context, recorder)

    result = run_execution(
        resumed_request.continuation,
        RunContext(events.append, lambda: None),
        _deps(
            executor=finish_execution,
            verifier=verify_both,
            recordings=resumed_recordings,
        ),
    )

    assert verified == [str(first.op_id), str(second.op_id)]
    assert result.status is SessionState.COMPLETED
    assert [
        item.item_id for item in events if isinstance(item, ItemOutcome)
    ] == [str(first.op_id), str(second.op_id)]
    assert resumed_recordings[0].finishes == [
        (SessionState.COMPLETED, RecordingStatus.OK)
    ]


def test_resumed_verify_preflight_refusal_finishes_as_incomplete() -> None:
    operation = _operation(10, 6)
    xset = _execution_set(operation)
    captured: list[VerifyContinuation] = []
    first_recordings: list[_Recording] = []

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
            bytes_done=6,
            bytes_total=6,
        )

    def pause_before_item(selection, context, recorder):
        del selection, context, recorder
        raise PauseRequested()

    with pytest.raises(PauseRequested):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=True),
            RunContext(lambda body: None, lambda: None),
            _deps(
                executor=executor,
                verifier=pause_before_item,
                recordings=first_recordings,
            ),
            continuation_sink=lambda value: captured.append(value),
        )

    resumed_recordings: list[_Recording] = []
    finished_existing: list[tuple[SessionState, RecordingStatus]] = []
    refused = Verdict(
        False,
        (
            Refusal(
                RefusalCode.ROOT_CHANGED,
                detail="target root changed before resume",
            ),
        ),
        _observed_world(),
    )
    result = run_execution(
        captured[-1],
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=lambda *args: pytest.fail("verification should not start"),
            recordings=resumed_recordings,
            verdict=refused,
            finished_existing=finished_existing,
        ),
    )

    assert result.status is SessionState.COMPLETED
    assert not result.canceled
    assert result.phases[1].status is PhaseStatus.INCOMPLETE
    assert result.phases[1].items_done == 0
    assert result.error is not None
    assert result.error.type_name == "VerificationPreflightRefused"
    assert finished_existing == [(SessionState.COMPLETED, RecordingStatus.OK)]
    assert resumed_recordings == []


@pytest.mark.parametrize("verify_after_execute", [False, True])
@pytest.mark.parametrize("preflight_fault", ["refused", "exception"])
def test_resumed_execute_preflight_failure_finishes_as_ran_failure(
    preflight_fault: str,
    verify_after_execute: bool,
) -> None:
    first = _operation(101, 5)
    second = _operation(102, 7)
    xset = _execution_set(first, second)
    xset.status[first.op_id] = Outcome.SUCCEEDED
    xset.published_evidence[first.op_id] = _evidence(first)
    xset.note_bytes_done(9)
    recordings: list[_Recording] = []
    finished_existing: list[tuple[SessionState, RecordingStatus]] = []
    deps = _deps(
        executor=lambda *args: pytest.fail("execution unexpectedly resumed"),
        verifier=lambda *args: pytest.fail("verification unexpectedly started"),
        recordings=recordings,
        finished_existing=finished_existing,
        verdict=Verdict(
            False,
            (
                Refusal(
                    RefusalCode.ROOT_CHANGED,
                    detail="target changed during pause",
                ),
            ),
            _observed_world(),
        ),
    )
    if preflight_fault == "exception":
        deps.preflight = lambda *args: (_ for _ in ()).throw(
            RuntimeError("resume preflight failed")
        )

    result = run_execution(
        ExecuteContinuation(
            xset,
            verify_after_execute=verify_after_execute,
        ),
        RunContext(lambda body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert result.status is SessionState.FAILED
    assert result.disposition is Disposition.RAN
    assert not result.canceled
    assert len(result.phases) == int(verify_after_execute)
    if verify_after_execute:
        assert result.phases[0].status is PhaseStatus.FAILED
        assert result.phases[0].items_done == 1
        assert result.phases[0].items_total == 2
        assert result.phases[0].bytes_done == 9
        assert result.phases[0].bytes_total == 12
    assert result.bytes_done == 9
    assert result.bytes_total == 12
    assert result.error is not None
    assert result.error.type_name == (
        "ExecutionResumePreflightRefused"
        if preflight_fault == "refused"
        else "RuntimeError"
    )
    assert finished_existing == [(SessionState.FAILED, RecordingStatus.OK)]
    assert recordings == []


def test_paused_verify_cancel_preserves_execute_truth_and_finish_failure_axis() -> None:
    operation = _operation(11, 5)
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
            5,
            5,
        ),
    )
    recording = _Recording(finish_fails=True)

    deps = SimpleNamespace(
        open_recording=lambda _spec: recording,
    )
    result = settle_canceled_execution(
        continuation,
        Disposition.RAN,
        deps,
    )

    assert result.status is SessionState.COMPLETED
    assert result.canceled
    assert result.recording is RecordingStatus.DEGRADED
    assert result.phases[0] == continuation.execute_phase
    assert result.phases[1].status is PhaseStatus.CANCELED
    assert recording.finishes == [
        (SessionState.COMPLETED, RecordingStatus.OK)
    ]
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        TaskRecordingIssueReason.FINISH_FAILED,
    )


def test_paused_execute_cancel_finishes_without_starting_verify() -> None:
    operation = _operation(12, 5)
    xset = _execution_set(operation)
    xset.note_bytes_done(3)
    recording = _Recording()
    result = settle_canceled_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        Disposition.RAN,
        SimpleNamespace(open_recording=lambda _spec: recording),
    )

    assert result.status is SessionState.CANCELED
    assert result.canceled
    assert len(result.phases) == 1
    assert result.phases[0].phase == "execute"
    assert result.phases[0].status is PhaseStatus.CANCELED
    assert result.phases[0].items_done == 0
    assert result.phases[0].bytes_done == 3
    assert result.phases[0].bytes_total == 5
    assert result.bytes_done == 3
    assert result.bytes_total == 5
    assert recording.finishes == [
        (SessionState.CANCELED, RecordingStatus.OK)
    ]


@pytest.mark.parametrize("boundary", ["enter", "exit"])
def test_paused_execute_cancel_preserves_continuation_on_recording_fault(
    boundary: str,
) -> None:
    operation = _operation(66, 8)
    xset = _execution_set(operation)
    xset.note_bytes_done(5)
    recording = _Recording(
        enter_fails=boundary == "enter",
        exit_fails=boundary == "exit",
    )

    result = settle_canceled_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        Disposition.RAN,
        SimpleNamespace(
            open_recording=lambda _spec: recording,
            finish_existing_recording=lambda _spec, _status, _recording: None,
        ),
    )

    assert result.status is SessionState.CANCELED
    assert result.canceled
    assert result.phases == ()
    assert result.bytes_done == 5
    assert result.bytes_total == 8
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


def test_running_execute_cancel_never_starts_verify() -> None:
    operation = _operation(15, 5)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []
    verifier_called = False

    def cancel_executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        execution_set.note_bytes_done(3)
        context.emit(
            Progress(
                "execute",
                items_done=0,
                items_total=1,
                bytes_done=3,
                bytes_total=5,
                current_path=operation.target_rel_path,
                item_id=str(operation.op_id),
                item_type="operation",
                item_attempt_id="b" * 32,
                item_bytes_done=3,
                item_bytes_total=operation.content_bytes,
            )
        )
        _settle(
            execution_set,
            context,
            operation,
            outcome=Outcome.CANCELED,
        )
        raise Canceled()

    def verifier(*args):
        nonlocal verifier_called
        verifier_called = True
        raise AssertionError("verification started after execution cancellation")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda body: None, lambda: None),
        _deps(
            executor=cancel_executor,
            verifier=verifier,
            recordings=recordings,
        ),
    )

    assert not verifier_called
    assert result.status is SessionState.CANCELED
    assert result.canceled
    assert xset.bytes_done_high_water == 3
    assert [phase.status for phase in result.phases] == [
        PhaseStatus.CANCELED
    ]
    assert result.phases[0].bytes_done == 3
    assert result.phases[0].bytes_total == 5
    assert recordings[0].finishes == [
        (SessionState.CANCELED, RecordingStatus.OK)
    ]


@pytest.mark.parametrize("verify_after_execute", [False, True])
def test_running_execute_cancel_preserves_degraded_recording_status(
    verify_after_execute: bool,
) -> None:
    operation = _operation(16, 5)
    excluded = _operation(17, 7)
    initial = _execution_set(operation, excluded)
    selection = frozenset({operation.op_id})
    xset = replace(
        initial,
        selection=selection,
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
        user_deselected=frozenset({excluded.op_id}),
    )
    recordings: list[_Recording] = []
    events: list[object] = []

    def cancel_executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        _settle(
            execution_set,
            context,
            operation,
            recording_reason=ItemRecordingReason.RECORD_WRITE_FAILED,
        )
        raise Canceled()

    result = run_execution(
        ExecuteContinuation(
            xset,
            verify_after_execute=verify_after_execute,
        ),
        RunContext(events.append, lambda: None),
        _deps(
            executor=cancel_executor,
            verifier=lambda *args: pytest.fail(
                "verification started after execution cancellation"
            ),
            recordings=recordings,
        ),
    )

    assert result.status is SessionState.CANCELED
    assert result.canceled
    assert result.recording is RecordingStatus.DEGRADED
    result_items = [item for item in result.items if isinstance(item, ItemOutcome)]
    emitted_items = [item for item in events if isinstance(item, ItemOutcome)]
    assert [item.item_id for item in result_items] == [
        str(operation.op_id),
        str(excluded.op_id),
    ]
    assert emitted_items == result_items
    assert result_items[0].outcome is Outcome.SUCCEEDED
    assert result_items[1].outcome is Outcome.SKIPPED
    assert result_items[1].reason == "user-deselected"
    assert recordings[0].finishes == [
        (SessionState.CANCELED, RecordingStatus.DEGRADED)
    ]
