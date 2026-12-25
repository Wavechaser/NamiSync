from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from namisync.core.events import ItemOutcome
from namisync.core.evidence import Outcome
from namisync.core.execution import Commitment, ExecutionSet, validated_run_id
from namisync.core.models import CapabilityProfile, Root
from namisync.core.planning import (
    Assignment,
    BlockedReason,
    DeletionPolicy,
    FilterSet,
    OpId,
    OperationKind,
    OperationReason,
    Plan,
    PlanFingerprint,
    PlanOperation,
    PreservationPolicy,
    plan_fingerprint,
    selection_digest,
)
from namisync.core.session import (
    Disposition,
    OperationResult,
    RunContext,
    SessionState,
)
from namisync.workflows.selection import (
    ExclusionReason,
    SELECTION_EXCLUSION_REASONS,
    SelectionRequest,
    SelectionRequestError,
    apply_selection_mutation,
    derive_execution_selection,
    resolve_selection_request,
)
from namisync.workflows.sync import run_execution
from namisync.workflows.views import operation_result_view


def _operation(
    index: int,
    kind: OperationKind,
    target: str,
    *,
    dependencies: tuple[OpId, ...] = (),
    blocked_reason: BlockedReason | None = None,
) -> PlanOperation:
    return PlanOperation(
        op_id=OpId(f"{index:032x}"),
        kind=kind,
        source_rel_path=None if kind is OperationKind.DELETE else target,
        target_rel_path=target,
        source_expected=None,
        target_expected=None,
        intended=None,
        dependencies=dependencies,
        reason=(
            OperationReason.DIRECTORY_CLEANUP
            if kind is OperationKind.DELETE
            else OperationReason.SOURCE_ONLY
        ),
        blocked_reason=blocked_reason,
    )


def _plan(operations: tuple[PlanOperation, ...]) -> Plan:
    profile = CapabilityProfile("NTFS", 100, True, False, 32767, True, True)
    placeholder = Plan(
        source_root=Root(r"C:\source", "source"),
        target_root=Root(r"D:\target", "target"),
        source_volume_id=None,
        target_volume_id=None,
        source_volume_evidence=None,
        target_volume_evidence=None,
        source_profile=profile,
        target_profile=profile,
        source_complete=True,
        target_complete=True,
        operations=operations,
        assignment=Assignment("identity", "1", ()),
        preservation=PreservationPolicy(),
        filter_snapshot=FilterSet(),
        deletion_policy=DeletionPolicy.TRASH,
        trash_on_update=True,
        policy_fingerprint="p" * 64,
        required_volumes=frozenset(),
        required_bytes=0,
        fingerprint=PlanFingerprint("0" * 64),
    )
    return replace(placeholder, fingerprint=plan_fingerprint(placeholder))


def _selection_plan() -> tuple[Plan, tuple[PlanOperation, ...]]:
    folder = _operation(1, OperationKind.MKDIR, "folder")
    child = _operation(
        2,
        OperationKind.COPY,
        r"folder\child.bin",
        dependencies=(folder.op_id,),
    )
    leaf_removal = _operation(3, OperationKind.TRASH, r"old\leaf.bin")
    folder_cleanup = _operation(
        4,
        OperationKind.DELETE,
        "old",
        dependencies=(leaf_removal.op_id,),
    )
    noop = _operation(5, OperationKind.NOOP, "same.bin")
    operations = (folder, child, leaf_removal, folder_cleanup, noop)
    return _plan(operations), operations


@pytest.mark.parametrize("side", ["source", "target"])
def test_incomplete_coverage_excludes_removals_even_on_explicit_reselection(side):
    plan, (folder, child, leaf, cleanup, noop) = _selection_plan()
    plan = replace(plan, **{f"{side}_complete": False})
    plan = replace(plan, fingerprint=plan_fingerprint(plan))
    decision = derive_execution_selection(plan)
    assert decision.selection == {folder.op_id, child.op_id, noop.op_id}
    assert not decision.requires_destructive_confirmation
    assert {item.op_id for item in decision.exclusions if item.reason == ExclusionReason.INCOMPLETE_SCAN} == {
        leaf.op_id, cleanup.op_id,
    }
    with pytest.raises(ValueError, match="safety-excluded"):
        apply_selection_mutation(plan, frozenset(), reselect=frozenset({leaf.op_id}))


