"""One-way conversion between admitted inputs and typed, bounded queue frames."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from itertools import batched
import json
from threading import Lock
from typing import Iterator
import zlib

from namisync.core.evidence import Attestation, ContentEvidence, Outcome, Provenance, RecordingStatus
from namisync.core.events import result_item_from_dict, result_item_to_dict
from namisync.core.execution import (
    ExecutionSet, ItemRecordingReason, PublishedCopyEvidence, RecordedCopyIdentity,
    TaskRecordingIssue, TaskRecordingIssueReason, validate_execution_set,
)
from namisync.core.integrity import INTEGRITY_CANDIDATE_ROW_LIMIT, IntegrityMode, IntegrityOutcome
from namisync.core.models import (
    CapabilityProfile, EntryKind, FileIdentity, FileStat, MetadataSnapshot, Root,
    VolumeEvidence, VolumeId,
)
from namisync.core.pathing import fold_validated_path, normalize_relative_path, validate_relative_path
from namisync.core.planning import (
    Assignment, BlockedReason, DeletionPolicy, DestinationAssignment, FilterSet,
    OperationKind, OperationReason, Plan, PlanOperation, PreservationPolicy,
    SyncOptions, cancelable, canonical_json_bytes, operation_projection, plan_fingerprint,
    plan_projection, policy_fingerprint,
)
from namisync.core.recovery import MAX_RECOVERY_FRAME, RecoveryTask
from namisync.core.review import MAX_PLAN_REVIEW_ROWS, PLAN_SOURCE_REFERENCE_BYTES, PlanReviewAdmission
from namisync.core.scalars import file_index_128_from_text, file_index_128_to_text, require_safe_int, require_utf16_path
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


_BLOCK = 64 * 1024
_CACHE_BYTES = 64 * 1024 * 1024


def _pack(frames: Iterator[bytes]) -> Iterator[bytes]:
    block = bytearray()
    for frame in frames:
        if not 0 < len(frame) <= MAX_RECOVERY_FRAME:
            raise ValueError("invalid saved frame size")
        block.extend(len(frame).to_bytes(4))
        block.extend(frame)
        if len(block) >= _BLOCK:
            end = len(block) // _BLOCK * _BLOCK
            for start in range(0, end, _BLOCK):
                yield zlib.compress(block[start:start + _BLOCK], 1)
            del block[:end]
    if block:
        yield zlib.compress(block, 1)


def _unpack(blocks: Iterator[bytes]) -> Iterator[bytes]:
    pending = bytearray()
    last = False
    for block in blocks:
        if last:
            raise ValueError("unexpected block after short block")
        stream = zlib.decompressobj()
        try:
            data = stream.decompress(block, _BLOCK + 1)
        except zlib.error as error:
            raise ValueError("invalid compressed input") from error
        if not stream.eof or stream.unused_data or not 0 < len(data) <= _BLOCK:
            raise ValueError("invalid compressed block")
        last = len(data) < _BLOCK
        pending.extend(data)
        offset = 0
        while len(pending) - offset >= 4:
            size = int.from_bytes(pending[offset:offset + 4])
            if not 0 < size <= MAX_RECOVERY_FRAME:
                raise ValueError("invalid saved frame size")
            end = offset + 4 + size
            if end > len(pending):
                break
            yield bytes(pending[offset + 4:end])
            offset = end
        del pending[:offset]
    if pending:
        raise ValueError("truncated saved frame")


@dataclass(slots=True)
class PlanPrefix:
    """Keep only complete, bounded prefixes for optional reuse after validation."""

    blocks: list[bytes] = field(default_factory=list)
    size: int = 0

    def capture(self, blocks: Iterator[bytes]) -> Iterator[bytes]:
        for block in blocks:
            self.size += len(block)
            if self.size <= _CACHE_BYTES:
                self.blocks.append(block)
            elif self.blocks:
                self.blocks.clear()
            yield block


@dataclass(frozen=True, slots=True)
class _CachedPlan:
    request: PlanRequest
    plan: Plan
    excluded: frozenset[str]
    prefix: PlanPrefix


class PackedPlans:
    """Runtime-local optimization only. A miss always re-encodes the reviewed input."""

    def __init__(self):
        self._lock = Lock()
        self._plans: dict[str, _CachedPlan] = {}

    def finished(self, run_id: str) -> None:
        with self._lock:
            self._plans.pop(run_id, None)

    def discard(self, plan_id: str) -> None:
        with self._lock:
            self._plans = {key: value for key, value in self._plans.items()
                           if value.request.request_id != plan_id}

    def remember(self, run_id, request, plan, excluded, prefix):
        if prefix.size > _CACHE_BYTES:
            return
        with self._lock:
            self._plans.pop(run_id, None)
            while sum(entry.prefix.size for entry in self._plans.values()) + prefix.size > _CACHE_BYTES:
                del self._plans[next(iter(self._plans))]
            self._plans[run_id] = _CachedPlan(request, plan, excluded, prefix)

    def blocks(self, request, execution):
        key = execution.run_id
        with self._lock:
            cached = self._plans.get(key)
        if (cached and cached.request is request and cached.plan is execution.plan
                and cached.excluded == execution.user_deselected):
            yield from cached.prefix.blocks
            return
        prefix = PlanPrefix()
        yield from prefix.capture(_pack(_plan(request, execution)))
        self.remember(key, request, execution.plan, execution.user_deselected, prefix)


def encode_input(checkpoint: object, request: PlanRequest | None, items=(), *, plans=None) -> Iterator[bytes]:
    if isinstance(checkpoint, IntegrityWorkflowRequest):
        yield b"NamiSync/queue/1"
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
    execution, started, delta = checkpoint.saved_state()
    yield b"NamiSync/queue/2" if started is None else b"NamiSync/queue/3"
    if plans is None:
        yield from _pack(_plan(request, execution))
    else:
        yield from plans.blocks(request, execution)
    yield b""  # End the immutable plan before any mutable continuation.
    if started is not None:
        yield from _pack(_pause(execution, started, delta, items))


def _plan(request, execution):
    for binding in (request.source_binding, request.target_binding):
        yield from _bindings(binding)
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
    scope = {fold_validated_path(path) for path in request.selected_paths}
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


_BATCH = 64
_encode_json = json.JSONEncoder(ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode


def _batch_bytes(rows):
    raw = _encode_json(rows).encode()
    if len(raw) <= MAX_RECOVERY_FRAME:
        yield raw
    elif len(rows) == 1:
        raise ValueError("oversized saved record")
    else:
        middle = len(rows) // 2
        yield from _batch_bytes(rows[:middle])
        yield from _batch_bytes(rows[middle:])


def _batches(rows):
    for group in batched(rows, _BATCH):
        yield from _batch_bytes(group)


def _array(value, width):
    if type(value) is not list or len(value) != width:
        raise ValueError("invalid saved record")
    return value


def _records(frames, count, grouped):
    while count:
        rows = _read(frames)
        if not grouped:
            rows = [rows]
        if type(rows) is not list or not 0 < len(rows) <= min(count, _BATCH):
            raise ValueError("invalid saved batch")
        count -= len(rows)
        yield from rows


def _pause(execution, started, current, items):
    yield canonical_json_bytes({
        "started": started.isoformat(), "phase": current.phase,
        "settled": len(execution.status), "bytes": execution.bytes_done_high_water,
        "issues": [{"reason": issue.reason.value, "detail": issue.detail} for issue in execution.recording_issues],
        "omitted": execution.omitted_detail_count, "items": len(items),
    })
    yield from _batches(_settlements(execution))
    if current.phase == VerifyContinuation.phase:
        candidates = current.candidates
        phase = asdict(current.execute_phase) | {"status": current.execute_phase.status.value}
        yield canonical_json_bytes([phase, current.recording.value,
                                    len(candidates.completed_bytes), candidates.processed_bytes])
        yield from _batches(candidates.completed_bytes.items())
    else:
        yield canonical_json_bytes(current.reported_exclusion_count)
    yield from _batches(map(result_item_to_dict, items))


def _settlements(execution):
    for key, outcome in execution.status.items():
        evidence = execution.published_evidence.get(key)
        published = None
        if evidence is not None:
            content = evidence.attestation.content
            identity = evidence.recorded_identity
            subject = evidence.attestation.subject
            file = subject.file_identity
            published = (
                (subject.kind.value, subject.size, subject.mtime_ns,
                 None if file is None else (file.volume_serial, file_index_128_to_text(file.file_index)),
                 subject.nlink, subject.metadata.attributes, subject.metadata.created_ns),
                content.digest.hex(), content.observed_at.isoformat(),
                None if identity is None else (
                    identity.row_id, identity.location_id, identity.scope_token, identity.rel_path_key,
                ),
            )
        reason = execution.recording_reasons.get(key)
        yield key, outcome.value, None if reason is None else reason.value, published


def _share_equal(record, **fields):
    # Only on fresh, validated decoder records, before publication or indexing.
    # Rebuilding these frozen records would repeat path and scalar validation.
    for name, value in fields.items():
        original = getattr(record, name)
        if original is value:
            continue
        if type(original) is not type(value) or original != value:
            raise ValueError("saved field changed during sharing")
        object.__setattr__(record, name, value)
    return record


class _SavedValues:
    """Share exact immutable values for one Sync decode, after validation."""

    def __init__(self):
        self.texts: dict[str, str] = {}
        self.metadata: dict[MetadataSnapshot, MetadataSnapshot] = {}
        self.sizes: dict[int, int] = {}
        self.details = {}

    def text(self, value):
        return self.texts.setdefault(value, value) if type(value) is str else value

    def assignment(self, item):
        return _share_equal(item, source_rel_path=self.text(item.source_rel_path),
                            source_rel_path_key=self.text(item.source_rel_path_key),
                            target_rel_path=self.text(item.target_rel_path),
                            target_rel_path_key=self.text(item.target_rel_path_key))

    def stat(self, stat):
        file = stat.file_identity
        if file is not None:
            _share_equal(file, volume_serial=self.text(file.volume_serial))
        return _share_equal(stat, size=self.sizes.setdefault(stat.size, stat.size),
                            metadata=self.metadata.setdefault(stat.metadata, stat.metadata))

    def item(self, item):
        key, path = self.text(item.item_id), self.text(item.path)
        if isinstance(item, IntegrityOutcome):
            return _share_equal(item, item_id=key, path=path, phase=self.text(item.phase),
                                row_id=self.text(item.row_id), location_id=self.text(item.location_id),
                                detail=self.text(item.detail))
        return _share_equal(item, item_id=key, path=path, reason=self.text(item.reason),
                            recording_detail=self.text(item.recording_detail),
                            detail=self.details.setdefault(item.detail, item.detail))


def _resume(frames, execution, saved, decision, grouped, values):
    row = _read(frames)
    # Still private to this decode. Retain the admitted plan structure and
    # validate the restored overlay before deriving either continuation.
    status = execution.status
    reasons = execution.recording_reasons
    evidence = execution.published_evidence
    for entry in _records(frames, _count(row["settled"], len(execution.selection)), grouped):
        key, result, reason, published = _array(entry, 4)
        if key not in execution.selection or key in status:
            raise ValueError("invalid saved operation")
        key = values.text(key)
        status[key] = Outcome(result)
        if reason is not None:
            reasons[key] = ItemRecordingReason(reason)
        if published is not None:
            if grouped:
                stat, digest, observed, identity = _array(published, 4)
                kind, size, mtime, file, nlink, attributes, created = _array(stat, 7)
                file_id = None
                if file is not None:
                    serial, index = _array(file, 2)
                    file_id = FileIdentity(serial, file_index_128_from_text(index))
                subject = FileStat(EntryKind(kind), size, mtime, file_id, nlink, MetadataSnapshot(attributes, created))
                recorded = None if identity is None else RecordedCopyIdentity(*_array(identity, 4))
            else:
                subject = _stat(published["subject"])
                digest, observed = published["digest"], published["observed"]
                identity = published["identity"]
                recorded = None if identity is None else RecordedCopyIdentity(**identity)
            digest = bytes.fromhex(digest)
            subject = values.stat(subject)
            if recorded is not None:
                _share_equal(recorded, row_id=values.text(recorded.row_id),
                             location_id=values.text(recorded.location_id),
                             scope_token=values.text(recorded.scope_token),
                             rel_path_key=values.text(recorded.rel_path_key))
            content = ContentEvidence("xxh3_128", digest, subject.size,
                                      Provenance.COPY_ATTESTED, datetime.fromisoformat(observed))
            evidence[key] = PublishedCopyEvidence(Attestation(content, subject), recorded)
    execution.recording_issues = tuple(
        TaskRecordingIssue(TaskRecordingIssueReason(i["reason"]), i["detail"]) for i in row["issues"]
    )
    execution.omitted_detail_count = row["omitted"]
    execution.bytes_done_high_water = row["bytes"]
    validate_execution_set(execution)
    if row["phase"] == ExecuteContinuation.phase:
        count = _count(_read(frames), len(decision.exclusions))
        current = ExecuteContinuation(execution, saved.verify_after_execute, count)
    elif row["phase"] == VerifyContinuation.phase and saved.verify_after_execute:
        phase, recording, done, processed = _read(frames)
        phase["status"] = PhaseStatus(phase["status"])
        # Rebuild the original candidates from the publications, never the filesystem.
        current = _verify_continuation(execution, SessionState(phase["status"].value), PhaseResult(**phase))
        completed = {}
        for pair in _records(frames, _count(done, len(evidence)), grouped):
            key, size = _array(pair, 2)
            completed[values.text(key)] = size
        if len(completed) != done:
            raise ValueError("duplicate verification result")
        candidates = replace(current.candidates, _completed_bytes=completed, _processed_bytes=processed)
        current = replace(current, candidates=candidates, recording=RecordingStatus(recording))
    else:
        raise ValueError("invalid saved execution phase")
    count = _count(row["items"], min(MAX_SESSION_RESULT_ITEMS, 2 * len(execution.plan.operations)))
    items = tuple(values.item(result_item_from_dict(item)) for item in _records(frames, count, grouped))
    return ExecutionRequest(current, datetime.fromisoformat(row["started"])), items


_IDS_PER_FRAME = MAX_RECOVERY_FRAME // 32


def _count(value, maximum=MAX_PLAN_REVIEW_ROWS):
    if require_safe_int(value, "saved population") > maximum:
        raise ValueError("saved population exceeds limit")
    return value


def _required_frame(frames):
    # StopIteration inside a nested generator would escape as RuntimeError.
    raw = next(frames, None)
    if raw is None:
        raise ValueError("missing saved frame")
    return raw


def _read(frames):
    raw = _required_frame(frames)
    if len(raw) > MAX_RECOVERY_FRAME:
        raise ValueError("oversized saved frame")
    value = json.loads(raw.decode())
    # The default JSON decoder only returns plain JSON types. Re-encode
    # directly, preserving exact canonical bytes and finite numbers.
    if _encode_json(value).encode() != raw:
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


def _operations(frames, count, excluded, admission, values):
    stats = {}
    parents = {}
    for index in range(count):
        row = _read(frames)
        row["kind"] = OperationKind(row["kind"])
        row["reason"] = OperationReason(row["reason"])
        if row["blocked_reason"] is not None:
            row["blocked_reason"] = BlockedReason(row["blocked_reason"])
        if row["metadata"] is not None:
            metadata = MetadataSnapshot(**row["metadata"])
            row["metadata"] = values.metadata.setdefault(metadata, metadata)
        for key in ("source_expected", "target_expected", "prior_target_expected", "intended"):
            stat = _stat(row[key])
            if stat is not None:
                shared = stats.get(stat)
                if shared is None:
                    shared = values.stat(stat)
                    stats[shared] = shared
                row[key] = shared
        remaining = _count(row["dependencies"], index)
        admission.admit(domain_bytes=remaining * PLAN_SOURCE_REFERENCE_BYTES)
        dependencies = []
        while remaining:
            size = min(remaining, _IDS_PER_FRAME)
            block = _required_frame(frames)
            if len(block) != 32 * size:
                raise ValueError("invalid dependency block")
            dependencies.extend(block[i:i + 32].decode("ascii") for i in range(0, len(block), 32))
            remaining -= size
        row["dependencies"] = tuple(dependencies)
        if type(row["excluded"]) is not bool:
            raise ValueError("invalid exclusion")
        if row.pop("excluded"):
            excluded.add(row["op_id"])
        operation = PlanOperation(**row)
        ids = tuple(values.text(key) for key in operation.dependencies)
        if len(ids) == 1:
            ids = parents.setdefault(ids[0], ids)
        _share_equal(
            operation, op_id=values.text(operation.op_id), dependencies=ids,
            source_rel_path=values.text(operation.source_rel_path),
            target_rel_path=values.text(operation.target_rel_path),
            prior_target_rel_path=values.text(operation.prior_target_rel_path),
            content_bytes=values.sizes.setdefault(operation.content_bytes, operation.content_bytes),
        )
        yield operation


def _execution(frames, task, options, *, progress=None, grouped=False, check=None):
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
    values = _SavedValues()
    assignment["items"] = tuple(values.assignment(DestinationAssignment(**_read(frames))) for _ in range(size))
    row["assignment"] = Assignment(**assignment)
    excluded = set()
    row["operations"] = tuple(_operations(frames, count, excluded, admission, values))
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
            or plan.fingerprint != commitment.plan_fingerprint or plan_fingerprint(plan, check) != plan.fingerprint):
        raise ValueError("saved plan changed")
    intent = frozenset(excluded)
    decision = derive_execution_selection(plan, user_deselected=intent)
    if check is not None:
        check()
    if not decision.selection or decision.selection_digest != commitment.selection_digest:
        raise ValueError("saved selection changed")
    execution = ExecutionSet(plan, decision.selection, task.request_id,
                             commitment=commitment, user_deselected=intent)
    request = PlanRequest(saved.plan_request_id, task.queue.source, task.queue.target,
                          sync, source, target, saved.verify_after_execute, commitment.ledger_instance_id)
    if progress is not None:
        if next(frames, None) is not None:
            raise ValueError("unexpected saved plan data")
        frames = progress
    if task.queue.started_at is None:
        decoded = ExecutionRequest(ExecuteContinuation(execution, saved.verify_after_execute))
        items = ()
    else:
        values.text(execution.run_id)
        decoded, items = _resume(frames, execution, saved, decision, grouped, values)
    return decoded, CommittedPlan(request, plan, decision, intent), items


def _plan_blocks(frames):
    for block in frames:
        if not block:
            return
        yield block
    raise ValueError("missing saved plan boundary")


def decode_input(frames: Iterator[bytes], task: RecoveryTask, options, *, prefix=None, checkpoint=None):
    frames = iter(cancelable(frames, checkpoint))
    version = _required_frame(frames)
    if version in (b"NamiSync/queue/2", b"NamiSync/queue/3") and task.execution is not None:
        blocks = _plan_blocks(frames)
        plan = _unpack(blocks if prefix is None else prefix.capture(blocks))
        frames = _unpack(frames)
        result = _execution(iter(cancelable(plan, checkpoint)), task, options,
                            progress=iter(cancelable(frames, checkpoint)),
                            grouped=version == b"NamiSync/queue/3", check=checkpoint)
    elif version != b"NamiSync/queue/1":
        raise ValueError("unsupported saved input")
    elif task.execution is not None:
        result = _execution(frames, task, options, check=checkpoint)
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
