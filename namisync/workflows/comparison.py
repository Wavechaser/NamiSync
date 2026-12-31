"""A two-volume metadata scan. Its one publication belongs to the open task."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from uuid import uuid4

from namisync.core.events import PhaseChanged
from namisync.core.evidence import Provenance, RecordingStatus
from namisync.core.exception_graph import retire_exception_graph, retired_failure_detail
from namisync.core.execution import TaskRecordingIssue, TaskRecordingIssueReason
from namisync.core.integrity import RecordDisposition, matches_expected_stat
from namisync.core.models import (
    DirRecord, EntryKind, FileRecord, FileStat, IgnoreSet, Root, ScanResult, ScanScope, ScanWarningCode,
    UnsupportedRecord, VolumeId, unenumerated_directory_keys,
)
from namisync.core.pathing import lexical_absolute_path, normalize_relative_path
from namisync.core.review import REVIEW_FACT_ROW_LIMITS, adopt_scan_result
from namisync.core.scalars import require_utf16_path
from namisync.core.session import (
    Canceled, Disposition, FailureDetail, OperationResult, PhaseResult, PhaseStatus, RunContext, SessionState,
)
from namisync.db.adoption import LedgerChanged, can_donate, can_receive, has_current_checksum
from namisync.db.recorder import LedgerRecorder
from namisync.db.repositories import InventoryPresence, InventorySnapshot, LedgerRepository
from namisync.modules.planner import metadata_equal
from namisync.modules.scanner import WalkingScanner
from namisync.workflows.shell_paths import ShellPath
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


class ComparisonLocationUnavailable(ValueError):
    """One of the two folders could not be admitted for comparison."""


@dataclass(frozen=True, slots=True)
class _RecordedFile:
    row_id: str
    location_id: int
    token: str
    stat: FileStat


@dataclass(frozen=True, slots=True)
class ComparisonSide:
    path: str
    kind: str
    size: int | None
    modified: int | None
    attributes: int | None
    evidence: str | None = None
    recorded: _RecordedFile | None = None


def _side(
    value: Observation | None, evidence: str | None, recorded: _RecordedFile | None,
    other: ComparisonSide | None = None,
) -> ComparisonSide | None:
    if value is None:
        return None
    path = other.path if other is not None and other.path == value.rel_path else value.rel_path
    if type(value) is UnsupportedRecord:
        return ComparisonSide(path, "unreadable", None, None, None)
    return ComparisonSide(path, "folder" if _directory(value) else "file",
                          value.size if type(value) is FileRecord else None,
                          value.mtime_ns, value.metadata.attributes, evidence, recorded)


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
    recording: ComparisonCheckpoint | None = None
    roots: tuple[ShellPath, ...] = ()

    def order(self, column: str, descending: bool) -> tuple[list[int], list[int]]:
        """Return source positions and their ranks in sibling-sorted preorder."""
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
        return preorder_positions(children)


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


type _Evidence = dict[str, tuple[str, bytes | None, _RecordedFile | None]]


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
    content = row.attestation.content
    return ("adopted" if content.provenance is Provenance.ADOPTED else "current"), content.digest


def _readback(file: FileRecord, row: InventorySnapshot | None, token: str):
    recorded = None
    if (row is not None and row.scope_token == token and row.rel_path == file.rel_path
            and row.presence is InventoryPresence.PRESENT and row.observed == (stat := file.stat)):
        recorded = _RecordedFile(row.row_id, row.location_id, token, stat)
    return (*_evidence(file, row, token), recorded)


def merge_comparison(
    request_id: str, a: ScanResult, b: ScanResult, admission: _Admission,
    evidence: tuple[_Evidence, ...] = (), recording: ComparisonCheckpoint | None = None,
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
        a_status = b_status = checksums = a_record = b_record = None
        if evidence and key not in collisions:
            a_status, a_digest, a_record = evidence[0].get(key, (None, None, None))
            b_status, b_digest, b_record = evidence[1].get(key, (None, None, None))
            if a_digest is not None and b_digest is not None:
                checksums = "agree" if a_digest == b_digest else "differ"
        if status[i] == "unreadable" or a_record is None or b_record is None:
            a_record = b_record = None
        a_side = _side(left, a_status, a_record)
        b_side = _side(right, b_status, b_record, a_side)
        if recording is None and a_side == b_side:
            b_side = a_side
        rows.append(ComparisonRow(a_side, b_side, status[i], counts[i], checksums))
    return ComparisonSnapshot(tree, tuple(rows), granularity, admission.large,
                              bool(unread[0] or unread[1] or collisions), recording,
                              tuple(ShellPath.scanned(s.root, s.volume_id, s.volume_evidence) for s in (a, b)))


@dataclass(frozen=True, slots=True)
class AdoptionRefusal:
    refused: str


@dataclass(frozen=True, slots=True)
class AdoptionReview:
    token: str
    a: str
    b: str
    a_to_b: int
    b_to_a: int
    disagreements: int
    empty_reason: str | None


@dataclass(frozen=True, slots=True)
class AdoptionResult:
    adopted: int
    skipped: int
    recording: str
    refused: str | None = None


type _Pair = tuple[InventorySnapshot, InventorySnapshot]


@dataclass(frozen=True, slots=True)
class AdoptionSelection:
    review: AdoptionReview
    ledger_instance: str
    a_to_b: tuple[_Pair, ...]
    b_to_a: tuple[_Pair, ...]


def _current_rows(repository: LedgerRepository, sides: list[ComparisonSide]) -> dict[str, InventorySnapshot]:
    """Refresh evidence only for observations that still belong to this scan."""
    if not sides:
        return {}
    rows = repository.get_inventory_by_row_ids(
        sides[0].recorded.location_id, (side.recorded.row_id for side in sides),
    )
    by_id = {row.row_id: row for row in rows}
    current = {}
    for side in sides:
        expected = side.recorded
        row = by_id.get(expected.row_id)
        if (row is not None and row.rel_path == side.path and row.scope_token == expected.token
                and row.observed == expected.stat and row.presence is InventoryPresence.PRESENT):
            current[expected.row_id] = row
    return current


def review_adoption(
    snapshot: ComparisonSnapshot, repository: LedgerRepository, node_id: str | None,
) -> AdoptionSelection:
    recording = snapshot.recording
    if recording is None:
        raise ValueError("Record a comparison before adopting checksums.")
    if recording.ledger_instance != repository.ledger_instance_id():
        raise LedgerChanged("The ledger changed since the comparison.")
    tree = snapshot.tree
    node = tree.nodes[0] if node_id is None else tree.node_for_id(node_id)
    if node_id is not None and (not node.position or not node.is_container):
        raise ValueError("Choose a folder in this comparison.")
    folder = snapshot.rows[node.position]

    def scope(root, side):
        if not node.position:
            return root
        return require_utf16_path(str(Path(root) / (side.path if side else node.rel_path)), "scope")

    # Report conflicting digests even where metadata rules out adoption.
    candidates = []
    reasons = set()
    for row in snapshot.rows[node.position + 1:node.subtree_end]:
        if row.a is not None and row.a.recorded is not None:
            candidates.append(row)
        elif row.status in ("same", "case") and row.a.kind == "file":
            reasons.add("stale")
    left = _current_rows(repository, [row.a for row in candidates])
    right = _current_rows(repository, [row.b for row in candidates])
    forward, reverse = [], []
    disagreements = 0
    for row in candidates:
        a = left.get(row.a.recorded.row_id)
        b = right.get(row.b.recorded.row_id)
        matched = row.status in ("same", "case")
        if a is None or b is None:
            if matched:
                reasons.add("stale")
            continue
        if a.attestation is not None and b.attestation is not None:
            if has_current_checksum(a) and has_current_checksum(b):
                disagreements += a.attestation.content.digest != b.attestation.content.digest
            if matched:
                reasons.add("present")
        elif not matched:
            continue
        elif can_donate(a) and can_receive(b):
            forward.append((a, b))
        elif can_donate(b) and can_receive(a):
            reverse.append((b, a))
        elif a.attestation is None and b.attestation is None:
            reasons.add("missing")
        else:
            reasons.add("unusable")
    empty_reason = None
    if not forward and not reverse:
        if "stale" in reasons:
            empty_reason = "stale"
        elif len(reasons) > 1:
            empty_reason = "mixed"
        else:
            empty_reason = next(iter(reasons), "no-match")
    review = AdoptionReview(uuid4().hex, scope(recording.request.a, folder.a),
                            scope(recording.request.b, folder.b), len(forward), len(reverse), disagreements,
                            empty_reason)
    return AdoptionSelection(review, recording.ledger_instance, tuple(forward), tuple(reverse))


def _has_unavailable_warning(scan: ScanResult) -> bool:
    return any(
        warning.code in (ScanWarningCode.ROOT_UNAVAILABLE, ScanWarningCode.VOLUME_UNAVAILABLE)
        for warning in scan.warnings
    )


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
                        or _has_unavailable_warning(scan)):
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
                        token, binding, resolution, ScanScope.full(), ctx, deps, recorder, admission,
                        phase=None if prior_large or admission.large else f"compare-{side}",
                    )
                    scan = command.scan
                    if _has_unavailable_warning(scan):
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
                        command.location_id, (file.rel_path for file in scan.files), checkpoint=ctx.checkpoint,
                    )}
                    matches: _Evidence = {}
                    for file in scan.files:
                        ctx.checkpoint()
                        matches[file.rel_path_key] = _readback(file, rows.get(file.rel_path_key), token)
                    evidence.append(matches)
                    del rows
                    scans.append(scan)
            ctx.checkpoint()
            result = merge_comparison(request.request_id, *scans, admission, tuple(evidence), self.checkpoint)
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
