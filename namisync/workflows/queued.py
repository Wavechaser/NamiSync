"""One-way conversion between admitted inputs and typed, bounded queue frames."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime
import json
from typing import Iterator

from namisync.core.evidence import Attestation, ContentEvidence, Outcome, Provenance, RecordingStatus
from namisync.core.events import result_item_from_dict, result_item_to_dict
from namisync.core.execution import (
    ExecutionSet, ItemRecordingReason, PublishedCopyEvidence, RecordedCopyIdentity,
    TaskRecordingIssue, TaskRecordingIssueReason,
)
from namisync.core.integrity import INTEGRITY_CANDIDATE_ROW_LIMIT, IntegrityMode, IntegrityOutcome
from namisync.core.models import (
    CapabilityProfile, EntryKind, FileIdentity, FileStat, MetadataSnapshot, Root,
    VolumeEvidence, VolumeId, file_stat_projection,
)
from namisync.core.pathing import normalize_relative_path, validate_relative_path
from namisync.core.planning import (
    Assignment, BlockedReason, DeletionPolicy, DestinationAssignment, FilterSet,
    OperationKind, OperationReason, Plan, PlanOperation, PreservationPolicy,
    SyncOptions, canonical_json_bytes, operation_projection, plan_fingerprint,
    plan_projection, policy_fingerprint,
)
from namisync.core.recovery import MAX_RECOVERY_FRAME, RecoveryTask
from namisync.core.review import MAX_PLAN_REVIEW_ROWS, PLAN_SOURCE_REFERENCE_BYTES, PlanReviewAdmission
from namisync.core.scalars import file_index_128_from_text, require_safe_int, require_utf16_path
from namisync.core.session import MAX_SESSION_RESULT_ITEMS, PhaseResult, PhaseStatus, SessionState

from .inventory import IntegrityWorkflowRequest, LocationBinding, MAX_MOUNT_CANDIDATES
from .models import ExecuteContinuation, ExecutionCheckpoint, ExecutionRequest, PlanRequest, VerifyContinuation
from .selection import ExecutionSelection, derive_execution_selection
from .sync import _verify_continuation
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


def encode_input(checkpoint: object, request: PlanRequest | None, items=()) -> Iterator[bytes]:
    """Each frame holds one bounded subject. Dependencies are fixed-width id blocks."""
    yield b"NamiSync/queue/1"
    if isinstance(checkpoint, IntegrityWorkflowRequest):
        if not checkpoint.selected_paths or checkpoint.stale_before is not None:
            raise ValueError("desktop integrity requires the admitted selected paths")
        yield from _bindings(checkpoint.binding)
        yield canonical_json_bytes(len(checkpoint.selected_paths))
        for path in checkpoint.selected_paths:
            yield canonical_json_bytes(path)
        if checkpoint.refresh_generation:
            yield from _integrity_pause(checkpoint, items)
        return
    if not isinstance(checkpoint, ExecutionCheckpoint) or request is None:
        raise ValueError("missing committed execution")
    for binding in (request.source_binding, request.target_binding):
        yield from _bindings(binding)
    admitted = checkpoint.materialize()
    execution = admitted.execution_set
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
    if admitted.started_at is not None:
        yield from _pause(admitted, items)


def _integrity_pause(request, items):
    paths = request.selection_paths
    completed = dict(request.completed_bytes)
    if len(completed) != len(items):
        raise ValueError("missing settled integrity results")
    yield canonical_json_bytes({
        "candidates": None if paths is None else len(paths),
        "generation": request.refresh_generation,
        "processed": request.processed_bytes, "total": request.bytes_total_high_water,
        "recording": request.recording.value,
        "issues": [{"reason": issue.reason.value, "detail": issue.detail} for issue in request.recording_issues],
        "omitted": request.omitted_detail_count,
    })
    for key, path in zip(request.selection_item_ids, paths or (), strict=True):
        yield canonical_json_bytes([key, path, completed.get(key)])
    for item in items:
        yield canonical_json_bytes(result_item_to_dict(item))


def _resume_integrity(frames, request):
    row = _read(frames)
    count = row["candidates"]
    ids, paths, completed = [], [], []
    if count is not None:
        for _ in range(_count(count, len(request.selected_paths))):
            key, path, size = _read(frames)
            ids.append(key)
            paths.append(path)
            if size is not None:
                completed.append((key, size))
    request = replace(
        request, selection_item_ids=tuple(ids), selection_paths=None if count is None else tuple(paths),
        completed_bytes=tuple(completed), processed_bytes=row["processed"], bytes_total_high_water=row["total"],
        refresh_generation=row["generation"], recording=RecordingStatus(row["recording"]),
        recording_issues=tuple(TaskRecordingIssue(TaskRecordingIssueReason(i["reason"]), i["detail"])
                               for i in row["issues"]),
        omitted_detail_count=row["omitted"],
    )
    if not request.refresh_generation:
        raise ValueError("invalid paused integrity generation")
    # Results retain their emission order, which can differ from candidate order.
    remaining = {key for key, _ in completed}
    scope = {normalize_relative_path(path) for path in request.selected_paths}
    items = []
    for _ in completed:
        item = result_item_from_dict(_read(frames))
        if (not isinstance(item, IntegrityOutcome) or item.phase != request.mode.value
                or item.location_id != str(request.binding.location_id)
                or item.item_id != f"{item.location_id}:{item.row_id}" or item.item_id not in remaining
                or normalize_relative_path(item.path) not in scope
                or item.recording is RecordingStatus.DEGRADED and request.recording is not RecordingStatus.DEGRADED):
            raise ValueError("invalid saved integrity result")
        remaining.remove(item.item_id)
        items.append(item)
    return request, None, tuple(items)


def _pause(request, items):
    execution = request.execution_set
    current = request.continuation
    yield canonical_json_bytes({
        "started": request.started_at.isoformat(), "phase": current.phase,
        "settled": len(execution.status), "bytes": execution.bytes_done_high_water,
        "issues": [{"reason": issue.reason.value, "detail": issue.detail} for issue in execution.recording_issues],
        "omitted": execution.omitted_detail_count, "items": len(items),
    })
    for key, outcome in execution.status.items():
        evidence = execution.published_evidence.get(key)
        published = None
        if evidence is not None:
            content = evidence.attestation.content
            published = {
                "subject": file_stat_projection(evidence.attestation.subject),
                "digest": content.digest.hex(), "observed": content.observed_at.isoformat(),
                "identity": None if evidence.recorded_identity is None else asdict(evidence.recorded_identity),
            }
        reason = execution.recording_reasons.get(key)
        yield canonical_json_bytes([key, outcome.value, None if reason is None else reason.value, published])
    if isinstance(current, VerifyContinuation):
        candidates = current.candidates
        phase = asdict(current.execute_phase) | {"status": current.execute_phase.status.value}
        yield canonical_json_bytes([phase, current.recording.value,
                                    candidates.completed_count, candidates.processed_bytes])
        for key, size in candidates.completed_bytes.items():
            yield canonical_json_bytes([key, size])
    else:
        yield canonical_json_bytes(current.reported_exclusion_count)
    for item in items:
        yield canonical_json_bytes(result_item_to_dict(item))


def _resume(frames, execution, saved, decision):
    row = _read(frames)
    status, reasons, evidence = {}, {}, {}
    for _ in range(_count(row["settled"], len(execution.selection))):
        key, result, reason, published = _read(frames)
        if key not in execution.selection or key in status:
            raise ValueError("invalid saved operation")
        status[key] = Outcome(result)
        if reason is not None:
            reasons[key] = ItemRecordingReason(reason)
        if published is not None:
            subject = _stat(published["subject"])
            content = ContentEvidence("xxh3_128", bytes.fromhex(published["digest"]), subject.size,
                                      Provenance.COPY_ATTESTED, datetime.fromisoformat(published["observed"]))
            identity = published["identity"]
            evidence[key] = PublishedCopyEvidence(Attestation(content, subject),
                                                  None if identity is None else RecordedCopyIdentity(**identity))
    execution = replace(
        execution, status=status, recording_reasons=reasons, published_evidence=evidence,
        recording_issues=tuple(TaskRecordingIssue(TaskRecordingIssueReason(i["reason"]), i["detail"])
                               for i in row["issues"]),
        omitted_detail_count=row["omitted"], bytes_done_high_water=row["bytes"],
    )
    if row["phase"] == ExecuteContinuation.phase:
        count = _count(_read(frames), len(decision.exclusions))
        current = ExecuteContinuation(execution, saved.verify_after_execute, count)
    elif row["phase"] == VerifyContinuation.phase and saved.verify_after_execute:
        phase, recording, done, processed = _read(frames)
        phase["status"] = PhaseStatus(phase["status"])
        # Rebuild the original candidates from the publications, never the filesystem.
        current = _verify_continuation(execution, SessionState(phase["status"].value), PhaseResult(**phase))
        completed = dict(_read(frames) for _ in range(_count(done, len(evidence))))
        if len(completed) != done:
            raise ValueError("duplicate verification result")
        candidates = replace(current.candidates, _completed_bytes=completed, _processed_bytes=processed)
        current = replace(current, candidates=candidates, recording=RecordingStatus(recording))
    else:
        raise ValueError("invalid saved execution phase")
    items = tuple(result_item_from_dict(_read(frames))
                  for _ in range(_count(row["items"], min(MAX_SESSION_RESULT_ITEMS, 2 * len(execution.plan.operations)))))
    return ExecutionCheckpoint(ExecutionRequest(current, datetime.fromisoformat(row["started"]))), items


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
    if task.queue.started_at is None:
        checkpoint = ExecutionCheckpoint(ExecutionRequest(ExecuteContinuation(execution, saved.verify_after_execute)))
        items = ()
    else:
        checkpoint, items = _resume(frames, execution, saved, decision)
    return checkpoint, CommittedPlan(request, plan, decision, intent), items


def decode_input(frames: Iterator[bytes], task: RecoveryTask, options):
    if next(frames) != b"NamiSync/queue/1":
        raise ValueError("unsupported saved input")
    if task.execution is not None:
        result = _execution(frames, task, options)
    else:
        binding = _binding(frames, task.folders[-1])
        count = _count(_read(frames), INTEGRITY_CANDIDATE_ROW_LIMIT)
        if not count or binding.location_id != task.queue.location_id:
            raise ValueError("invalid saved integrity scope")
        selected = tuple(validate_relative_path(_read(frames)) for _ in range(count))
        request = IntegrityWorkflowRequest(task.request_id, binding, IntegrityMode(task.kind),
                                           selected, ledger_instance_id=task.ledger_instance_id)
        if request.selected_paths != selected:
            raise ValueError("saved integrity scope changed")
        result = (request, None, ()) if task.queue.started_at is None else _resume_integrity(frames, request)
    # Exhaust the stream to check both exact length and the store's admission checksum.
    if next(frames, None) is not None:
        raise ValueError("unexpected saved input")
    return result