def test_br_g_12_user_deselection_cascades_and_reselection_closes_upward() -> None:
    plan, (folder, child, leaf_removal, cleanup, noop) = _selection_plan()

    user_deselected = apply_selection_mutation(
        plan,
        frozenset(),
        deselect=frozenset({folder.op_id, leaf_removal.op_id}),
    )
    deselected = derive_execution_selection(
        plan,
        user_deselected=user_deselected,
    )
    exclusions = {item.op_id: item for item in deselected.exclusions}

    assert user_deselected == frozenset({folder.op_id, leaf_removal.op_id})
    assert deselected.selection == frozenset({noop.op_id})
    assert exclusions[folder.op_id].outcome is Outcome.SKIPPED
    assert exclusions[folder.op_id].reason == ExclusionReason.USER_DESELECTED
    assert exclusions[leaf_removal.op_id].outcome is Outcome.SKIPPED
    assert exclusions[child.op_id].outcome is Outcome.DEFERRED
    assert exclusions[child.op_id].reason == ExclusionReason.BLOCKED_DEPENDENCY
    assert exclusions[cleanup.op_id].outcome is Outcome.DEFERRED
    assert deselected.destructive_operation_count == 0
    assert deselected.destructive_operation_counts.trash == 0
    assert deselected.destructive_operation_counts.delete == 0

    reselected = apply_selection_mutation(
        plan,
        user_deselected,
        reselect=frozenset({child.op_id}),
    )
    decision = derive_execution_selection(plan, user_deselected=reselected)

    assert reselected == frozenset({leaf_removal.op_id})
    assert child.op_id in decision.selection
    assert folder.op_id in decision.selection
    assert cleanup.op_id not in decision.selection


def test_m1_7_selection_facts_cover_every_destructive_kind() -> None:
    update = _operation(1, OperationKind.UPDATE, "update.bin")
    move_update = _operation(2, OperationKind.MOVE_UPDATE, "moved.bin")
    trash = _operation(3, OperationKind.TRASH, "trashed.bin")
    delete = _operation(4, OperationKind.DELETE, "deleted")
    harmless = tuple(
        _operation(index, kind, f"safe-{index}")
        for index, kind in enumerate(
            (
                OperationKind.COPY,
                OperationKind.MKDIR,
                OperationKind.MOVE,
                OperationKind.RECASE,
                OperationKind.NOOP,
            ),
            5,
        )
    )
    plan = _plan((update, move_update, trash, delete, *harmless))

    decision = derive_execution_selection(plan)

    assert decision.destructive_operation_count == 4
    assert decision.requires_destructive_confirmation
    assert decision.destructive_operation_counts.update == 1
    assert decision.destructive_operation_counts.move_update == 1
    assert decision.destructive_operation_counts.trash == 1
    assert decision.destructive_operation_counts.delete == 1
    assert (
        decision.destructive_operation_count
        == decision.destructive_operation_counts.total
    )
    assert decision.irreversible_operation_count == 1
    assert decision.required_bytes == "0"
    assert decision.irreversible_update_count == 0


def test_br_g_12_unknown_and_safety_excluded_mutations_are_refused() -> None:
    blocked = _operation(
        1,
        OperationKind.MKDIR,
        "blocked",
        blocked_reason=BlockedReason.UNSUPPORTED,
    )
    child = _operation(
        2,
        OperationKind.COPY,
        r"blocked\child.bin",
        dependencies=(blocked.op_id,),
    )
    plan = _plan((blocked, child))

    with pytest.raises(ValueError, match="unknown operation"):
        apply_selection_mutation(
            plan,
            frozenset(),
            deselect=frozenset({OpId("f" * 32)}),
        )
    with pytest.raises(ValueError, match="safety-excluded"):
        apply_selection_mutation(
            plan,
            frozenset(),
            reselect=frozenset({child.op_id}),
        )

    decision = derive_execution_selection(plan)
    assert child.op_id not in decision.selection


def test_br_g_11_all_noop_uses_selected_kinds_not_skipped_outcomes() -> None:
    noop = ItemOutcome(
        "noop",
        OperationKind.NOOP.value,
        "same.bin",
        Outcome.SKIPPED,
        reason="noop",
    )
    user_copy = ItemOutcome(
        "copy",
        OperationKind.COPY.value,
        "copy.bin",
        Outcome.SKIPPED,
        reason=ExclusionReason.USER_DESELECTED.value,
    )

    mixed = operation_result_view(
        OperationResult(SessionState.COMPLETED, items=(noop, user_copy))
    )
    empty = operation_result_view(
        OperationResult(SessionState.COMPLETED, items=(user_copy,))
    )

    assert mixed.headline == "all-noop"
    assert empty.headline == "success"
    assert SELECTION_EXCLUSION_REASONS == frozenset(
        {
            "blocked-correspondence",
            "blocked-dependency",
            "incomplete-scan",
            "user-deselected",
            "unsupported",
            "case_mismatch",
            "case_collision",
            "type_collision",
            "destination_collision",
            "blocked_dependency",
        }
    )


