"""One-way conversion between admitted inputs and typed, bounded queue frames."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
from typing import Iterator

from namisync.core.execution import ExecutionSet
from namisync.core.integrity import IntegrityMode
from namisync.core.models import (
    CapabilityProfile, EntryKind, FileIdentity, FileStat, MetadataSnapshot, Root,
    VolumeEvidence, VolumeId,
)
from namisync.core.pathing import validate_relative_path
from namisync.core.planning import (
    Assignment, BlockedReason, DeletionPolicy, DestinationAssignment, FilterSet,
    OperationKind, OperationReason, Plan, PlanOperation, PreservationPolicy,
    SyncOptions, canonical_json_bytes, operation_projection, plan_fingerprint,
    plan_projection, policy_fingerprint,
)
from namisync.core.recovery import MAX_RECOVERY_FRAME, RecoveryTask
from namisync.core.review import MAX_PLAN_REVIEW_ROWS, PLAN_SOURCE_REFERENCE_BYTES, PlanReviewAdmission
from namisync.core.scalars import file_index_128_from_text, require_safe_int, require_utf16_path

from .inventory import IntegrityWorkflowRequest, LocationBinding, MAX_MOUNT_CANDIDATES
from .models import ExecuteContinuation, ExecutionCheckpoint, ExecutionRequest, PlanRequest
from .selection import ExecutionSelection, derive_execution_selection
from .views import setup_options_view


@dataclass(frozen=True, slots=True)
class CommittedPlan:
    """Only admitted input survives. There is no scan or review verdict."""

    request: PlanRequest
    plan: Plan
    decision: ExecutionSelection
    user_deselected: frozenset[str]


def _bindings(binding: LocationBinding) -> Iterator[bytes]:
    yield canonical_json_bytes(asdict(binding) | {
        "expected_mounts": len(binding.expected_mounts),
    })
    for mount in binding.expected_mounts:
        yield canonical_json_bytes(mount)


def encode_input(checkpoint: object, request: PlanRequest | None) -> Iterator[bytes]:
    """Each frame holds one bounded subject. Dependencies are fixed-width id blocks."""
    yield b"NamiSync/queue/1"
    if isinstance(checkpoint, IntegrityWorkflowRequest):
        if not checkpoint.selected_paths or checkpoint.stale_before is not None:
            raise ValueError("desktop integrity requires the admitted selected paths")
        yield from _bindings(checkpoint.binding)
        yield canonical_json_bytes(len(checkpoint.selected_paths))
        for path in checkpoint.selected_paths:
            yield canonical_json_bytes(path)
        return
    if not isinstance(checkpoint, ExecutionCheckpoint) or request is None:
        raise ValueError("missing committed execution")
    for binding in (request.source_binding, request.target_binding):
        yield from _bindings(binding)
    execution = checkpoint.materialize().execution_set
    plan = execution.plan
    header = plan_projection(replace(plan, operations=(), assignment=replace(plan.assignment, items=())))
    header["operations"] = len(plan.operations)
    header["assignment"]["items"] = len(plan.assignment.items)
    header["propagate_source_casing"] = request.options.propagate_source_casing
    yield canonical_json_bytes(header)
    for item in plan.assignment.items:
        yield canonical_json_bytes(asdict(item))
    for operation in plan.operations:
        row = operation_projection(operation)
        row["dependencies"] = len(operation.dependencies)
        row["excluded"] = operation.op_id in execution.user_deselected
        yield canonical_json_bytes(row)
        for start in range(0, len(operation.dependencies), _IDS_PER_FRAME):
            yield "".join(operation.dependencies[start:start + _IDS_PER_FRAME]).encode("ascii")


_IDS_PER_FRAME = MAX_RECOVERY_FRAME // 32


def _count(value, maximum=MAX_PLAN_REVIEW_ROWS):
    if require_safe_int(value, "saved population") > maximum:
        raise ValueError("saved population exceeds limit")
    return value


def _read(frames):
    raw = next(frames)
    if len(raw) > MAX_RECOVERY_FRAME:
        raise ValueError("oversized saved frame")
    value = json.loads(raw.decode())
    if canonical_json_bytes(value) != raw:
        raise ValueError("invalid saved frame")
    return value


def _binding(frames, folder):
    row = _read(frames)
    row["volume_id"] = VolumeId(**row["volume_id"])
    count = _count(row["expected_mounts"], MAX_MOUNT_CANDIDATES)
    row["expected_mounts"] = tuple(
        require_utf16_path(_read(frames), "expected volume mount") for _ in range(count)
    )
    value = LocationBinding(**row)
    if value.volume_id != folder.volume_id or value.volume_relative_path != folder.relative_path:
        raise ValueError("saved binding changed")
    return value


def _stat(row):
    if row is None:
        return None
    row["kind"] = EntryKind(row["kind"])
    identity = row["file_identity"]
    if identity is not None:
        identity["file_index"] = file_index_128_from_text(identity["file_index"])
        row["file_identity"] = FileIdentity(**identity)
    row["metadata"] = MetadataSnapshot(**row["metadata"])
    return FileStat(**row)


def _operations(frames, count, excluded, admission):
    for index in range(count):
        row = _read(frames)
        row["kind"] = OperationKind(row["kind"])
        row["reason"] = OperationReason(row["reason"])
        if row["blocked_reason"] is not None:
            row["blocked_reason"] = BlockedReason(row["blocked_reason"])
        if row["metadata"] is not None:
            row["metadata"] = MetadataSnapshot(**row["metadata"])
        for key in ("source_expected", "target_expected", "prior_target_expected", "intended"):
            row[key] = _stat(row[key])
        remaining = _count(row["dependencies"], index)
        admission.admit(domain_bytes=remaining * PLAN_SOURCE_REFERENCE_BYTES)
        dependencies = []
        while remaining:
            size = min(remaining, _IDS_PER_FRAME)
            block = next(frames)
            if len(block) != 32 * size:
                raise ValueError("invalid dependency block")
            dependencies.extend(block[i:i + 32].decode("ascii") for i in range(0, len(block), 32))
            remaining -= size
        row["dependencies"] = tuple(dependencies)
        if type(row["excluded"]) is not bool:
            raise ValueError("invalid exclusion")
        if row.pop("excluded"):
            excluded.add(row["op_id"])
        yield PlanOperation(**row)


def _execution(frames, task, options):
    source, target = (_binding(frames, folder) for folder in task.folders)
    row = _read(frames)
    propagate = row.pop("propagate_source_casing")
    for side in ("source", "target"):
        for suffix, factory in (
            ("root", Root), ("profile", CapabilityProfile), ("volume_id", VolumeId),
            ("volume_evidence", VolumeEvidence),
        ):
            key = f"{side}_{suffix}"
            if row[key] is not None:
                row[key] = factory(**row[key])
        if type(row[f"{side}_complete"]) is not bool:
            raise ValueError("invalid saved scan coverage")
    row["preservation"] = PreservationPolicy(**row["preservation"])
    row["filter_snapshot"] = FilterSet(tuple(row["filter_snapshot"]["patterns"]))
    row["deletion_policy"] = DeletionPolicy(row["deletion_policy"])
    _count(len(row["required_volumes"]), 2)
    row["required_volumes"] = frozenset(VolumeId(**v) for v in row["required_volumes"])
    count = _count(row["operations"])
    assignment = row["assignment"]
    size = _count(assignment["items"])
    admission = PlanReviewAdmission()
    admission.admit(domain_rows=count,
                    domain_bytes=(count + size + len(row["required_volumes"])) * PLAN_SOURCE_REFERENCE_BYTES)
    assignment["items"] = tuple(DestinationAssignment(**_read(frames)) for _ in range(size))
    row["assignment"] = Assignment(**assignment)
    excluded = set()
    row["operations"] = tuple(_operations(frames, count, excluded, admission))
    plan = Plan(**row)
    sync = SyncOptions(plan.deletion_policy, plan.preservation, plan.filter_snapshot,
                       trash_on_update=plan.trash_on_update, propagate_source_casing=propagate)
    saved = task.execution
    commitment = saved.commitment
    if (plan.source_root.path != task.queue.source or plan.target_root.path != task.queue.target
            or plan.source_volume_id != source.volume_id or plan.target_volume_id != target.volume_id
            or plan.required_volumes != {source.volume_id, target.volume_id}
            or setup_options_view(sync, verify_after_execute=saved.verify_after_execute) != options
            or policy_fingerprint(sync) != plan.policy_fingerprint
            or plan.fingerprint != commitment.plan_fingerprint or plan_fingerprint(plan) != plan.fingerprint):
        raise ValueError("saved plan changed")
    intent = frozenset(excluded)
    decision = derive_execution_selection(plan, user_deselected=intent)
    if not decision.selection or decision.selection_digest != commitment.selection_digest:
        raise ValueError("saved selection changed")
    execution = ExecutionSet(plan, decision.selection, task.request_id,
                             commitment=commitment, user_deselected=intent)
    request = PlanRequest(saved.plan_request_id, task.queue.source, task.queue.target,
                          sync, source, target, saved.verify_after_execute, commitment.ledger_instance_id)
    checkpoint = ExecutionCheckpoint(ExecutionRequest(ExecuteContinuation(execution, saved.verify_after_execute)))
    return checkpoint, CommittedPlan(request, plan, decision, intent)


def decode_input(frames: Iterator[bytes], task: RecoveryTask, options):
    if next(frames) != b"NamiSync/queue/1":
        raise ValueError("unsupported saved input")
    if task.execution is not None:
        result = _execution(frames, task, options)
    else:
        binding = _binding(frames, task.folders[-1])
        count = _count(_read(frames))
        if not count or binding.location_id != task.queue.location_id:
            raise ValueError("invalid saved integrity scope")
        selected = tuple(validate_relative_path(_read(frames)) for _ in range(count))
        request = IntegrityWorkflowRequest(task.request_id, binding, IntegrityMode(task.kind),
                                           selected, ledger_instance_id=task.ledger_instance_id)
        if request.selected_paths != selected:
            raise ValueError("saved integrity scope changed")
        result = request, None
    # Exhaust the stream to check both exact length and the store's admission checksum.
    if next(frames, None) is not None:
        raise ValueError("unexpected saved input")
    return result
