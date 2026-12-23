from __future__ import annotations

import gc
from dataclasses import fields, replace
from types import SimpleNamespace
from weakref import ref

import pytest

import namisync.core.review as review_module
import namisync.modules.planner as planner_module
from namisync.core.models import (
    CapabilityProfile,
    DirRecord,
    FileIdentity,
    FileRecord,
    MetadataSnapshot,
    Root,
    ScanResult,
    ScanScope,
    ScanWarning,
    ScanWarningCode,
    UnsupportedRecord,
    VolumeEvidence,
    VolumeId,
)
from namisync.core.planning import (
    FilterSet,
    MappingSnapshot,
    Plan,
    PlanOperation,
    SyncOptions,
)
from namisync.core.review import (
    PlanReviewAdmission,
    PlanReviewProducerAdmission,
    ReviewFactLimitExceeded,
    adopt_plan_scan_result,
    _PlanReviewLimitSignal,
)
from namisync.core.scalars import MAX_SIGNED_64, ScalarDomainError
from namisync.modules.planner import (
    adopt_plan_candidate,
    plan,
    snapshot_mapping_snapshot,
)
from tests._plan_review_fixtures import (
    SOURCE_ROOT,
    TARGET_ROOT,
    _PrivatePlanFrameValue,
    _directory,
    _file,
    _fill_final_ledger,
    _mapping,
    _planned,
    _raise_with_private_plan_frame,
    _scan,
    _two_mapping_items,
    _unsupported,
)


def test_mapping_source_populations_are_independent_not_aggregate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 2)
    source = _scan(SOURCE_ROOT)
    target = _scan(TARGET_ROOT)
    value = MappingSnapshot(
        source.volume_id,
        target.volume_id,
        **_two_mapping_items(),
    )
    retained = PlanReviewAdmission()
    assert snapshot_mapping_snapshot(
        value,
        review_admission=PlanReviewProducerAdmission(),
    ) == value
    _fill_final_ledger(retained)


def test_scan_adoption_preserves_identity_without_constructor_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = _file("file.bin", identity=FileIdentity("SOURCE", 1))
    value = _scan(
        SOURCE_ROOT,
        files=(record,),
        directories=(_directory("folder"),),
        unsupported=(_unsupported("link.bin"),),
        warnings=(ScanWarning(ScanWarningCode.DISAPPEARED, "gone.bin"),),
    )

    def forbid_construction(_value: object) -> None:
        raise AssertionError("scan adoption reconstructed a validated contract")

    for contract in (
        CapabilityProfile,
        DirRecord,
        FileIdentity,
        FileRecord,
        MetadataSnapshot,
        Root,
        ScanResult,
        ScanScope,
        ScanWarning,
        UnsupportedRecord,
        VolumeEvidence,
        VolumeId,
    ):
        monkeypatch.setattr(contract, "__post_init__", forbid_construction)

    adopted = adopt_plan_scan_result(value, PlanReviewProducerAdmission())

    assert adopted is value
    assert adopted.files[0] is record


def test_mapping_snapshot_and_plan_adoption_preserve_semantics() -> None:
    source = _scan(SOURCE_ROOT, files=(_file("file.bin"),))
    target = _scan(TARGET_ROOT)
    mapping = _mapping(source, target)
    copied_mapping = snapshot_mapping_snapshot(mapping)
    assert copied_mapping == mapping and copied_mapping is not mapping

    raw_plan = _planned(source, target, mapping)
    adopted_plan = adopt_plan_candidate(raw_plan, source, target, SyncOptions())
    assert adopted_plan is raw_plan
    assert adopted_plan.operations[0] is raw_plan.operations[0]

    wrong_fingerprint = replace(raw_plan, fingerprint="f" * 64)
    with pytest.raises(ValueError, match="fingerprint"):
        adopt_plan_candidate(
            wrong_fingerprint,
            source,
            target,
            SyncOptions(),
        )


def test_plan_adoption_does_not_reconstruct_plan_graph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _scan(SOURCE_ROOT, files=(_file("file.bin"),))
    target = _scan(TARGET_ROOT)
    raw_plan = _planned(source, target)

    def forbid_construction(_value: object) -> None:
        raise AssertionError("plan adoption reconstructed a plan contract")

    monkeypatch.setattr(Plan, "__post_init__", forbid_construction)
    monkeypatch.setattr(PlanOperation, "__post_init__", forbid_construction)

    adopted = adopt_plan_candidate(raw_plan, source, target, SyncOptions())

    assert adopted is raw_plan
    assert adopted.operations[0] is raw_plan.operations[0]


