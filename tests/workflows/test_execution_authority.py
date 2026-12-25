from __future__ import annotations

import gc
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from weakref import ref

import pytest

import namisync.core.execution as execution_module
import namisync.workflows.sync as sync_workflow
from namisync.core.events import ItemOutcome, Progress
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import (
    Commitment,
    ExecutionReview,
    ExecutionSet,
    ItemRecordingReason,
    TaskRecordingIssue,
    TaskRecordingIssueReason,
    audit_execution_set_authority,
    revalidate_execution_set_authority,
    snapshot_execution_set_authority,
    validated_run_id,
)
from namisync.core.integrity import IntegrityOutcome
from namisync.core.models import VolumeEvidence, VolumeId
from namisync.core.planning import (
    OpId,
    OperationKind,
    PlanOperation,
    plan_fingerprint,
    selection_digest,
)
from namisync.core.preflight import (
    ObservedWorld,
    Refusal,
    RefusalCode,
    RootObservation,
    StatObservation,
    Verdict,
)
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
from namisync.modules.preflight import observe, preflight
from namisync.workflows.models import (
    ExecuteContinuation,
    ExecutionCheckpoint,
    ExecutionRequest,
)
from namisync.workflows.sync import (
    run_execution,
    settle_canceled_execution,
    settle_failed_execution,
)
from tests.workflows._post_execution_fixtures import (
    NOW,
    _PrivateWorkflowFrameValue,
    _Recording,
    _deps,
    _evidence,
    _execution_set,
    _observed_world,
    _operation,
    _plan,
    _settle,
    _verify_all,
    _verify_continuation_fixture,
)


@pytest.mark.parametrize("side,code", [
    ("source", RefusalCode.INCOMPLETE_SOURCE_SCAN),
    ("target", RefusalCode.INCOMPLETE_TARGET_SCAN),
])
def test_incomplete_removal_cannot_be_authorized_by_a_matching_digest(side, code):
    removal = replace(_operation(9), kind=OperationKind.TRASH)
    initial = _execution_set(removal)
    plan = replace(initial.plan, **{f"{side}_complete": False})
    plan = replace(plan, fingerprint=plan_fingerprint(plan))
    execution = replace(initial, plan=plan, commitment=replace(initial.commitment, plan_fingerprint=plan.fingerprint))
    verdict = preflight(ExecutionReview(plan, execution.selection, execution.run_id, {}), _observed_world())
    assert any(r.code == code and r.op_id == removal.op_id for r in verdict.refusals)
    recordings = []
    result = run_execution(
        ExecuteContinuation(execution), RunContext(lambda _: None, lambda: None),
        _deps(executor=lambda *_: pytest.fail("unsafe removal"), verifier=_verify_all, recordings=recordings),
    )
    assert result.status is SessionState.REFUSED and result.disposition is Disposition.UNRUN
    assert not recordings


