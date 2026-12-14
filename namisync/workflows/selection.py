"""Deterministic safe-subset selection for reviewed sync plans."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Mapping

from namisync.core.evidence import Outcome
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import (
    BlockedReason,
    OpId,
    OperationKind,
    Plan,
    PlanOperation,
    calculate_required_bytes,
    quarantined_operation_ids,
    re_fullmatch_op_id,
    selection_digest,
)
from namisync.core.scalars import scalar_64_to_text


class ExclusionReason(StrEnum):
    """Why an otherwise nonblocked plan operation was not selected."""

    BLOCKED_CORRESPONDENCE = "blocked-correspondence"
    BLOCKED_DEPENDENCY = "blocked-dependency"
    INCOMPLETE_SCAN = "incomplete-scan"
    USER_DESELECTED = "user-deselected"


SELECTION_EXCLUSION_REASONS = frozenset(
    reason.value for reason in (*ExclusionReason, *BlockedReason)
)


@dataclass(frozen=True, slots=True)
class OperationExclusion:
    op_id: OpId
    outcome: Outcome
    reason: str
    detail: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DestructiveOperationCounts:
    update: int
    move_update: int
    trash: int
    delete: int

    def __post_init__(self) -> None:
        if any(
            type(value) is not int or value < 0
            for value in (self.update, self.move_update, self.trash, self.delete)
        ):
            raise ValueError("destructive operation counts must be nonnegative ints")

    @property
    def total(self) -> int:
        return self.update + self.move_update + self.trash + self.delete


_SELECTION_AUTHORITY = object()


@dataclass(frozen=True, slots=True, init=False)
class ExecutionSelection:
    selection: frozenset[OpId]
    selection_digest: bytes
    exclusions: tuple[OperationExclusion, ...]
    destructive_operation_counts: DestructiveOperationCounts
    irreversible_update_count: int
    required_bytes: str
    _plan: Plan = field(repr=False, compare=False)
    _user_deselected: frozenset[OpId] = field(repr=False, compare=False)

    def __init__(
        self,
        selection: frozenset[OpId],
        selection_digest: bytes,
        exclusions: tuple[OperationExclusion, ...],
        destructive_operation_counts: DestructiveOperationCounts,
        irreversible_update_count: int,
        required_bytes: str,
        *,
        _authority: object,
        _plan: Plan,
        _user_deselected: frozenset[OpId],
    ) -> None:
        if _authority is not _SELECTION_AUTHORITY:
            raise TypeError("execution selection is workflow-derived authority")
        object.__setattr__(self, "selection", selection)
        object.__setattr__(self, "selection_digest", selection_digest)
        object.__setattr__(self, "exclusions", exclusions)
        object.__setattr__(
            self, "destructive_operation_counts", destructive_operation_counts
        )
        object.__setattr__(self, "irreversible_update_count", irreversible_update_count)
        object.__setattr__(self, "required_bytes", required_bytes)
        object.__setattr__(self, "_plan", _plan)
        object.__setattr__(self, "_user_deselected", _user_deselected)

    @property
    def destructive_operation_count(self) -> int:
        return self.destructive_operation_counts.total

    @property
    def irreversible_operation_count(self) -> int:
        return (
            self.irreversible_update_count
            + self.destructive_operation_counts.delete
        )

    @property
    def requires_destructive_confirmation(self) -> bool:
        return self.destructive_operation_count > 0


_INCOMPLETE_SCAN_UNSAFE = {
    OperationKind.MOVE,
    OperationKind.MOVE_UPDATE,
    OperationKind.TRASH,
    OperationKind.DELETE,
}

def derive_execution_selection(
    plan: Plan,
    *,
    user_deselected: frozenset[OpId] = frozenset(),
) -> ExecutionSelection:
    """Derive the safe effective selection from plan and direct user intent."""

    safety_exclusions = _derive_safety_exclusions(plan)
    _validate_user_deselected(plan, user_deselected, safety_exclusions)
    exclusions = dict(safety_exclusions)
    for operation in plan.operations:
        if operation.op_id not in user_deselected:
            continue
        exclusions[operation.op_id] = OperationExclusion(
            operation.op_id,
            Outcome.SKIPPED,
            ExclusionReason.USER_DESELECTED.value,
        )

    _close_exclusions_over_dependencies(plan, exclusions)
    selected_operations = tuple(
        operation
        for operation in plan.operations
        if operation.op_id not in exclusions
    )
    selection = frozenset(operation.op_id for operation in selected_operations)
    update_count = 0
    move_update_count = 0
    trash_count = 0
    delete_count = 0
    for operation in selected_operations:
        if operation.kind is OperationKind.UPDATE:
            update_count += 1
        elif operation.kind is OperationKind.MOVE_UPDATE:
            move_update_count += 1
        elif operation.kind is OperationKind.TRASH:
            trash_count += 1
        elif operation.kind is OperationKind.DELETE:
            delete_count += 1
    return ExecutionSelection(
        selection,
        selection_digest(selection),
        tuple(
            exclusions[operation.op_id]
            for operation in plan.operations
            if operation.op_id in exclusions
        ),
        DestructiveOperationCounts(
            update_count,
            move_update_count,
            trash_count,
            delete_count,
        ),
        0 if plan.trash_on_update else update_count,
        scalar_64_to_text(
            calculate_required_bytes(
                selected_operations,
                target_profile=plan.target_profile,
                trash_on_update=plan.trash_on_update,
            ),
            "execution selection required_bytes",
        ),
        _authority=_SELECTION_AUTHORITY,
        _plan=plan,
        _user_deselected=user_deselected,
    )


def require_derived_execution_selection(
    value: object,
    *,
    plan: Plan,
    user_deselected: frozenset[OpId],
) -> ExecutionSelection:
    """Require selection authority for these exact immutable reviewed inputs."""

    if type(value) is not ExecutionSelection:
        raise TypeError("execution selection must be workflow-derived authority")
    if value._plan is not plan:
        raise ValueError("execution selection belongs to a different plan")
    if value._user_deselected is not user_deselected:
        raise ValueError("execution selection belongs to different user intent")
    return value


def apply_selection_mutation(
    plan: Plan,
    user_deselected: frozenset[OpId],
    *,
    deselect: frozenset[OpId] = frozenset(),
    reselect: frozenset[OpId] = frozenset(),
) -> frozenset[OpId]:
    """Apply one direct-user batch, closing reselection over dependencies."""

    safety_exclusions = _derive_safety_exclusions(plan)
    _validate_user_deselected(plan, user_deselected, safety_exclusions)
    if deselect & reselect:
        raise ValueError("one selection mutation cannot both deselect and reselect an id")
    _validate_mutation_ids(plan, deselect | reselect, safety_exclusions)

    updated = set(user_deselected)
    updated.update(deselect)
    pending = list(reselect)
    visited: set[OpId] = set()
    operations = {operation.op_id: operation for operation in plan.operations}
    while pending:
        op_id = pending.pop()
        if op_id in visited:
            continue
        visited.add(op_id)
        updated.discard(op_id)
        pending.extend(operations[op_id].dependencies)
    return frozenset(updated)


SELECTION_KINDS = tuple(kind.value for kind in OperationKind)


def is_operation_id(value: object) -> bool:
    """Whether ``value`` is spelled as an operation id (32 lowercase hex digits)."""

    return type(value) is str and re_fullmatch_op_id(value)


@dataclass(frozen=True, slots=True)
class SelectionRequest:
    """One command's selection of a plan's operations, made without seeing the plan.

    Operations are named by id, by kind, or by a root-relative folder or file
    that their target is at or under, as the desktop's review tree places them.
    When anything is selected, the selection starts empty and those operations
    are selected, with their dependencies; otherwise it starts as the plan's
    default. Excluded operations are then deselected, and operations that
    depend on them are deferred. Only operations the plan does not already
    leave out are toggled, as in the desktop.
    """

    select_ids: frozenset[str] = frozenset()
    exclude_ids: frozenset[str] = frozenset()
    select_kinds: frozenset[str] = frozenset()
    exclude_kinds: frozenset[str] = frozenset()
    select_paths: frozenset[str] = frozenset()
    exclude_paths: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        for name in (
            "select_ids", "exclude_ids", "select_kinds",
            "exclude_kinds", "select_paths", "exclude_paths",
        ):
            value = getattr(self, name)
            if type(value) is not frozenset or not all(type(item) is str for item in value):
                raise TypeError(f"{name} must be a frozenset of text")
        unknown_kinds = (self.select_kinds | self.exclude_kinds) - set(SELECTION_KINDS)
        if unknown_kinds:
            raise ValueError(f"unknown operation kind: {sorted(unknown_kinds)[0]}")
        # Raises PathValidationError, a ValueError, for a path no plan can hold.
        for path in self.select_paths | self.exclude_paths:
            normalize_relative_path(path)

    @property
    def selects(self) -> bool:
        return bool(self.select_ids or self.select_kinds or self.select_paths)

    @property
    def empty(self) -> bool:
        return not (
            self.selects
            or self.exclude_ids
            or self.exclude_kinds
            or self.exclude_paths
        )


class SelectionRequestError(ValueError):
    """A selection naming operations this plan cannot toggle; nothing was applied.

    ``unknown`` holds the named ids the plan does not have; ``excluded`` the
    plan's own exclusion of each named id it already leaves out (blocked or
    deferred), which a user can neither select nor exclude.
    """

    def __init__(
        self,
        unknown: tuple[str, ...],
        excluded: tuple[OperationExclusion, ...],
    ) -> None:
        super().__init__(
            "selection names operations this plan cannot toggle: "
            f"{len(unknown)} unknown, {len(excluded)} excluded"
        )
        self.unknown = unknown
        self.excluded = excluded


def resolve_selection_request(
    plan: Plan,
    request: SelectionRequest,
) -> frozenset[OpId]:
    """Return the user deselection that ``request`` makes on ``plan``.

    Built from ``apply_selection_mutation`` batches, so dependency closure is
    the desktop's. Every named id must be one of the plan's operations that
    its safety exclusions leave selectable, else ``SelectionRequestError``.
    """

    if type(request) is not SelectionRequest:
        raise TypeError("selection request has the wrong type")
    safety_exclusions = _derive_safety_exclusions(plan)
    named = request.select_ids | request.exclude_ids
    known = {str(operation.op_id) for operation in plan.operations}
    unknown = tuple(sorted(named - known))
    excluded = tuple(
        safety_exclusions[operation.op_id]
        for operation in plan.operations
        if operation.op_id in named and operation.op_id in safety_exclusions
    )
    if unknown or excluded:
        raise SelectionRequestError(unknown, excluded)
    selectable = tuple(
        operation
        for operation in plan.operations
        if operation.op_id not in safety_exclusions
    )

    deselected: frozenset[OpId] = frozenset()
    if request.selects:
        deselected = apply_selection_mutation(
            plan,
            deselected,
            deselect=frozenset(operation.op_id for operation in selectable),
        )
        deselected = apply_selection_mutation(
            plan,
            deselected,
            reselect=_named_operations(
                selectable,
                request.select_ids,
                request.select_kinds,
                request.select_paths,
            ),
        )
    return apply_selection_mutation(
        plan,
        deselected,
        deselect=_named_operations(
            selectable,
            request.exclude_ids,
            request.exclude_kinds,
            request.exclude_paths,
        ),
    )


def _named_operations(
    operations: tuple[PlanOperation, ...],
    ids: frozenset[str],
    kinds: frozenset[str],
    paths: frozenset[str],
) -> frozenset[OpId]:
    keys = tuple(normalize_relative_path(path) for path in paths)
    return frozenset(
        operation.op_id
        for operation in operations
        if operation.op_id in ids
        or operation.kind.value in kinds
        or (keys and _at_or_under(normalize_relative_path(operation.target_rel_path), keys))
    )


def _at_or_under(key: str, folders: tuple[str, ...]) -> bool:
    return any(key == folder or key.startswith(folder + "\\") for folder in folders)


def _derive_safety_exclusions(
    plan: Plan,
) -> dict[OpId, OperationExclusion]:
    exclusions: dict[OpId, OperationExclusion] = {}
    for operation in plan.operations:
        if not operation.blocked:
            continue
        exclusions[operation.op_id] = OperationExclusion(
            operation.op_id,
            Outcome.BLOCKED,
            operation.blocked_reason.value,
        )

    quarantined = (
        quarantined_operation_ids(plan.operations)
        if exclusions
        else frozenset()
    )
    for operation in plan.operations:
        if operation.op_id in quarantined:
            exclusions[operation.op_id] = OperationExclusion(
                operation.op_id,
                Outcome.DEFERRED,
                ExclusionReason.BLOCKED_CORRESPONDENCE.value,
            )

    incomplete_sides = tuple(
        side
        for side, complete in (
            ("source", plan.source_complete),
            ("target", plan.target_complete),
        )
        if not complete
    )
    if incomplete_sides:
        for operation in plan.operations:
            if (
                operation.op_id not in exclusions
                and operation.kind in _INCOMPLETE_SCAN_UNSAFE
            ):
                exclusions[operation.op_id] = OperationExclusion(
                    operation.op_id,
                    Outcome.DEFERRED,
                    ExclusionReason.INCOMPLETE_SCAN.value,
                    {"incomplete_sides": incomplete_sides},
                )

    _close_exclusions_over_dependencies(plan, exclusions)
    return exclusions


def _close_exclusions_over_dependencies(
    plan: Plan,
    exclusions: dict[OpId, OperationExclusion],
) -> None:
    changed = True
    while changed:
        changed = False
        for operation in plan.operations:
            if operation.op_id in exclusions:
                continue
            excluded_dependencies = tuple(
                dependency
                for dependency in operation.dependencies
                if dependency in exclusions
            )
            if not excluded_dependencies:
                continue
            dependency_exclusions = tuple(
                exclusions[dependency] for dependency in excluded_dependencies
            )
            reason = (
                ExclusionReason.INCOMPLETE_SCAN
                if all(
                    item.reason == ExclusionReason.INCOMPLETE_SCAN
                    for item in dependency_exclusions
                )
                else ExclusionReason.BLOCKED_DEPENDENCY
            )
            exclusions[operation.op_id] = OperationExclusion(
                operation.op_id,
                Outcome.DEFERRED,
                reason.value,
                {
                    "excluded_dependencies": tuple(
                        str(dependency) for dependency in excluded_dependencies
                    )
                },
            )
            changed = True


def _validate_user_deselected(
    plan: Plan,
    user_deselected: frozenset[OpId],
    safety_exclusions: Mapping[OpId, OperationExclusion],
) -> None:
    if not isinstance(user_deselected, frozenset):
        raise TypeError("user_deselected must be a frozenset")
    known = {operation.op_id for operation in plan.operations}
    unknown = user_deselected - known
    if unknown:
        raise ValueError(
            f"user deselection contains unknown operation ids: {sorted(unknown)!r}"
        )
    unavailable = user_deselected & safety_exclusions.keys()
    if unavailable:
        raise ValueError(
            "user deselection contains safety-excluded operation ids: "
            f"{sorted(unavailable)!r}"
        )


def _validate_mutation_ids(
    plan: Plan,
    operation_ids: frozenset[OpId],
    safety_exclusions: Mapping[OpId, OperationExclusion],
) -> None:
    if not isinstance(operation_ids, frozenset):
        raise TypeError("selection mutation ids must be frozensets")
    known = {operation.op_id for operation in plan.operations}
    unknown = operation_ids - known
    if unknown:
        raise ValueError(
            f"selection mutation names an unknown operation: {sorted(unknown)!r}"
        )
    unavailable = operation_ids & safety_exclusions.keys()
    if unavailable:
        raise ValueError(
            "selection mutation names a safety-excluded operation: "
            f"{sorted(unavailable)!r}"
        )