def test_plan_adoption_accepts_asymmetric_endpoint_evidence() -> None:
    source = replace(_scan(SOURCE_ROOT), volume_evidence=None)
    target = _scan(TARGET_ROOT)
    raw_plan = _planned(source, target)

    adopted = adopt_plan_candidate(raw_plan, source, target, SyncOptions())

    assert adopted is raw_plan
    assert adopted.source_volume_evidence is None
    assert adopted.target_volume_evidence is target.volume_evidence


def test_plan_adoption_rejects_ordinary_wrong_shapes_and_compound_drift() -> None:
    source = _scan(SOURCE_ROOT, files=(_file("file.bin"),))
    target = _scan(TARGET_ROOT)
    raw_plan = _planned(source, target)
    operation = raw_plan.operations[0]

    plan_lookalike = SimpleNamespace(
        **{
            field.name: getattr(raw_plan, field.name)
            for field in fields(raw_plan)
        }
    )
    with pytest.raises(TypeError, match="exact Plan"):
        adopt_plan_candidate(plan_lookalike, source, target, SyncOptions())

    list_operations = replace(
        raw_plan,
        operations=list(raw_plan.operations),  # type: ignore[arg-type]
    )
    with pytest.raises(TypeError, match="exact tuple"):
        adopt_plan_candidate(list_operations, source, target, SyncOptions())

    operation_lookalike = SimpleNamespace(
        **{
            field.name: getattr(operation, field.name)
            for field in fields(operation)
        }
    )
    lookalike_operation_plan = replace(
        raw_plan,
        operations=(operation_lookalike,),  # type: ignore[arg-type]
    )
    with pytest.raises(TypeError, match="exact PlanOperation"):
        adopt_plan_candidate(
            lookalike_operation_plan,
            source,
            target,
            SyncOptions(),
        )

    wrong_op_id = "0" * 32 if operation.op_id != "0" * 32 else "f" * 32
    wrong_operation = replace(operation, op_id=wrong_op_id)
    wrong_intent_plan = replace(raw_plan, operations=(wrong_operation,))
    with pytest.raises(ValueError, match="canonical intent"):
        adopt_plan_candidate(wrong_intent_plan, source, target, SyncOptions())

    wrong_endpoint_plan = replace(
        raw_plan,
        source_root=Root(r"C:\other", "other"),
    )
    with pytest.raises(ValueError, match="endpoint evidence"):
        adopt_plan_candidate(wrong_endpoint_plan, source, target, SyncOptions())

    wrong_policy_plan = replace(
        raw_plan,
        filter_snapshot=FilterSet(("*.tmp",)),
    )
    with pytest.raises(ValueError, match="policy snapshot"):
        adopt_plan_candidate(wrong_policy_plan, source, target, SyncOptions())

    wrong_volumes_plan = replace(raw_plan, required_volumes=frozenset())
    with pytest.raises(ValueError, match="required volumes"):
        adopt_plan_candidate(wrong_volumes_plan, source, target, SyncOptions())

    wrong_bytes_plan = replace(raw_plan, required_bytes=raw_plan.required_bytes + 1)
    with pytest.raises(ValueError, match="required bytes"):
        adopt_plan_candidate(wrong_bytes_plan, source, target, SyncOptions())

    wrong_policy_fingerprint_plan = replace(
        raw_plan,
        policy_fingerprint="0" * 64,
    )
    with pytest.raises(ValueError, match="policy fingerprint"):
        adopt_plan_candidate(
            wrong_policy_fingerprint_plan,
            source,
            target,
            SyncOptions(),
        )


def test_plan_adoption_failure_keeps_identity_after_frame_retirement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _scan(SOURCE_ROOT, files=(_file("source.bin"),))
    target = _scan(TARGET_ROOT)
    raw_plan = _planned(source, target)
    failure = ValueError("fingerprint callback failed")
    references: list[ref[_PrivatePlanFrameValue]] = []

    def fail_fingerprint(value: object, checkpoint: object) -> str:
        del value, checkpoint
        _raise_with_private_plan_frame(failure, references)

    monkeypatch.setattr(planner_module, "plan_fingerprint", fail_fingerprint)

    with pytest.raises(ValueError) as raised:
        adopt_plan_candidate(raw_plan, source, target, SyncOptions())

    assert raised.value is failure
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_planner_required_bytes_remains_logical_overflow_owner() -> None:
    source = _scan(
        SOURCE_ROOT,
        files=(
            _file("maximum.bin", size=MAX_SIGNED_64),
            _file("extra.bin", size=1),
        ),
    )
    target = _scan(TARGET_ROOT)
    for admission in (None, PlanReviewProducerAdmission()):
        with pytest.raises(_PlanReviewLimitSignal) as caught:
            plan(
                source,
                target,
                _mapping(source, target),
                SyncOptions(),
                review_admission=admission,
            )
        assert caught.value.fact == ReviewFactLimitExceeded.plan_logical_bytes()
        assert isinstance(caught.value.__cause__, ScalarDomainError)