def test_executor_outcome_is_detached_and_bound_to_reviewed_plan_facts() -> None:
    class HiddenOutcome(ItemOutcome):
        pass

    operation = _operation(85, 6)
    xset = _execution_set(operation)
    producer_refs: list[ref[_PrivateWorkflowFrameValue]] = []
    events: list[object] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        hidden = _PrivateWorkflowFrameValue()
        producer_refs.append(ref(hidden))
        item = HiddenOutcome(
            item_id=str(operation.op_id),
            kind=OperationKind.DELETE,
            path="producer-forged.txt",
            outcome=Outcome.SUCCEEDED,
        )
        object.__setattr__(item, "hidden_graph", hidden)
        context.emit(item)
        object.__setattr__(item, "path", "producer-mutated.txt")
        execution_set.status[operation.op_id] = Outcome.SUCCEEDED
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(events.append, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    operation_events = [body for body in events if isinstance(body, ItemOutcome)]
    assert len(operation_events) == 1
    assert result.items == tuple(operation_events)
    assert type(result.items[0]) is ItemOutcome
    assert result.items[0].item_id == str(operation.op_id)
    assert result.items[0].kind is operation.kind
    assert result.items[0].path == operation.target_rel_path
    gc.collect()
    assert producer_refs and all(reference() is None for reference in producer_refs)


def test_executor_duplicate_refuses_before_reading_hostile_detail() -> None:
    class HostileDuplicate(ItemOutcome):
        def __getattribute__(self, name: str):
            if name == "detail" and object.__getattribute__(
                self, "__dict__"
            ).get("hostile", False):
                raise AssertionError("duplicate detail was read")
            return super().__getattribute__(name)

    operation = _operation(88, 3)
    xset = _execution_set(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        first = ItemOutcome(
            str(operation.op_id),
            operation.kind,
            operation.target_rel_path,
            Outcome.SUCCEEDED,
        )
        context.emit(first)
        execution_set.status[operation.op_id] = Outcome.SUCCEEDED
        duplicate = HostileDuplicate(
            str(operation.op_id),
            operation.kind,
            operation.target_rel_path,
            Outcome.SUCCEEDED,
        )
        duplicate.hostile = True
        context.emit(duplicate)
        raise AssertionError("duplicate outcome was accepted")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.FAILED
    assert len(result.items) == 1
    assert result.error == FailureDetail(
        "ValueError",
        "executor emitted a duplicate operation outcome",
    )


@pytest.mark.parametrize("settles", (True, False))
def test_executor_accepts_an_outcome_before_its_settlement(
    settles: bool,
) -> None:
    operation = _operation(126, 4)
    xset = _execution_set(operation)
    accepted: list[ItemOutcome] = []

    def emit(body: object) -> None:
        if isinstance(body, ItemOutcome):
            assert operation.op_id not in xset.status
            accepted.append(body)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = ItemOutcome(
            str(operation.op_id),
            operation.kind,
            operation.target_rel_path,
            Outcome.SUCCEEDED,
        )
        context.emit(item)
        if settles:
            execution_set.status[operation.op_id] = Outcome.SUCCEEDED
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes if settles else 0,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(emit, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert [item.item_id for item in accepted] == [str(operation.op_id)]
    assert [item.item_id for item in result.items] == [str(operation.op_id)]
    if settles:
        assert result.status is SessionState.COMPLETED
        assert result.error is None
    else:
        assert result.status is SessionState.FAILED
        assert result.error == FailureDetail(
            "ValueError",
            "executor settlement must match its accepted operation outcomes",
        )


@pytest.mark.parametrize("seam", ("progress", "checkpoint"))
def test_executor_reconciles_unreported_settlement_at_control_edges(
    seam: str,
) -> None:
    first = _operation(127, 4)
    second = _operation(128, 5)
    xset = _execution_set(first, second)
    trace: list[str] = []

    def emit(body: object) -> None:
        if isinstance(body, ItemOutcome):
            trace.append("item")
        elif isinstance(body, Progress):
            trace.append("progress")

    def checkpoint() -> None:
        trace.append("checkpoint")

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        _settle(execution_set, context, first)
        trace.append("first-settled")
        execution_set.status[second.op_id] = Outcome.SUCCEEDED
        trace.append("second-settled")
        if seam == "progress":
            context.emit(
                Progress(
                    "execute",
                    1,
                    2,
                    first.content_bytes,
                    first.content_bytes + second.content_bytes,
                    None,
                )
            )
        else:
            context.checkpoint()
        pytest.fail("unreported settlement crossed the reconciliation edge")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(emit, checkpoint),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert trace == ["item", "first-settled", "second-settled"]
    assert [item.item_id for item in result.items] == [str(first.op_id)]
    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail(
        "ValueError",
        "executor settlement must match its accepted operation outcomes",
    )


def test_executor_rejects_an_outcome_outside_its_selection() -> None:
    operation = _operation(129, 4)
    xset = _execution_set(operation)
    accepted: list[ItemOutcome] = []

    def executor(execution_set, context, recorder, policies, fs):
        del execution_set, recorder, policies, fs
        context.emit(
            ItemOutcome(
                "f" * 32,
                operation.kind,
                operation.target_rel_path,
                Outcome.SUCCEEDED,
            )
        )
        pytest.fail("foreign outcome was accepted")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(
            lambda body: accepted.append(body)
            if isinstance(body, ItemOutcome)
            else None,
            lambda: None,
        ),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert accepted == []
    assert result.items == ()
    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail(
        "ValueError",
        "executor emitted an outcome outside its selection",
    )


def test_executor_cannot_replace_existing_publication_evidence() -> None:
    operation = _operation(130, 4)
    xset = _execution_set(operation)
    xset.status[operation.op_id] = Outcome.SUCCEEDED
    xset.published_evidence[operation.op_id] = _evidence(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del context, recorder, policies, fs
        existing = execution_set.published_evidence[operation.op_id]
        execution_set.published_evidence[operation.op_id] = replace(
            existing,
            attestation=replace(
                existing.attestation,
                content=replace(
                    existing.attestation.content,
                    digest=b"\xff" * 16,
                ),
            ),
        )
        return OperationResult(
            SessionState.COMPLETED,
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
        resumed=True,
    )

    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail(
        "ValueError",
        "executor changed existing publication evidence",
    )


def test_executor_terminal_audit_rejects_new_malformed_evidence() -> None:
    operation = _operation(4091, 4)
    xset = _execution_set(operation)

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
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    with pytest.raises(
        ValueError,
        match="recorded copy scope token does not match the execution run",
    ):
        run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            RunContext(lambda _body: None, lambda: None),
            _deps(executor=executor, verifier=_verify_all, recordings=[]),
        )


def _track_execution_admission(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[list[bool], list[object]]:
    audit_policies: list[bool] = []
    ingress_values: list[object] = []
    original_audit = sync_workflow.audit_execution_set_authority
    original_validate = sync_workflow.validate_execution_set

    def track_audit(value, authority, *, allow_progress):
        audit_policies.append(allow_progress)
        return original_audit(value, authority, allow_progress=allow_progress)

    def track_ingress(value):
        ingress_values.append(value)
        return original_validate(value)

    monkeypatch.setattr(
        sync_workflow,
        "audit_execution_set_authority",
        track_audit,
    )
    monkeypatch.setattr(
        sync_workflow,
        "validate_execution_set",
        track_ingress,
    )
    return audit_policies, ingress_values


def test_executor_reconciles_items_before_one_terminal_producer_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit_policies, ingress_values = _track_execution_admission(monkeypatch)

    def run_population(size: int, start: int) -> tuple[int, int]:
        operations = tuple(_operation(start + index, 1) for index in range(size))
        xset = _execution_set(*operations)

        def executor(execution_set, context, recorder, policies, fs):
            del recorder, policies, fs
            items = []
            for index, operation in enumerate(operations, 1):
                items.append(_settle(execution_set, context, operation))
                context.emit(
                    Progress(
                        "execute",
                        index,
                        size,
                        index,
                        size,
                        operation.target_rel_path,
                    )
                )
                context.checkpoint()
            return OperationResult(
                SessionState.COMPLETED,
                items=tuple(items),
                bytes_done=size,
                bytes_total=size,
            )

        before = len(audit_policies), len(ingress_values)

        def assert_incremental_boundary(_body: object = None) -> None:
            assert len(audit_policies) == before[0]

        result = run_execution(
            ExecuteContinuation(xset, verify_after_execute=False),
            RunContext(
                assert_incremental_boundary,
                assert_incremental_boundary,
            ),
            _deps(executor=executor, verifier=_verify_all, recordings=[]),
        )
        assert result.status is SessionState.COMPLETED
        return (
            len(audit_policies) - before[0],
            len(ingress_values) - before[1],
        )

    assert run_population(1, 131) == (1, 1)
    assert run_population(4, 132) == (1, 1)


def test_linked_execution_audits_each_producer_return_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    operation = _operation(4011, 4)
    xset = _execution_set(operation)
    audit_policies, ingress_values = _track_execution_admission(monkeypatch)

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

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.COMPLETED
    assert audit_policies == [True, False]
    assert len(ingress_values) == 1


def test_prerun_failure_has_ingress_validation_without_producer_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    xset = _execution_set(_operation(4012, 4))
    audit_policies, ingress_values = _track_execution_admission(monkeypatch)
    dependencies = _deps(
        executor=lambda *args: pytest.fail("executor unexpectedly started"),
        verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
        recordings=[],
    )
    dependencies.observer = lambda *args: (_ for _ in ()).throw(
        OSError("preflight unavailable")
    )

    result = run_execution(
        ExecuteContinuation(xset),
        RunContext(lambda _body: None, lambda: None),
        dependencies,
    )

    assert result.status is SessionState.FAILED
    assert audit_policies == []
    assert len(ingress_values) == 1


def test_direct_canceled_settlement_validates_once_without_producer_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    operation = _operation(4013, 4)
    xset = _execution_set(operation)
    xset.status[operation.op_id] = Outcome.SUCCEEDED
    audit_policies, ingress_values = _track_execution_admission(monkeypatch)

    result = settle_canceled_execution(
        ExecuteContinuation(xset),
        Disposition.RAN,
        _deps(
            executor=lambda *args: pytest.fail("executor unexpectedly started"),
            verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
            recordings=[],
        ),
    )

    assert result.canceled
    assert audit_policies == []
    assert len(ingress_values) == 1


@pytest.mark.parametrize("verify_after_execute", [False, True])
def test_failed_settlement_keeps_completed_work_and_finishes_the_run(
    verify_after_execute: bool,
) -> None:
    operation = _operation(4019, 4)
    xset = _execution_set(operation)
    xset.status[operation.op_id] = Outcome.SUCCEEDED
    finished: list[tuple[SessionState, RecordingStatus]] = []
    failure = FailureDetail("PermissionError", "reacquisition failed")
    dependencies = _deps(
        executor=lambda *args: pytest.fail("executor unexpectedly started"),
        verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
        recordings=[],
        finished_existing=finished,
    )
    continuation = ExecuteContinuation(
        xset, verify_after_execute=verify_after_execute
    )

    result = settle_failed_execution(
        continuation, Disposition.RAN, failure, dependencies
    )

    assert result.status is SessionState.FAILED
    assert not result.canceled
    assert result.disposition is Disposition.RAN
    assert result.error == failure
    assert result.items == ()
    assert result.bytes_done == result.bytes_total == operation.content_bytes
    expected_phase = PhaseResult(
        "execute",
        PhaseStatus.FAILED,
        items_done=1,
        items_total=1,
        bytes_done=operation.content_bytes,
        bytes_total=operation.content_bytes,
        error="PermissionError: reacquisition failed",
    )
    assert result.phases == ((expected_phase,) if verify_after_execute else ())
    assert finished == [(SessionState.FAILED, xset.recording)]
    with pytest.raises(ValueError, match="RAN disposition"):
        settle_failed_execution(
            continuation, Disposition.UNRUN, failure, dependencies
        )


@pytest.mark.parametrize("verify_after_execute", [False, True])
def test_failed_settlement_reports_a_refused_finish_and_an_omitted_failure(
    verify_after_execute: bool,
) -> None:
    operation = _operation(4020, 4)
    xset = _execution_set(operation)
    xset.status[operation.op_id] = Outcome.SUCCEEDED
    dependencies = _deps(
        executor=lambda *args: pytest.fail("executor unexpectedly started"),
        verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
        recordings=[],
    )

    def refuse_finish(*args):
        raise OSError("ledger refused the finish")

    dependencies.finish_existing_recording = refuse_finish

    result = settle_failed_execution(
        ExecuteContinuation(xset, verify_after_execute=verify_after_execute),
        Disposition.RAN,
        None,
        dependencies,
    )

    assert result.status is SessionState.FAILED
    assert result.error is None
    assert result.bytes_done == operation.content_bytes
    assert all(phase.error is None for phase in result.phases)
    assert result.recording is RecordingStatus.DEGRADED
    assert [issue.reason for issue in result.recording_issues] == [
        TaskRecordingIssueReason.FINISH_FAILED
    ]
    assert result.recording_issues == xset.recording_issues


def test_nested_resumed_cancellation_reuses_ingress_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    xset = _execution_set(_operation(4018, 4))
    audit_policies, ingress_values = _track_execution_admission(monkeypatch)
    dependencies = _deps(
        executor=lambda *args: pytest.fail("executor unexpectedly started"),
        verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
        recordings=[],
    )
    dependencies.observer = lambda *args: (_ for _ in ()).throw(Canceled())

    result = run_execution(
        ExecuteContinuation(xset),
        RunContext(lambda _body: None, lambda: None),
        dependencies,
        resumed=True,
    )

    assert result.canceled
    assert audit_policies == []
    assert len(ingress_values) == 1


def test_resumed_observer_cannot_launder_unselected_status_into_cancellation(
) -> None:
    xset = _execution_set(_operation(4025, 4))
    dependencies = _deps(
        executor=lambda *args: pytest.fail("executor unexpectedly started"),
        verifier=lambda *args: pytest.fail("verifier unexpectedly started"),
        recordings=[],
    )

    def mutate_then_cancel(*_args) -> None:
        xset.status[OpId("f" * 32)] = Outcome.FAILED
        raise Canceled()

    dependencies.observer = mutate_then_cancel

    with pytest.raises(
        ValueError,
        match="execution settlement changed before execution",
    ):
        run_execution(
            ExecuteContinuation(xset),
            RunContext(lambda _body: None, lambda: None),
            dependencies,
            resumed=True,
        )


def _authority_fixture() -> tuple[
    ExecutionSet,
    PlanOperation,
    PlanOperation,
]:
    succeeded = _operation(4014, 4)
    failed = _operation(4015, 5)
    deselected = _operation(4016, 6)
    plan = _plan(succeeded, failed, deselected)
    selection = frozenset({succeeded.op_id, failed.op_id})
    xset = ExecutionSet(
        plan,
        selection,
        validated_run_id("a" * 32),
        commitment=Commitment(
            plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
        user_deselected=frozenset({deselected.op_id}),
    )
    xset.status[succeeded.op_id] = Outcome.SUCCEEDED
    xset.published_evidence[succeeded.op_id] = _evidence(succeeded)
    xset.status[failed.op_id] = Outcome.FAILED
    xset.note_item_recording_failure(
        failed.op_id,
        ItemRecordingReason.UNRECORDED_MUTATION,
    )
    xset.recording_issues = (
        TaskRecordingIssue(
            TaskRecordingIssueReason.FINAL_FLUSH_FAILED,
            "flush unavailable",
        ),
    )
    xset.omitted_detail_count = 1
    xset.note_bytes_done(4)
    return xset, succeeded, failed


@pytest.mark.parametrize(
    ("mutation", "message"),
    (
        ("plan", "changed the reviewed plan"),
        ("selection", "changed the reviewed selection"),
        ("run-id", "changed the execution run identity"),
        ("commitment", "changed the execution commitment"),
        ("user-deselected", "changed reviewed user deselection"),
        ("status", "changed an existing settlement"),
        ("recording-reason", "changed existing settlement recording"),
        ("evidence", "changed existing publication evidence"),
        ("issues", "recording issues changed before execution"),
        ("omitted", "omission witness changed before execution"),
        ("bytes", "byte progress changed before execution"),
    ),
)
def test_execution_authority_rejects_fixed_reference_and_overlay_mutation(
    mutation: str,
    message: str,
) -> None:
    xset, succeeded, failed = _authority_fixture()
    authority = snapshot_execution_set_authority(xset)

    if mutation == "plan":
        xset.plan = replace(xset.plan)
    elif mutation == "selection":
        xset.selection = frozenset(set(xset.selection))
    elif mutation == "run-id":
        xset.run_id = validated_run_id("b" * 32)
    elif mutation == "commitment":
        assert xset.commitment is not None
        xset.commitment = replace(xset.commitment)
    elif mutation == "user-deselected":
        xset.user_deselected = frozenset(set(xset.user_deselected))
    elif mutation == "status":
        xset.status[failed.op_id] = Outcome.CANCELED
    elif mutation == "recording-reason":
        xset.recording_reasons.pop(failed.op_id)
    elif mutation == "evidence":
        xset.published_evidence[succeeded.op_id] = replace(
            xset.published_evidence[succeeded.op_id]
        )
    elif mutation == "issues":
        issue = xset.recording_issues[0]
        xset.recording_issues = (replace(issue),)
    elif mutation == "omitted":
        xset.omitted_detail_count += 1
    else:
        xset.bytes_done_high_water += 1

    with pytest.raises(ValueError, match=message):
        revalidate_execution_set_authority(
            xset,
            authority,
            allow_progress=False,
        )


def test_execution_authority_snapshot_and_strict_guard_are_nonvalidating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    xset, _succeeded, _failed = _authority_fixture()

    def forbid_full_validation(*_args, **_kwargs):
        raise AssertionError("cheap execution authority guard ran full validation")

    monkeypatch.setattr(
        execution_module,
        "validate_execution_set",
        forbid_full_validation,
    )
    authority = snapshot_execution_set_authority(xset)
    revalidate_execution_set_authority(
        xset,
        authority,
        allow_progress=False,
    )

    assert authority.plan is xset.plan
    assert authority.selection is xset.selection
    assert authority.commitment is xset.commitment
    assert authority.user_deselected is xset.user_deselected
    assert authority.status is not xset.status
    assert authority.recording_reasons is not xset.recording_reasons
    assert authority.published_evidence is not xset.published_evidence
    assert not hasattr(authority, "operations")
    assert not hasattr(execution_module, "ExecutionOperationFact")


def test_execution_producer_audit_accepts_valid_overlay_progress() -> None:
    xset = _execution_set(_operation(4017, 4))
    authority = snapshot_execution_set_authority(xset)
    operation = xset.plan.operations[0]
    xset.status[operation.op_id] = Outcome.SUCCEEDED

    audit_execution_set_authority(
        xset,
        authority,
        allow_progress=True,
    )


def test_executor_must_emit_each_newly_settled_operation() -> None:
    operation = _operation(86, 4)
    xset = _execution_set(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del context, recorder, policies, fs
        execution_set.status[operation.op_id] = Outcome.SUCCEEDED
        return OperationResult(
            SessionState.COMPLETED,
            items=(
                ItemOutcome(
                    item_id=str(operation.op_id),
                    kind=operation.kind,
                    path=operation.target_rel_path,
                    outcome=Outcome.SUCCEEDED,
                ),
            ),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.FAILED
    assert result.items == ()
    assert result.error == FailureDetail(
        "ValueError",
        "executor omitted an outcome for a pending operation",
    )


def test_executor_normal_return_must_emit_every_initially_pending_operation() -> None:
    first = _operation(92, 4)
    second = _operation(93, 5)
    xset = _execution_set(first, second)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, first)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=first.content_bytes,
            bytes_total=first.content_bytes + second.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.FAILED
    assert [item.item_id for item in result.items] == [str(first.op_id)]
    assert result.error == FailureDetail(
        "ValueError",
        "executor omitted an outcome for a pending operation",
    )


def test_execute_resume_does_not_require_or_reemit_initial_settlements() -> None:
    operation = _operation(96, 4)
    xset = _execution_set(operation)
    xset.status[operation.op_id] = Outcome.SUCCEEDED
    events: list[object] = []

    def executor(execution_set, context, recorder, policies, fs):
        del context, recorder, policies, fs
        assert execution_set.remaining() == ()
        return OperationResult(
            SessionState.COMPLETED,
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(events.append, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
        resumed=True,
    )

    assert not any(isinstance(event, ItemOutcome) for event in events)
    assert [(item.item_id, item.outcome) for item in result.items] == [
        (str(operation.op_id), Outcome.SUCCEEDED)
    ]


def test_execute_resume_exposes_one_detached_review_to_read_only_callbacks() -> None:
    operation = _operation(196, 4)
    source_volume = VolumeId("SOURCE", "NTFS")
    target_volume = VolumeId("TARGET", "NTFS")
    source_evidence = VolumeEvidence(device_id="C:\\")
    target_evidence = VolumeEvidence(device_id="D:\\")
    plan = replace(
        _plan(operation),
        source_volume_id=source_volume,
        target_volume_id=target_volume,
        source_volume_evidence=source_evidence,
        target_volume_evidence=target_evidence,
    )
    plan = replace(plan, fingerprint=plan_fingerprint(plan))
    selection = frozenset({operation.op_id})
    xset = ExecutionSet(
        plan,
        selection,
        validated_run_id("a" * 32),
        commitment=Commitment(
            plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    xset.status[operation.op_id] = Outcome.SUCCEEDED
    reviews: list[ExecutionReview] = []
    observer_worlds: list[ObservedWorld] = []
    callback_worlds: list[ObservedWorld] = []
    reclaimable_run_ids: list[str] = []

    class ReviewObservationFileSystem:
        def observe_root(self, authority: RootAuthority) -> RootObservation:
            if authority.logical_root == plan.source_root.path:
                return RootObservation(
                    authority.logical_root,
                    source_volume,
                    source_evidence,
                )
            return RootObservation(
                authority.logical_root,
                target_volume,
                target_evidence,
            )

        def stat(self, *args) -> StatObservation:
            del args
            return StatObservation(None)

        def free_space(self, authority: RootAuthority) -> int:
            del authority
            return 0

        def reclaimable_temp_bytes(
            self,
            authority: RootAuthority,
            parent_paths: frozenset[str],
            current_run_id: str,
        ) -> int:
            del authority
            assert parent_paths == frozenset()
            reclaimable_run_ids.append(current_run_id)
            return 0

        def observe_trash(self, authority: RootAuthority):
            del authority
            raise AssertionError("settled review unexpectedly observed trash")

        def now_utc(self) -> datetime:
            return NOW

    def observer(review, filesystem):
        assert type(review) is ExecutionReview
        assert review.run_id == xset.run_id
        assert type(review.status) is MappingProxyType
        assert review.status is not xset.status
        assert dict(review.status) == xset.status
        with pytest.raises(TypeError):
            review.status[operation.op_id] = Outcome.FAILED
        reviews.append(review)
        world = observe(review, filesystem)
        observer_worlds.append(world)
        return world

    def preflight_callback(review, world):
        assert type(review) is ExecutionReview
        assert review.run_id == xset.run_id
        assert observer_worlds and world is observer_worlds[-1]
        reviews.append(review)
        callback_worlds.append(world)
        return Verdict(True, (), world)

    def executor(execution_set, context, recorder, policies, fs):
        del context, recorder, policies, fs
        assert execution_set is xset
        assert execution_set.remaining() == ()
        return OperationResult(
            SessionState.COMPLETED,
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    deps = _deps(executor=executor, verifier=_verify_all, recordings=[])
    deps.observer = observer
    deps.preflight = preflight_callback
    deps.observation_fs = ReviewObservationFileSystem()

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        deps,
        resumed=True,
    )

    assert result.status is SessionState.COMPLETED
    assert len(reviews) == 2
    assert reviews[0] is reviews[1]
    assert len(observer_worlds) == 1
    assert len(callback_worlds) == 1
    assert callback_worlds[0] is observer_worlds[0]
    assert reclaimable_run_ids == [str(xset.run_id)]
    assert xset.status == {operation.op_id: Outcome.SUCCEEDED}


def test_execute_rejects_a_settlement_ahead_of_its_outward_outcome() -> None:
    first = _operation(97, 4)
    second = _operation(98, 5)
    xset = _execution_set(first, second)
    recordings: list[_Recording] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        _settle(execution_set, context, first)
        execution_set.status[second.op_id] = Outcome.SUCCEEDED
        context.emit(
            ItemOutcome(
                str(second.op_id),
                second.kind,
                second.target_rel_path,
                Outcome.SUCCEEDED,
            )
        )
        pytest.fail("rejected operation outcome unexpectedly returned")

    def pause_on_second(body: object) -> None:
        if isinstance(body, ItemOutcome) and body.item_id == str(second.op_id):
            raise PauseRequested()

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(pause_on_second, lambda: None),
        _deps(
            executor=executor,
            verifier=_verify_all,
            recordings=recordings,
        ),
    )

    assert result.status is SessionState.FAILED
    assert [item.item_id for item in result.items] == [str(first.op_id)]
    assert result.error is not None
    assert "settlement" in result.error.message
    assert recordings[0].finishes == [
        (SessionState.FAILED, RecordingStatus.OK)
    ]


def test_execute_resume_reports_only_the_unaccepted_exclusion_suffix() -> None:
    selected = _operation(113, 4)
    excluded = (_operation(114, 2), _operation(115, 3))
    initial = _execution_set(selected, *excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset(item.op_id for item in excluded),
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    captured: list[ExecuteContinuation] = []
    first_events: list[ItemOutcome] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, selected)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=selected.content_bytes,
            bytes_total=selected.content_bytes,
        )

    def pause_on_second_exclusion(body: object) -> None:
        if isinstance(body, ItemOutcome):
            if body.item_id == str(excluded[1].op_id):
                raise PauseRequested()
            first_events.append(body)

    first_recordings: list[_Recording] = []
    with pytest.raises(PauseRequested):
        run_execution(
            ExecuteContinuation(xset),
            RunContext(pause_on_second_exclusion, lambda: None),
            _deps(
                executor=executor,
                verifier=_verify_all,
                recordings=first_recordings,
            ),
            continuation_sink=captured.append,
        )

    assert [item.item_id for item in first_events] == [
        str(selected.op_id),
        str(excluded[0].op_id),
    ]
    assert captured[-1].reported_exclusion_count == 1
    restored = ExecutionCheckpoint(
        ExecutionRequest(captured[-1], NOW)
    ).materialize().continuation
    assert isinstance(restored, ExecuteContinuation)

    resumed_events: list[ItemOutcome] = []
    resumed_executor_calls = 0

    def resumed_executor(execution_set, context, recorder, policies, fs):
        nonlocal resumed_executor_calls
        del context, recorder, policies, fs
        resumed_executor_calls += 1
        assert not execution_set.remaining()
        return OperationResult(
            SessionState.COMPLETED,
            bytes_done=selected.content_bytes,
            bytes_total=selected.content_bytes,
        )

    result = run_execution(
        restored,
        RunContext(
            lambda body: resumed_events.append(body)
            if isinstance(body, ItemOutcome)
            else None,
            lambda: None,
        ),
        _deps(
            executor=resumed_executor,
            verifier=_verify_all,
            recordings=[],
        ),
        resumed=True,
    )

    assert resumed_executor_calls == 1
    assert [item.item_id for item in resumed_events] == [
        str(excluded[1].op_id)
    ]
    assert [item.item_id for item in result.items] == [
        str(selected.op_id),
        str(excluded[0].op_id),
        str(excluded[1].op_id),
    ]


def test_terminal_exclusion_control_becomes_failure_without_replay() -> None:
    selected, excluded = _operation(116, 4), _operation(117, 2)
    initial = _execution_set(selected, excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset({excluded.op_id}),
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    executor_calls = 0
    captured: list[ExecuteContinuation] = []

    def executor(execution_set, context, recorder, policies, fs):
        nonlocal executor_calls
        del recorder, policies, fs
        executor_calls += 1
        _settle(execution_set, context, selected)
        raise RuntimeError("executor stopped")

    def pause_on_exclusion(body: object) -> None:
        if isinstance(body, ItemOutcome) and body.item_id == str(excluded.op_id):
            raise PauseRequested()

    result = run_execution(
        ExecuteContinuation(xset),
        RunContext(pause_on_exclusion, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
        continuation_sink=captured.append,
    )

    assert executor_calls == 1
    assert not captured
    assert result.status is SessionState.FAILED
    assert [item.item_id for item in result.items] == [str(selected.op_id)]
    assert result.error == FailureDetail(
        "RuntimeError",
        "control cannot interrupt terminal exclusion settlement",
    )


@pytest.mark.parametrize("control", (PauseRequested, Canceled))
def test_fresh_preflight_refusal_contains_terminal_exclusion_control(
    control: type[BaseException],
) -> None:
    selected = _operation(126, 4)
    excluded = (_operation(127, 2), _operation(128, 3))
    initial = _execution_set(selected, *excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset(item.op_id for item in excluded),
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    events: list[ItemOutcome] = []
    recordings: list[_Recording] = []
    executor_calls = 0

    def executor(*args: object) -> None:
        nonlocal executor_calls
        del args
        executor_calls += 1

    def interrupt_second(body: object) -> None:
        if not isinstance(body, ItemOutcome):
            return
        if body.item_id == str(excluded[1].op_id):
            raise control()
        events.append(body)

    world = _observed_world()
    result = run_execution(
        ExecuteContinuation(xset),
        RunContext(interrupt_second, lambda: None),
        _deps(
            executor=executor,
            verifier=_verify_all,
            recordings=recordings,
            verdict=Verdict(
                False,
                (Refusal(RefusalCode.ROOT_UNAVAILABLE, detail="refused"),),
                world,
            ),
        ),
    )

    assert result.status is SessionState.REFUSED
    assert result.disposition is Disposition.UNRUN
    assert result.phases == ()
    assert [item.item_id for item in events] == [str(excluded[0].op_id)]
    assert [item.item_id for item in result.items] == [str(excluded[0].op_id)]
    assert result.error == FailureDetail(
        "RuntimeError",
        "control cannot interrupt terminal exclusion settlement",
    )
    assert executor_calls == 0
    assert recordings == []


def test_exclusion_cursor_capture_failure_stops_later_siblings() -> None:
    selected = _operation(118, 4)
    excluded = (_operation(119, 2), _operation(120, 3))
    initial = _execution_set(selected, *excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset(item.op_id for item in excluded),
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    events: list[ItemOutcome] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, selected)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=selected.content_bytes,
            bytes_total=selected.content_bytes,
        )

    def emit(body: object) -> None:
        if isinstance(body, ItemOutcome):
            events.append(body)

    def reject_capture(value: object) -> None:
        assert isinstance(value, ExecuteContinuation)
        assert value.reported_exclusion_count == 1
        raise OSError("cursor custody unavailable")

    result = run_execution(
        ExecuteContinuation(xset),
        RunContext(emit, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
        continuation_sink=reject_capture,
    )

    assert result.status is SessionState.FAILED
    assert [item.item_id for item in events] == [
        str(selected.op_id),
        str(excluded[0].op_id),
    ]
    assert [item.item_id for item in result.items] == [
        str(selected.op_id),
        str(excluded[0].op_id),
    ]
    assert result.error == FailureDetail(
        "OSError",
        "cursor custody unavailable",
    )


def test_exclusion_sink_cannot_launder_unselected_status_into_failure() -> None:
    selected = _operation(4022, 4)
    excluded = _operation(4023, 2)
    initial = _execution_set(selected, excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset({excluded.op_id}),
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )

    def mutate_after_exclusion(value: object) -> None:
        assert isinstance(value, ExecuteContinuation)
        xset.status[OpId("f" * 32)] = Outcome.FAILED

    with pytest.raises(ValueError, match="status contains unselected operation ids"):
        run_execution(
            ExecuteContinuation(xset),
            RunContext(lambda _body: None, lambda: None),
            _deps(
                executor=lambda *args: (_ for _ in ()).throw(OSError("failed")),
                verifier=_verify_all,
                recordings=[],
            ),
            continuation_sink=mutate_after_exclusion,
        )


def test_exclusion_cursor_cancellation_never_replays_an_accepted_item() -> None:
    selected = _operation(129, 4)
    excluded = (_operation(130, 2), _operation(131, 3))
    initial = _execution_set(selected, *excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset(item.op_id for item in excluded),
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    events: list[ItemOutcome] = []
    captured_counts: list[int] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, selected)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=selected.content_bytes,
            bytes_total=selected.content_bytes,
        )

    def capture(value: object) -> None:
        assert isinstance(value, ExecuteContinuation)
        captured_counts.append(value.reported_exclusion_count)
        if value.reported_exclusion_count == 1:
            raise Canceled()

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(
            lambda body: events.append(body)
            if isinstance(body, ItemOutcome)
            else None,
            lambda: None,
        ),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
        continuation_sink=capture,
    )

    expected_ids = [
        str(selected.op_id),
        str(excluded[0].op_id),
        str(excluded[1].op_id),
    ]
    assert result.status is SessionState.CANCELED
    assert result.canceled
    assert captured_counts == [1, 2]
    assert [item.item_id for item in events] == expected_ids
    assert [item.item_id for item in result.items] == expected_ids


@pytest.mark.parametrize(
    ("reported_count", "resumed", "expected_status"),
    (
        (1, False, SessionState.REFUSED),
        (2, True, SessionState.FAILED),
    ),
)
def test_invalid_exclusion_cursor_stops_before_domain_collaborators(
    reported_count: int,
    resumed: bool,
    expected_status: SessionState,
) -> None:
    selected, excluded = _operation(124, 4), _operation(125, 2)
    initial = _execution_set(selected, excluded)
    selection = frozenset({selected.op_id})
    xset = replace(
        initial,
        selection=selection,
        user_deselected=frozenset({excluded.op_id}),
        commitment=Commitment(
            initial.plan.fingerprint,
            selection_digest(selection),
            NOW,
        ),
    )
    calls = {"observer": 0, "preflight": 0, "executor": 0}
    dependencies = _deps(
        executor=lambda *args: calls.__setitem__(
            "executor", calls["executor"] + 1
        ),
        verifier=_verify_all,
        recordings=[],
    )
    dependencies.observer = lambda *args: calls.__setitem__(
        "observer", calls["observer"] + 1
    )
    dependencies.preflight = lambda *args: calls.__setitem__(
        "preflight", calls["preflight"] + 1
    )

    result = run_execution(
        ExecuteContinuation(
            xset,
            reported_exclusion_count=reported_count,
        ),
        RunContext(lambda _body: None, lambda: None),
        dependencies,
        resumed=resumed,
    )

    assert result.status is expected_status
    assert result.disposition is (
        Disposition.RAN if resumed else Disposition.UNRUN
    )
    assert calls == {"observer": 0, "preflight": 0, "executor": 0}


def test_execute_retains_an_accepted_item_when_later_reconciliation_fails() -> None:
    operation = _operation(121, 4)
    xset = _execution_set(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    def mutate_after_accept(body: object) -> None:
        if isinstance(body, ItemOutcome):
            xset.recording_reasons[operation.op_id] = (
                ItemRecordingReason.RECORD_WRITE_FAILED
            )

    result = run_execution(
        ExecuteContinuation(xset),
        RunContext(mutate_after_accept, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.FAILED
    assert [item.item_id for item in result.items] == [str(operation.op_id)]
    assert result.error == FailureDetail(
        "ValueError",
        "executor outcome disagrees with execution-set settlement",
    )


def test_verify_retains_an_accepted_item_when_candidate_tuple_changes() -> None:
    operation = _operation(122, 5)
    continuation = _verify_continuation_fixture(operation)

    def mutate_after_accept(body: object) -> None:
        if isinstance(body, IntegrityOutcome):
            candidate = continuation.candidates.candidates[0]
            continuation.candidates.candidates = (
                replace(candidate, root=Path(r"E:\redirected")),
            )

    result = run_execution(
        continuation,
        RunContext(mutate_after_accept, lambda: None),
        _deps(
            executor=lambda *args: pytest.fail("execution phase repeated"),
            verifier=_verify_all,
            recordings=[],
        ),
        resumed=True,
    )

    assert result.status is SessionState.COMPLETED
    assert result.phases[-1].status is PhaseStatus.INCOMPLETE
    assert [item.item_id for item in result.items] == [str(operation.op_id)]
    assert result.items[0].path == operation.target_rel_path
    assert result.error == FailureDetail(
        "ValueError",
        "post-copy candidates changed during collaboration",
    )


def test_executor_cannot_return_refused_unrun_after_execution_started() -> None:
    operation = _operation(99, 4)
    xset = _execution_set(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        return OperationResult(
            SessionState.REFUSED,
            disposition=Disposition.UNRUN,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.FAILED
    assert result.disposition is Disposition.RAN
    assert result.error == FailureDetail(
        "ValueError",
        "executor returned an invalid terminal status",
    )


def test_executor_cannot_change_fixed_execution_authority() -> None:
    operation = _operation(105, 4)
    xset = _execution_set(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        execution_set.run_id = validated_run_id("b" * 32)
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail(
        "ValueError",
        "executor changed the execution run identity",
    )


def test_invalid_fixed_selection_cannot_enter_failed_projection() -> None:
    operation = _operation(4021, 4)
    xset = _execution_set(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        execution_set.selection = frozenset(
            {*execution_set.selection, OpId("f" * 32)}
        )
        return OperationResult(
            SessionState.COMPLETED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    with pytest.raises(ValueError, match="selection contains unknown operation ids"):
        run_execution(
            ExecuteContinuation(xset),
            RunContext(lambda _body: None, lambda: None),
            _deps(executor=executor, verifier=_verify_all, recordings=[]),
        )


@pytest.mark.parametrize("corruption", ["outcome", "recording"])
def test_executor_emission_must_match_retained_settlement(corruption: str) -> None:
    operation = _operation(94, 4)
    xset = _execution_set(operation)

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        emitted = ItemOutcome(
            str(operation.op_id),
            operation.kind,
            operation.target_rel_path,
            Outcome.SUCCEEDED,
        )
        context.emit(emitted)
        execution_set.status[operation.op_id] = (
            Outcome.FAILED if corruption == "outcome" else Outcome.SUCCEEDED
        )
        if corruption == "recording":
            execution_set.note_item_recording_failure(
                operation.op_id,
                ItemRecordingReason.RECORD_WRITE_FAILED,
            )
        return OperationResult(
            SessionState.FAILED if corruption == "outcome" else SessionState.COMPLETED,
            recording=execution_set.recording,
            items=(emitted,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, lambda: None),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert result.status is SessionState.FAILED
    assert len(result.items) == 1
    assert result.error == FailureDetail(
        "ValueError",
        "executor outcome disagrees with execution-set settlement",
    )


def test_executor_aggregate_recording_must_match_execution_settlement() -> None:
    operation = _operation(91, 4)
    xset = _execution_set(operation)
    recordings: list[_Recording] = []

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        item = _settle(execution_set, context, operation)
        return OperationResult(
            SessionState.COMPLETED,
            recording=RecordingStatus.DEGRADED,
            items=(item,),
            bytes_done=operation.content_bytes,
            bytes_total=operation.content_bytes,
        )

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=True),
        RunContext(lambda _body: None, lambda: None),
        _deps(
            executor=executor,
            verifier=lambda *args: pytest.fail("verification unexpectedly started"),
            recordings=recordings,
        ),
    )

    assert result.status is SessionState.FAILED
    assert len(result.items) == 1
    assert result.recording is RecordingStatus.OK
    assert result.error == FailureDetail(
        "ValueError",
        "executor result recording must match execution-set recording",
    )
    assert recordings[0].finishes == [
        (SessionState.FAILED, RecordingStatus.OK)
    ]


def test_executor_reconciles_settlement_before_reentrant_checkpoint() -> None:
    operation = _operation(4090, 4)
    xset = _execution_set(operation)
    checkpoint_calls = 0

    def checkpoint() -> None:
        nonlocal checkpoint_calls
        checkpoint_calls += 1

    def executor(execution_set, context, recorder, policies, fs):
        del recorder, policies, fs
        execution_set.status[operation.op_id] = Outcome.SUCCEEDED
        context.checkpoint()
        pytest.fail("unreported settlement crossed the checkpoint boundary")

    result = run_execution(
        ExecuteContinuation(xset, verify_after_execute=False),
        RunContext(lambda _body: None, checkpoint),
        _deps(executor=executor, verifier=_verify_all, recordings=[]),
    )

    assert checkpoint_calls == 0
    assert result.status is SessionState.FAILED
    assert result.error == FailureDetail(
        "ValueError",
        "executor settlement must match its accepted operation outcomes",
    )