def test_br_g_11_empty_effective_selection_is_refused_before_preflight() -> None:
    operation = _operation(1, OperationKind.COPY, "copy.bin")
    plan = _plan((operation,))
    user_deselected = frozenset({operation.op_id})
    selection = derive_execution_selection(
        plan,
        user_deselected=user_deselected,
    ).selection
    xset = ExecutionSet(
        plan=plan,
        selection=selection,
        run_id=validated_run_id("a" * 32),
        commitment=Commitment(
            plan.fingerprint,
            selection_digest(selection),
            datetime(2026, 7, 30, tzinfo=timezone.utc),
        ),
        user_deselected=user_deselected,
    )
    preflight_calls: list[object] = []

    result = run_execution(
        xset,
        RunContext(lambda body: None, lambda: None),
        SimpleNamespace(
            save_execution_details=lambda details: None,
            observer=lambda *args: preflight_calls.append(args),
        ),
    )

    assert result.status is SessionState.REFUSED
    assert result.disposition is Disposition.UNRUN
    assert preflight_calls == []


def _digest(plan: Plan, request: SelectionRequest) -> bytes:
    return derive_execution_selection(
        plan, user_deselected=resolve_selection_request(plan, request)
    ).selection_digest


def test_m2_b12d_spellings_of_one_selection_give_one_digest() -> None:
    plan, (folder, child, leaf_removal, cleanup, noop) = _selection_plan()
    by_ids = SelectionRequest(select_ids=frozenset({str(child.op_id), str(noop.op_id)}))

    # Selecting a copy brings the folder it needs, as the desktop's reselect does.
    selected = derive_execution_selection(
        plan, user_deselected=resolve_selection_request(plan, by_ids)
    ).selection
    assert selected == frozenset({folder.op_id, child.op_id, noop.op_id})
    spellings = (
        SelectionRequest(
            select_ids=frozenset({str(noop.op_id), str(folder.op_id), str(child.op_id)})
        ),
        SelectionRequest(select_kinds=frozenset({"copy", "noop"})),
        SelectionRequest(select_paths=frozenset({"FOLDER", "same.bin"})),
        SelectionRequest(exclude_kinds=frozenset({"trash"})),
        SelectionRequest(exclude_paths=frozenset({"old"})),
    )
    assert {_digest(plan, spelling) for spelling in spellings} == {_digest(plan, by_ids)}
    assert _digest(plan, SelectionRequest()) == derive_execution_selection(plan).selection_digest


def test_m2_b12d_exclusion_defers_dependants_and_wins_over_selection() -> None:
    plan, (folder, child, leaf_removal, cleanup, noop) = _selection_plan()

    decision = derive_execution_selection(
        plan,
        user_deselected=resolve_selection_request(
            plan,
            SelectionRequest(
                select_paths=frozenset({"folder"}),
                exclude_ids=frozenset({str(folder.op_id)}),
            ),
        ),
    )
    exclusions = {item.op_id: item for item in decision.exclusions}

    assert decision.selection == frozenset()
    assert exclusions[folder.op_id].reason == ExclusionReason.USER_DESELECTED
    assert exclusions[child.op_id].reason == ExclusionReason.BLOCKED_DEPENDENCY
    # A path selects by target at or under it, never a sibling sharing its prefix.
    assert resolve_selection_request(
        plan, SelectionRequest(select_paths=frozenset({"fold"}))
    ) == frozenset({folder.op_id, child.op_id, leaf_removal.op_id, cleanup.op_id, noop.op_id})


def test_m2_b12d_named_ids_the_plan_cannot_toggle_are_refused() -> None:
    blocked = _operation(1, OperationKind.MKDIR, "blocked", blocked_reason=BlockedReason.UNSUPPORTED)
    child = _operation(2, OperationKind.COPY, r"blocked\child.bin", dependencies=(blocked.op_id,))
    free = _operation(3, OperationKind.COPY, "free.bin")
    plan = _plan((blocked, child, free))

    with pytest.raises(SelectionRequestError) as refused:
        resolve_selection_request(
            plan,
            SelectionRequest(
                select_ids=frozenset({str(child.op_id), "f" * 32}),
                exclude_ids=frozenset({str(blocked.op_id)}),
            ),
        )

    assert refused.value.unknown == ("f" * 32,)
    assert [(item.op_id, item.outcome, item.reason) for item in refused.value.excluded] == [
        (blocked.op_id, Outcome.BLOCKED, "unsupported"),
        (child.op_id, Outcome.DEFERRED, ExclusionReason.BLOCKED_CORRESPONDENCE.value),
    ]
    # Broad filters toggle only what the plan leaves selectable.
    assert resolve_selection_request(
        plan, SelectionRequest(exclude_kinds=frozenset({"copy", "mkdir"}))
    ) == frozenset({free.op_id})


@pytest.mark.parametrize(
    "fields",
    (
        {"select_kinds": frozenset({"rename"})},
        {"exclude_paths": frozenset({r"C:\outside"})},
        {"select_paths": frozenset({r"..\up"})},
        {"select_paths": frozenset({""})},
    ),
)
def test_m2_b12d_a_request_no_plan_can_hold_is_refused_on_construction(fields) -> None:
    with pytest.raises(ValueError):
        SelectionRequest(**fields)
