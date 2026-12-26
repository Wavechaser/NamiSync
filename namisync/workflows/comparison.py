"""A two-volume metadata scan. Its one publication belongs to the open task."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from namisync.core.events import PhaseChanged
from namisync.core.evidence import RecordingStatus
from namisync.core.exception_graph import retire_exception_graph, retired_failure_detail
from namisync.core.execution import TaskRecordingIssue, TaskRecordingIssueReason
from namisync.core.integrity import RecordDisposition, matches_expected_stat
from namisync.core.models import (
    DirRecord, EntryKind, FileRecord, IgnoreSet, Root, ScanResult, ScanWarningCode,
    UnsupportedRecord, VolumeId, unenumerated_directory_keys,
)
from namisync.core.pathing import lexical_absolute_path, normalize_relative_path
from namisync.core.review import REVIEW_FACT_ROW_LIMITS, adopt_scan_result
from namisync.core.session import (
    Canceled, Disposition, FailureDetail, OperationResult, PhaseResult, PhaseStatus, RunContext, SessionState,
)
from namisync.db.recorder import LedgerRecorder
from namisync.db.repositories import InventoryPresence, InventorySnapshot, LedgerRepository
from namisync.modules.planner import metadata_equal
from namisync.modules.scanner import WalkingScanner
from namisync.workflows.inventory import (
    InventoryDependencies, LocationBinding, VolumeResolutionState, _register_and_scan, resolve_binding,
)
from namisync.workflows.node_tree import (
    NodeTree, NodeTreeKind, _ValidatedNodeTreeMember, _build_validated_node_tree,
)
from namisync.workflows.sibling_order import preorder_positions


COMPARISON_KIND = "comparison"
_ADVISORY, _LIMIT = REVIEW_FACT_ROW_LIMITS
type Observation = FileRecord | DirRecord | UnsupportedRecord


@dataclass(frozen=True, slots=True)
class ComparisonSide:
    path: str
    kind: str
    size: int | None
    modified: int | None
    attributes: int | None
    evidence: str | None = None


def _side(value: Observation | None, evidence: str | None) -> ComparisonSide | None:
    if value is None:
        return None
    if type(value) is UnsupportedRecord:
        return ComparisonSide(value.rel_path, "unreadable", None, None, None)
    return ComparisonSide(value.rel_path, "folder" if _directory(value) else "file",
                          value.size if type(value) is FileRecord else None,
                          value.mtime_ns, value.metadata.attributes, evidence)


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    a: ComparisonSide | None
    b: ComparisonSide | None
    status: str
    differences: int
    checksums: str | None = None


@dataclass(frozen=True, slots=True)
class ComparisonSnapshot:
    tree: NodeTree
    rows: tuple[ComparisonRow, ...]
    granularity_ns: int
    large: bool
    unread: bool

    def order(self, column: str, descending: bool) -> list[int]:
        def value(index: int):
            row = self.rows[index]
            if column == "filename":
                return self.tree.nodes[index].rel_path_key.rpartition("\\")[2]
            if column == "status":
                return row.status, row.differences
            side = row.a if column.startswith("a-") else row.b
            if side is None:
                return None
            return side.size if column.endswith("-size") else side.modified

        children = {}
        for node in self.tree.nodes[1:]:
            children.setdefault(node.parent_index, []).append(node.position)
        for parent, siblings in children.items():
            available = [i for i in siblings if value(i) is not None]
            unavailable = [i for i in siblings if value(i) is None]
            available.sort(key=value, reverse=descending)
            children[parent] = available + unavailable
        return preorder_positions(children)[0]


@dataclass(frozen=True, slots=True)
class ComparisonRequest:
    request_id: str
    a: str
    b: str
    record: bool = False

    def __post_init__(self) -> None:
        if type(self.record) is not bool:
            raise TypeError("Record in Inventory must be a boolean.")
        for side in ("a", "b"):
            path = getattr(self, side)
            Root(path, side)
            if not Path(path).is_absolute():
                raise ValueError("Comparison requires two absolute folders.")
            object.__setattr__(self, side, lexical_absolute_path(path))


@dataclass(frozen=True, slots=True)
class ComparisonCheckpoint:
    request: ComparisonRequest
    volumes: tuple[VolumeId, VolumeId]
    bindings: tuple[LocationBinding, ...] = ()
    ledger_instance: str | None = None


class _TooLarge(Exception):
    pass


class _Admission:
    """Scanner domain and warnings have independent counts, as does the union."""

    def __init__(self, ctx: RunContext):
        self.ctx = ctx
        self.large = False

    def require_source_rows(self, count: int) -> None:
        if count > _ADVISORY and not self.large:
            self.large = True
            self.ctx.emit(PhaseChanged("comparison-large"))
        if count > _LIMIT:
            raise _TooLarge

    require_informational_source_rows = require_source_rows


def _directory(value: Observation | None) -> bool:
    return type(value) is DirRecord or (
        type(value) is UnsupportedRecord and value.kind is EntryKind.DIRECTORY
    )


def _status(a: Observation | None, b: Observation | None, granularity: int) -> str:
    if a is None:
        return "only-b"
    if b is None:
        return "only-a"
    if type(a) is not type(b):
        return "type"
    case = a.rel_path.rpartition("\\")[2] != b.rel_path.rpartition("\\")[2]
    if type(a) is FileRecord and not metadata_equal(a.stat, b.stat, granularity):
        return "case-differs" if case else "differs"
    return "case" if case else "same"


type _Evidence = dict[str, tuple[str, bytes | None]]


def _evidence(file: FileRecord, row: InventorySnapshot | None, token: str) -> tuple[str, bytes | None]:
    if row is None or row.presence is InventoryPresence.MISSING:
        return "missing", None
    if (row.scope_token != token or row.presence is not InventoryPresence.PRESENT
            or row.observed is None or not matches_expected_stat(row.observed, file.stat)):
        return "stale", None
    if row.attestation is None:
        return "missing", None
    if row.invalidation is not None or not matches_expected_stat(row.attestation.subject, file.stat):
        return "stale", None
    return "current", row.attestation.content.digest


def merge_comparison(
    request_id: str, a: ScanResult, b: ScanResult, admission: _Admission,
    evidence: tuple[_Evidence, ...] = (),
) -> ComparisonSnapshot:
    """Merge by folded path. Unobservable subtrees cannot prove absence."""
    granularity = max(a.profile.mtime_granularity_ns, b.profile.mtime_granularity_ns)
    records: dict[str, list[Observation | None]] = {}
    collisions: set[str] = set()
    unread = [set(unenumerated_directory_keys(scan)) for scan in (a, b)]
    for side, scan in enumerate((a, b)):
        for warning in scan.warnings:
            if warning.code in (ScanWarningCode.CASE_COLLISION, ScanWarningCode.PATH_UNREPRESENTABLE,
                                ScanWarningCode.ROOT_UNAVAILABLE, ScanWarningCode.VOLUME_UNAVAILABLE):
                key = normalize_relative_path(warning.rel_path or "", allow_root=True)
                (collisions if warning.code is ScanWarningCode.CASE_COLLISION else unread[side]).add(key)
        if not scan.complete and not scan.warnings and not scan.unsupported:
            unread[side].add("")
        for value in chain(scan.directories, scan.files, scan.unsupported):
            admission.ctx.checkpoint()
            key = value.rel_path_key
            if not key:
                continue
            if key not in records:
                admission.require_source_rows(len(records) + 1)
                records[key] = [None, None]
            pair = records[key]
            if pair[side] is not None:
                collisions.add(key)
            else:
                pair[side] = value
            if type(value) is UnsupportedRecord:
                unread[side].add(key)

    # A full walk supplies every parent. Do not grow an uncharged synthetic tree.
    if any(key.rpartition("\\")[0] not in records for key in records if "\\" in key):
        raise ValueError("Comparison scan omitted an ancestor.")
    tree = _build_validated_node_tree(
        tree_kind=NodeTreeKind.COMPARISON, scope_identity=request_id,
        members=(
            _ValidatedNodeTreeMember(key, (left or right).rel_path, key,
                                     _directory(left) or _directory(right))
            for key, (left, right) in records.items()
        ),
    )
    status = ["same"]
    counts = [0] * len(tree.nodes)
    for node in tree.nodes[1:]:
        admission.ctx.checkpoint()
        key = node.rel_path_key
        parent = tree.nodes[node.parent_index].rel_path_key
        left, right = records[key]
        if parent in collisions:
            collisions.add(key)
        for side, observation in enumerate((left, right)):
            if observation is None and parent in unread[side]:
                unread[side].add(key)
        if key in collisions or key in unread[0] or key in unread[1]:
            status.append("unreadable")
        else:
            status.append(_status(left, right, granularity))

    for node in reversed(tree.nodes[1:]):
        counts[node.parent_index] += counts[node.position] + (status[node.position] != "same")
    rows = []
    for i, node in enumerate(tree.nodes):
        key = node.rel_path_key
        left, right = records.get(key, (None, None))
        a_status = b_status = checksums = None
        if evidence and key not in collisions:
            a_status, a_digest = evidence[0].get(key, (None, None))
            b_status, b_digest = evidence[1].get(key, (None, None))
            if a_digest is not None and b_digest is not None:
                checksums = "agree" if a_digest == b_digest else "differ"
        rows.append(ComparisonRow(_side(left, a_status), _side(right, b_status), status[i], counts[i], checksums))
    return ComparisonSnapshot(tree, tuple(rows), granularity, admission.large,
                              bool(unread[0] or unread[1] or collisions))


class ComparisonInvocation:
    def __init__(self, checkpoint: ComparisonCheckpoint, scanner: WalkingScanner,
                 resolve_volume: Callable[[str], VolumeId],
                 publish: Callable[[str, ComparisonSnapshot], None],
                 inventory: InventoryDependencies | None = None):
        self.resolve_volume = resolve_volume
        self.publish = publish
        self.checkpoint = checkpoint
        self.scanner = scanner
        self.inventory = inventory

    def snapshot(self) -> ComparisonCheckpoint:
        return self.checkpoint

    def run(self, context: RunContext) -> OperationResult:
        request = self.checkpoint.request
        admission = _Admission(context)
        if request.record:
            return self._record_pair(admission)
        scans = []
        try:
            for side, path, volume in zip(("a", "b"), (request.a, request.b), self.checkpoint.volumes):
                context.checkpoint()
                if not admission.large:
                    context.emit(PhaseChanged(f"compare-{side}"))
                root = Root(path, side)
                unavailable = OperationResult(
                    SessionState.REFUSED, disposition=Disposition.UNRUN,
                    error=FailureDetail("FolderUnavailable", f"Folder {side.upper()} is unavailable or changed."),
                )
                try:
                    if self.resolve_volume(path) != volume:
                        return unavailable
                except (OSError, ValueError):
                    return unavailable
                scan = adopt_scan_result(
                    self.scanner.scan(root, IgnoreSet(), context, population_admission=admission),
                    admission, row_limit=_LIMIT,
                )
                if (scan.root != root or not scan.is_full_scan or scan.volume_id != volume
                        or any(w.code in (ScanWarningCode.ROOT_UNAVAILABLE, ScanWarningCode.VOLUME_UNAVAILABLE)
                               for w in scan.warnings)):
                    return unavailable
                scans.append(scan)
            context.checkpoint()
            result = merge_comparison(request.request_id, *scans, admission)
        except _TooLarge:
            return OperationResult(SessionState.REFUSED, disposition=Disposition.UNRUN,
                error=FailureDetail("ComparisonLimit",
                    f"More than {_LIMIT:,} entries. Choose a smaller folder to compare."))
        context.checkpoint()
        self.publish(request.request_id, result)
        return OperationResult(SessionState.COMPLETED)

    def _record_pair(self, admission: _Admission) -> OperationResult:
        ctx = admission.ctx
        request = self.checkpoint.request
        deps = self.inventory
        assert deps is not None
        # A failed call may have committed. Mark it confirmed only on return,
        # before a checkpoint, readback, second walk or recorder close can fail.
        phases = [
            PhaseResult(f"inventory-{side}", PhaseStatus.INCOMPLETE, 0, None, 0, None)
            for side in ("a", "b")
        ]
        scans = []
        evidence = []
        status = SessionState.COMPLETED
        failure = None
        try:
            ctx.checkpoint()
            with LedgerRecorder(
                deps.ledger_path, clock=deps.clock, managed_roots=(request.a, request.b),
                database=None if deps.database is None else deps.database(),
            ) as recorder, LedgerRepository(
                deps.ledger_path, database=None if deps.database is None else deps.database(),
            ) as repository:
                if repository.ledger_instance_id() != self.checkpoint.ledger_instance:
                    raise ValueError("The ledger changed before recording.")
                prior_large = False
                for binding in self.checkpoint.bindings:
                    location = repository.find_location(binding.volume_id, binding.volume_relative_path)
                    if location and repository.inventory_exceeds(location.location_id, _ADVISORY):
                        prior_large = True
                        ctx.emit(PhaseChanged("comparison-prior-large"))
                        break
                for i, (side, binding, path) in enumerate(zip(
                    ("a", "b"), self.checkpoint.bindings, (request.a, request.b), strict=True,
                )):
                    ctx.checkpoint()
                    resolution = resolve_binding(binding, deps.resolver)
                    if (resolution.state is not VolumeResolutionState.RESOLVED
                            or Path(resolution.root_path) != Path(path)
                            or self.resolve_volume(path) != binding.volume_id):
                        raise ValueError(f"Folder {side.upper()} is unavailable or changed.")
                    token = f"{request.request_id}:{side}"
                    command = _register_and_scan(
                        token, binding, resolution, (), (), ctx, deps, recorder, admission,
                        phase=None if prior_large or admission.large else f"compare-{side}",
                    )
                    scan = command.scan
                    if any(w.code in (ScanWarningCode.ROOT_UNAVAILABLE, ScanWarningCode.VOLUME_UNAVAILABLE)
                           for w in scan.warnings):
                        raise ValueError(f"Folder {side.upper()} is unavailable or changed.")
                    ctx.checkpoint()
                    name = phases[i].phase
                    phases[i] = PhaseResult(name, PhaseStatus.FAILED, 0, None, 0, None)
                    recorded = recorder.record_inventory(command)
                    if recorded.disposition is not RecordDisposition.APPLIED:
                        raise RuntimeError("Inventory did not confirm the scan.")
                    phases[i] = PhaseResult(name, PhaseStatus.COMPLETED, recorded.observed_count, None, 0, None)
                    ctx.checkpoint()
                    rows = {row.rel_path_key: row for row in repository.get_inventory(
                        command.location_id, (file.rel_path for file in scan.files),
                    )}
                    evidence.append({f.rel_path_key: _evidence(f, rows.get(f.rel_path_key), token)
                                     for f in scan.files})
                    del rows
                    scans.append(scan)
            ctx.checkpoint()
            result = merge_comparison(request.request_id, *scans, admission, tuple(evidence))
            ctx.checkpoint()
            if result.unread:
                phases.append(PhaseResult("coverage", PhaseStatus.INCOMPLETE, 0, None, 0, None))
            self.publish(request.request_id, result)
        except Canceled as error:
            retire_exception_graph(error)
            status = SessionState.CANCELED
        except _TooLarge as error:
            retire_exception_graph(error)
            status = SessionState.FAILED
            failure = FailureDetail("ComparisonLimit",
                                    f"More than {_LIMIT:,} entries. Choose a smaller folder to compare.")
        except Exception as error:
            status = SessionState.FAILED
            failure = retired_failure_detail(error)
        issues = tuple(
            TaskRecordingIssue(TaskRecordingIssueReason.FINAL_FLUSH_FAILED,
                               f"Inventory could not confirm folder {phase.phase[-1].upper()}.")
            for phase in phases if phase.status is PhaseStatus.FAILED
        )
        return OperationResult(
            status, canceled=status is SessionState.CANCELED, phases=tuple(phases), error=failure,
            recording=RecordingStatus.DEGRADED if issues else RecordingStatus.OK, recording_issues=issues,
        )
