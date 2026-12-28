"""Workflow-owned classification of durable execution evidence."""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Iterable, Mapping, Set
from pathlib import Path

from namisync.core.evidence import ContentEvidence, Outcome, Provenance
from namisync.core.events import ItemOutcome
from namisync.core.execution import ExecutionReason
from namisync.core.integrity import (
    INTEGRITY_CANDIDATE_ROW_LIMIT, IntegrityCandidateLimitError,
    IntegrityCandidateLimitExceeded, IntegrityOutcome,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import COPY_LIKE_KINDS, OperationKind, Plan, PlanOperation
from namisync.core.session import Disposition, OperationResult, SessionState
from namisync.db.repositories import (
    EXECUTION_EVIDENCE_SUBJECT_LIMIT,
    ExecutionEvidenceKey,
    ExecutionEvidenceReceiptFact,
    ExecutionEvidenceSnapshot,
    ExecutionEvidenceSubjectLimitError,
    InventorySnapshot,
    LedgerRepository,
)

from .models import (
    ExecutionDetails,
    ExecutionRefusalView,
    ExecutionEvidenceResult,
    ExecutionEvidenceState,
    ExecutionEvidenceSubject,
    ExecutionEvidenceWindow,
    RetainedExecutionBinding,
    RetainedExecutionItemWindow,
    RetainedExecutionSummary,
    RetainedIntegrityItemWindow,
)


RETAINED_EXECUTION_READ_LIMIT = 256


class RetainedExecutionReadLimitError(ValueError):
    """A retained execution item request exceeded its hard population bound."""


@dataclass(slots=True)
class RetainedExecutionReview:
    binding: RetainedExecutionBinding
    result: OperationResult
    summary: RetainedExecutionSummary
    operation_items: dict[str, ItemOutcome]
    integrity_items: dict[str, IntegrityOutcome]
    target_owner_unique: dict[str, bool]
    applicable_operations: tuple[PlanOperation, ...]


def build_retained_execution_review(
    binding: RetainedExecutionBinding,
    result: OperationResult,
    plan: Plan,
    selection: frozenset[str],
    *,
    details: ExecutionDetails | None = None,
) -> RetainedExecutionReview:
    """Validate and index one exact task-bound terminal execution result."""

    if type(binding) is not RetainedExecutionBinding:
        raise TypeError("retained execution binding has the wrong type")
    if type(result) is not OperationResult:
        raise TypeError("retained execution result must be an exact OperationResult")
    if type(plan) is not Plan:
        raise TypeError("retained execution plan must be an exact Plan")
    if type(selection) is not frozenset:
        raise TypeError("retained execution selection must be an exact frozenset")
    members = {str(operation.op_id): operation for operation in plan.operations}
    selected = {str(operation_id) for operation_id in selection}
    if not selected <= members.keys():
        raise ValueError("retained execution selection is outside its Plan")
    operations: dict[str, ItemOutcome] = {}
    integrity: dict[str, IntegrityOutcome] = {}
    for item in result.items:
        item_id = item.item_id
        if item_id not in members:
            raise ValueError("retained execution item is outside its Plan")
        if type(item) is ItemOutcome:
            operation = members[item_id]
            if item.kind is not operation.kind or item.path != operation.target_rel_path:
                raise ValueError("retained operation item changed its Plan identity")
            if item_id in operations:
                raise ValueError("retained execution operation identity is duplicated")
            operations[item_id] = item
        elif type(item) is IntegrityOutcome:
            if item_id not in selected:
                raise ValueError("retained integrity item is outside the selection")
            operation = members[item_id]
            if item.phase != "verify" or item.path != operation.target_rel_path:
                raise ValueError("retained integrity item changed its Plan identity")
            if item_id in integrity:
                raise ValueError("retained integrity identity is duplicated")
            integrity[item_id] = item
        else:
            raise TypeError("retained execution item type is unsupported")
    failed = tuple(
        item for item in operations.values() if item.outcome is Outcome.FAILED
    )
    applicable_operations = tuple(operation for operation in plan.operations
        if str(operation.op_id) in selected and operation.kind in COPY_LIKE_KINDS)
    return RetainedExecutionReview(
        binding,
        result,
        RetainedExecutionSummary.from_result(
            binding,
            result,
            failed_operation_count=len(failed),
            disk_capacity_failure_count=sum(
                item.reason == ExecutionReason.DISK_CAPACITY.value for item in failed
            ),
            trash_location=str(
                Path(plan.target_root.path) / ".synctrash" / binding.run_id
            ),
            has_successful_copied_files=any(
                (item := operations.get(str(operation.op_id))) is not None
                and item.outcome is Outcome.SUCCEEDED
                for operation in applicable_operations
            ),
            refusal=(
                ExecutionRefusalView.from_details(details or ExecutionDetails(binding.run_id))
                if result.status is SessionState.REFUSED
                and result.disposition is Disposition.UNRUN
                else None
            ),
        ),
        operations,
        integrity,
        _target_ownership(plan, selected),
        applicable_operations,
    )


def successful_copied_paths(review: RetainedExecutionReview) -> tuple[str, ...]:
    """Derive ordinary current-state scope from successful copy-like outcomes."""
    return copied_path_scope(
        operation.target_rel_path
        for operation in review.applicable_operations
        if (item := review.operation_items.get(str(operation.op_id))) is not None
        and item.outcome is Outcome.SUCCEEDED
    )


def is_successful_copy(item: object) -> bool:
    """Whether a result item is a successful copy, update or move-update."""
    return (
        type(item) is ItemOutcome
        and item.kind in COPY_LIKE_KINDS
        and item.outcome is Outcome.SUCCEEDED
    )


def copied_path_scope(paths: Iterable[str]) -> tuple[str, ...]:
    """One path per target key, in key order, within the integrity row bound."""
    by_key: dict[str, str] = {}
    for path in paths:
        by_key.setdefault(normalize_relative_path(path), path)
        if len(by_key) > INTEGRITY_CANDIDATE_ROW_LIMIT:
            raise IntegrityCandidateLimitError(IntegrityCandidateLimitExceeded.rows())
    return tuple(by_key[key] for key in sorted(by_key))


@dataclass(frozen=True, slots=True, init=False)
class CopiedSubjectScope:
    """Frozen copied-file membership and admission of its observed row identity."""

    path_keys: frozenset[str]

    def __init__(self, paths: tuple[str, ...]) -> None:
        object.__setattr__(self, "path_keys", frozenset(
            normalize_relative_path(path) for path in paths))

    def admit(
        self, path: str, row_id: str,
        path_rows: Mapping[str, str], row_paths: Mapping[str, str],
    ) -> str | None:
        """Classify without binding: callers commit only after accepting the fact."""
        key = normalize_relative_path(path)
        if (key not in self.path_keys
                or path_rows.get(key, row_id) != row_id
                or row_paths.get(row_id, key) != key):
            return None
        return key


def read_retained_operation_items(
    review: RetainedExecutionReview,
    operation_ids: tuple[str, ...],
) -> RetainedExecutionItemWindow:
    admit_execution_ids(operation_ids)
    return RetainedExecutionItemWindow(
        review.binding.task_id,
        review.binding.run_id,
        tuple(
            item
            for operation_id in operation_ids
            if (item := review.operation_items.get(operation_id)) is not None
        ),
    )


def read_retained_integrity_items(
    review: RetainedExecutionReview,
    operation_ids: tuple[str, ...],
) -> RetainedIntegrityItemWindow:
    admit_execution_ids(operation_ids)
    return RetainedIntegrityItemWindow(
        review.binding.task_id,
        review.binding.run_id,
        tuple(
            item
            for operation_id in operation_ids
            if (item := review.integrity_items.get(operation_id)) is not None
        ),
    )


def retained_evidence_subjects(
    review: RetainedExecutionReview,
    operation_ids: tuple[str, ...],
) -> tuple[ExecutionEvidenceSubject, ...]:
    window = read_retained_operation_items(review, operation_ids)
    return tuple(
        ExecutionEvidenceSubject(
            item,
            review.target_owner_unique.get(item.item_id, False),
        )
        for item in window.items
    )


def admit_execution_ids(operation_ids: tuple[str, ...]) -> None:
    if type(operation_ids) is not tuple:
        raise TypeError("execution operation ids must be an exact tuple")
    if len(operation_ids) > RETAINED_EXECUTION_READ_LIMIT:
        raise RetainedExecutionReadLimitError(
            "execution read exceeds 256 operation identities"
        )
    if any(type(operation_id) is not str or not operation_id for operation_id in operation_ids):
        raise ValueError("execution operation identity is invalid")


def _target_ownership(plan: Plan, selected: Set[str]) -> dict[str, bool]:
    # Plan ids are unique. Count each operation once per key, including
    # moves whose source and destination share one normalized spelling.
    touches: dict[str, int] = {}
    for operation in plan.operations:
        operation_id = str(operation.op_id)
        if operation_id not in selected:
            continue
        keys = {normalize_relative_path(operation.target_rel_path)}
        if (
            operation.kind in {OperationKind.MOVE, OperationKind.MOVE_UPDATE}
            and operation.prior_target_rel_path is not None
        ):
            keys.add(normalize_relative_path(operation.prior_target_rel_path))
        for key in keys:
            touches[key] = touches.get(key, 0) + 1
    return {
        operation_id: touches[normalize_relative_path(operation.target_rel_path)] == 1
        for operation_id, operation in (
            (str(operation.op_id), operation) for operation in plan.operations
        )
        if operation_id in selected
    }


def live_copy_operations(plan: Plan, selected: frozenset[str]) -> dict[str, PlanOperation]:
    """Index only copies with one owner across the complete frozen selection."""
    owners = _target_ownership(plan, selected)
    return {op.op_id: op for op in plan.operations
            if op.kind in COPY_LIKE_KINDS and owners.get(op.op_id)}


@dataclass(frozen=True, slots=True)
class _EvidenceTarget:
    operation_id: str
    kind: OperationKind
    target_key: str | None
    unique: bool


def read_live_copy_evidence(
    repository: LedgerRepository, run_token: str, operations: tuple[PlanOperation, ...],
) -> ExecutionEvidenceWindow:
    # Until release the matching committed receipt is the only success witness.
    # An absent receipt can still be pending, so publish only coherent content.
    targets = tuple(_EvidenceTarget(op.op_id, op.kind, normalize_relative_path(op.target_rel_path), True)
                    for op in operations)
    results = _read_targets(repository, run_token, targets)
    return ExecutionEvidenceWindow(run_token, tuple(value for value in results if value.content is not None))


def read_execution_evidence(
    repository: LedgerRepository,
    run_token: str,
    subjects: tuple[ExecutionEvidenceSubject, ...],
) -> ExecutionEvidenceWindow:
    """Classify one bounded window without inferring complete-run ownership."""

    admit_execution_evidence_subjects(run_token, subjects)
    targets = tuple(_EvidenceTarget(
        subject.item.item_id, subject.item.kind,
        normalize_relative_path(subject.item.path) if is_successful_copy(subject.item) else None,
        subject.target_owner_unique,
    ) for subject in subjects)
    return ExecutionEvidenceWindow(run_token, _read_targets(repository, run_token, targets))


def _read_targets(
    repository: LedgerRepository, run_token: str, targets: tuple[_EvidenceTarget, ...],
) -> tuple[ExecutionEvidenceResult, ...]:
    snapshot = repository.read_execution_evidence(
        run_token,
        tuple(
            ExecutionEvidenceKey(target.operation_id, target.target_key)
            for target in targets if target.target_key is not None
        ),
    )
    receipts = {receipt.operation_token: receipt for receipt in snapshot.receipts}
    inventory = {row.rel_path_key: row for row in snapshot.inventory}
    results: list[ExecutionEvidenceResult] = []
    for target in targets:
        if target.target_key is None:
            results.append(_result(target.operation_id, ExecutionEvidenceState.NOT_APPLICABLE))
            continue
        receipt = receipts.get(target.operation_id)
        if not _is_matching_receipt(receipt, target.kind, target.target_key):
            results.append(_result(target.operation_id, ExecutionEvidenceState.UNRECORDED))
            continue
        state, content = _coherent_state(
            snapshot, run_token, target.unique, inventory.get(target.target_key)
        )
        results.append(ExecutionEvidenceResult(target.operation_id, state, content))
    return tuple(results)


def admit_execution_evidence_subjects(
    run_token: str,
    subjects: tuple[ExecutionEvidenceSubject, ...],
) -> None:
    """Enforce the raw public wall before normalization or reader acquisition."""

    if type(run_token) is not str or not run_token:
        raise ValueError("execution evidence run token is required")
    if type(subjects) is not tuple:
        raise TypeError("execution evidence subjects must be an exact tuple")
    if len(subjects) > EXECUTION_EVIDENCE_SUBJECT_LIMIT:
        raise ExecutionEvidenceSubjectLimitError()
    if any(type(subject) is not ExecutionEvidenceSubject for subject in subjects):
        raise TypeError("execution evidence subject has the wrong type")


def _coherent_state(
    snapshot: ExecutionEvidenceSnapshot,
    expected_run_token: str,
    target_owner_unique: bool,
    row: InventorySnapshot | None,
) -> tuple[ExecutionEvidenceState, ContentEvidence | None]:
    run = snapshot.run
    if (
        run is None
        or run.run_token != expected_run_token
        or run.activity_kind != "sync"
        or run.target_location_id is None
        or not target_owner_unique
        or row is None
        or row.location_id != run.target_location_id
        or row.presence.value != "present"
        or row.scope_token != run.run_token
        or row.invalidation is not None
        or row.observed is None
        or row.attestation is None
        or row.observed != row.attestation.subject
        or row.attestation.content.algorithm != "xxh3_128"
    ):
        return ExecutionEvidenceState.SUPERSEDED, None
    content = row.attestation.content
    if (
        content.provenance is Provenance.COPY_ATTESTED
        and row.last_verified_at is None
    ):
        return ExecutionEvidenceState.RECORDED_COPY, content
    if (
        content.provenance in {Provenance.READBACK_ATTESTED, Provenance.VERIFY_ATTESTED}
        and row.last_verified_at is not None
    ):
        return ExecutionEvidenceState.ALREADY_VERIFIED, content
    return ExecutionEvidenceState.SUPERSEDED, None


def _is_matching_receipt(
    receipt: ExecutionEvidenceReceiptFact | None,
    kind: OperationKind,
    target_key: str,
) -> bool:
    return (
        receipt is not None
        and receipt.kind == kind.value
        and receipt.target_path_key == target_key
        and receipt.outcome == Outcome.SUCCEEDED.value
    )


def _result(
    operation_id: str, state: ExecutionEvidenceState
) -> ExecutionEvidenceResult:
    return ExecutionEvidenceResult(operation_id, state)
