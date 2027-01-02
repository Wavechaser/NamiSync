"""Pure deterministic M0 planner acceptance tests."""

from __future__ import annotations

import gc
import random
import sys
from dataclasses import dataclass, replace
from weakref import ref

import pytest

import namisync.core.review as review_module
from namisync.core.evidence import Outcome
from namisync.core.models import (
    CapabilityProfile,
    DirRecord,
    EntryKind,
    FileIdentity,
    FileRecord,
    IgnoredChildren,
    MetadataSnapshot,
    Root,
    ScanResult,
    ScanScope,
    ScanWarning,
    ScanWarningCode,
    UnsupportedReason,
    UnsupportedRecord,
    VolumeEvidence,
    VolumeId,
)
from namisync.core.pathing import PathValidationError, normalize_relative_path
from namisync.core.review import (
    PlanReviewProducerAdmission,
    ReviewFactLimitExceeded,
    _PlanReviewLimitSignal,
)
from namisync.core.scalars import MAX_SIGNED_64
from namisync.core.planning import (
    Assignment,
    BlockedReason,
    DeletionPolicy,
    DestinationAssignment,
    FilterSet,
    IdentityDestinationPolicy,
    MappingPair,
    MappingSnapshot,
    OperationKind,
    OperationReason,
    PlanOperation,
    PreservationPolicy,
    SyncOptions,
    calculate_required_bytes,
    canonical_json_bytes,
    deterministic_operation_id,
    plan_projection,
    policy_fingerprint,
)
from namisync.modules.planner import plan, snapshot_plan_options
from namisync.workflows.selection import ExclusionReason, derive_execution_selection


META = MetadataSnapshot(0, 100)
SOURCE_VOLUME = VolumeId("SRC", "NTFS")
TARGET_VOLUME = VolumeId("DST", "NTFS")


class _PrivatePlannerFrameValue:
    pass


def _raise_with_private_planner_frame(
    error: BaseException,
    references: list[ref[_PrivatePlannerFrameValue]],
) -> None:
    private = _PrivatePlannerFrameValue()
    references.append(ref(private))
    raise error


def _profile(*, hardlinks: bool = True, stable: bool = True, granularity: int = 100) -> CapabilityProfile:
    return CapabilityProfile("NTFS" if stable else "exFAT", granularity, stable, None, 32767, False, hardlinks)


def _file(
    path: str,
    *,
    size: int = 10,
    mtime: int = 1_000,
    identity: FileIdentity | None = None,
    nlink: int = 1,
) -> FileRecord:
    return FileRecord(path, normalize_relative_path(path), size, mtime, identity, nlink, META)


def _dir(path: str, *, mtime: int = 500, identity: FileIdentity | None = None) -> DirRecord:
    return DirRecord(
        path,
        normalize_relative_path(path, allow_root=True),
        mtime,
        META,
        identity,
    )


def _unsupported(path: str) -> UnsupportedRecord:
    return UnsupportedRecord(path, normalize_relative_path(path), UnsupportedReason.PLACEHOLDER, EntryKind.FILE)


def _scan(
    root_id: str,
    volume: VolumeId,
    *,
    files: tuple[FileRecord, ...] = (),
    directories: tuple[DirRecord, ...] = (),
    unsupported: tuple[UnsupportedRecord, ...] = (),
    profile: CapabilityProfile | None = None,
    complete: bool = True,
) -> ScanResult:
    return ScanResult(
        Root(fr"C:\{root_id}", root_id),
        volume,
        VolumeEvidence(device_id=volume.serial),
        profile or _profile(),
        files,
        (_dir(""), *directories),
        unsupported,
        (),
        ScanScope.full(),
        complete,
    )


def _plan(
    source: ScanResult,
    target: ScanResult,
    *,
    correspondence: MappingSnapshot | None = None,
    options: SyncOptions | None = None,
):
    return plan(
        source,
        target,
        correspondence or MappingSnapshot.empty(source.volume_id, target.volume_id),
        options or SyncOptions(),
    )


def _mutations(result) -> list[PlanOperation]:
    return [operation for operation in result.operations if operation.kind is not OperationKind.NOOP]


def test_repeated_serialization_and_randomized_input_order_are_byte_identical() -> None:
    files = [_file("b.txt", size=2), _file("A.txt", size=1), _file(r"folder\c.txt", size=3)]
    directories = [_dir("folder")]
    baseline = None
    randomizer = random.Random(9182)
    for _ in range(20):
        randomizer.shuffle(files)
        source = _scan("source", SOURCE_VOLUME, files=tuple(files), directories=tuple(reversed(directories)))
        target = _scan("target", TARGET_VOLUME)
        serialized = canonical_json_bytes(plan_projection(_plan(source, target)))
        baseline = serialized if baseline is None else baseline
        assert serialized == baseline


def test_nested_empty_directories_are_explicit_parent_first_and_rerun_has_no_mutation() -> None:
    source = _scan("source", SOURCE_VOLUME, directories=(_dir("a"), _dir(r"a\b"), _dir(r"a\b\c")))
    target = _scan("target", TARGET_VOLUME)
    first = _plan(source, target)
    mkdirs = [operation for operation in first.operations if operation.kind is OperationKind.MKDIR]
    assert [operation.target_rel_path for operation in mkdirs] == ["a", r"a\b", r"a\b\c"]
    assert mkdirs[0].dependencies == ()
    assert mkdirs[1].dependencies == (mkdirs[0].op_id,)
    assert mkdirs[2].dependencies == (mkdirs[1].op_id,)
    assert all(operation.metadata == META for operation in mkdirs)

    converged_target = _scan("target", TARGET_VOLUME, directories=(_dir("a"), _dir(r"a\b"), _dir(r"a\b\c")))
    assert _mutations(_plan(source, converged_target)) == []


def test_file_depends_on_nearest_explicit_parent_directory() -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file(r"a\b\file.bin"), _file(r"a\other.bin")),
        directories=(_dir("a"), _dir(r"a\b")),
    )
    result = _plan(source, _scan("target", TARGET_VOLUME))
    operations = {operation.target_rel_path: operation for operation in result.operations}
    assert operations[r"a\b\file.bin"].dependencies == (operations[r"a\b"].op_id,)
    assert operations[r"a\b"].dependencies == (operations["a"].op_id,)
    assert operations[r"a\other.bin"].dependencies is operations[r"a\b"].dependencies
    for record in (*source.directories[1:], *source.files):
        operation = operations[record.rel_path]
        assert operation.source_expected == record.stat
        assert operation.intended is operation.source_expected


def test_source_directory_requires_every_ancestor_like_a_file_parent() -> None:
    # The source lists a\b\c but not its ancestors. Each ancestor is required,
    # so target a is kept rather than cleaned up under the new a\b, and a\b is
    # an explicit mkdir that a\b\c depends on. Like a file parent with no
    # source record, that mkdir is blocked.
    source = _scan("source", SOURCE_VOLUME, directories=(_dir(r"a\b\c"),))
    target = _scan("target", TARGET_VOLUME, directories=(_dir("a"),))
    result = _plan(source, target)
    operations = {operation.target_rel_path: operation for operation in result.operations}
    assert set(operations) == {r"a\b", r"a\b\c"}
    assert operations[r"a\b"].kind is OperationKind.MKDIR
    assert operations[r"a\b"].blocked_reason is BlockedReason.DESTINATION_COLLISION
    assert operations[r"a\b\c"].dependencies == (operations[r"a\b"].op_id,)


def test_parent_cleanup_depends_on_every_case_colliding_child_cleanup() -> None:
    # p\X and p\x share a key but are distinct children of p by exact parent
    # spelling. p's cleanup must wait for both; P\x shares the key too but
    # its parent spelling is P, so p does not depend on it.
    target = _scan(
        "target",
        TARGET_VOLUME,
        directories=(_dir("p"), _dir(r"p\X"), _dir(r"p\x"), _dir("P"), _dir(r"P\x")),
    )
    result = _plan(_scan("source", SOURCE_VOLUME), target)
    cleanups = {
        operation.target_rel_path: operation
        for operation in result.operations
        if operation.reason is OperationReason.DIRECTORY_CLEANUP
    }
    assert set(cleanups) == {"p", r"p\X", r"p\x", "P", r"P\x"}
    assert cleanups["p"].dependencies == tuple(sorted((cleanups[r"p\X"].op_id, cleanups[r"p\x"].op_id)))
    assert cleanups["P"].dependencies == (cleanups[r"P\x"].op_id,)


def test_same_plan_removals_enable_dependency_ordered_directory_cleanup() -> None:
    source = _scan("source", SOURCE_VOLUME)
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file(r"obsolete\file.bin", identity=FileIdentity("DST", 4)),),
        directories=(_dir("obsolete"),),
    )
    result = _plan(source, target)
    trash = next(operation for operation in result.operations if operation.kind is OperationKind.TRASH)
    cleanup = next(
        operation
        for operation in result.operations
        if operation.kind is OperationKind.DELETE and operation.target_expected.kind is EntryKind.DIRECTORY
    )
    assert trash.op_id in cleanup.dependencies


@pytest.mark.parametrize("ignored", [IgnoredChildren.OTHER, IgnoredChildren.TRASH])
def test_ignored_child_keeps_its_directory_and_ancestors_only(ignored: IgnoredChildren) -> None:
    target = _scan(
        "target",
        TARGET_VOLUME,
        directories=(
            _dir("old"),
            replace(_dir(r"old\kept"), ignored_children=ignored),
            _dir(r"old\kept\empty"),
        ),
        files=(_file(r"old\kept\obsolete.bin"),),
    )
    result = _plan(_scan("source", SOURCE_VOLUME), target)
    assert [(op.kind, op.target_rel_path) for op in result.operations] == [
        (OperationKind.TRASH, r"old\kept\obsolete.bin"),
        (OperationKind.DELETE, r"old\kept\empty"),
    ]


def test_cleanup_blocker_blocks_only_its_ancestors_not_a_same_key_directory() -> None:
    # An entry blocks the directories above it, never a directory whose key
    # equals its own: x\D is cleaned beside unsupported x\d, while x is kept.
    target = _scan(
        "target",
        TARGET_VOLUME,
        directories=(_dir("x"), _dir(r"x\D")),
        unsupported=(_unsupported(r"x\d"),),
    )
    result = _plan(_scan("source", SOURCE_VOLUME), target)
    cleaned = [
        operation.target_rel_path
        for operation in result.operations
        if operation.reason is OperationReason.DIRECTORY_CLEANUP
    ]
    assert cleaned == [r"x\D"]


def _plan_call_events(
    source: ScanResult,
    target: ScanResult,
    correspondence: MappingSnapshot | None = None,
    reason: OperationReason = OperationReason.DIRECTORY_CLEANUP,
) -> tuple[int, int]:
    """Count Python call events and operations of one reason in one plan."""

    if correspondence is None:
        correspondence = MappingSnapshot.empty(source.volume_id, target.volume_id)
    options = SyncOptions(deletion_policy=DeletionPolicy.TRASH)
    calls = 0

    def count(frame, event, arg) -> None:
        nonlocal calls
        if event == "call":
            calls += 1

    previous = sys.getprofile()
    sys.setprofile(count)
    try:
        result = plan(source, target, correspondence, options)
    finally:
        sys.setprofile(previous)
    counted = sum(operation.reason is reason for operation in result.operations)
    return calls, counted


def _empty_directory_trees(families: int) -> tuple[ScanResult, ScanResult]:
    """Target-only nested and sibling directories under one shared parent."""

    directories = [_dir("all")]
    for index in range(families):
        top = rf"all\e{index:05d}"
        directories += [_dir(top), _dir(rf"{top}\a"), _dir(rf"{top}\a\b"), _dir(rf"{top}\c")]
    return (
        _scan("source", SOURCE_VOLUME),
        _scan("target", TARGET_VOLUME, directories=tuple(directories)),
    )


def _grouped_disjoint_trees(files: int) -> tuple[ScanResult, ScanResult]:
    """Disjoint source and target files, one directory per 50 files, nested."""

    def side(tag: str, volume: VolumeId) -> ScanResult:
        groups = [rf"level00\{tag}dir{index:05d}" for index in range(files // 50)]
        return _scan(
            tag,
            volume,
            files=tuple(
                _file(rf"{groups[index % len(groups)]}\{tag}{index:06d}.dat")
                for index in range(files)
            ),
            directories=tuple(_dir(path) for path in ("level00", *groups)),
        )

    return side("s", SOURCE_VOLUME), side("t", TARGET_VOLUME)


@pytest.mark.parametrize(
    ("fixture", "size", "cleanups"),
    (
        (_empty_directory_trees, 50, lambda size: 4 * size + 1),
        (_grouped_disjoint_trees, 500, lambda size: size // 50),
    ),
    ids=("empty-directories", "grouped-disjoint"),
)
def test_directory_cleanup_call_events_grow_linearly(fixture, size: int, cleanups) -> None:
    # Cleanup once rescanned every target record per directory: quadratic
    # growth multiplies these counts by about 16 at four times the size.
    small, small_cleanups = _plan_call_events(*fixture(size))
    large, large_cleanups = _plan_call_events(*fixture(4 * size))

    assert (small_cleanups, large_cleanups) == (cleanups(size), cleanups(4 * size))
    assert large <= 5 * small, (small, large)


def _renamed_trees(size: int, noops_per_rename: int = 0):
    """Each of ``size`` source files is unmatched at its desired name and has
    one stored pair to an existing target file; ``noops_per_rename`` paired
    no-ops per rename grow the stored pairs beyond the unmatched sources."""

    pairs = []
    source_files = []
    target_files = []
    for index in range(size * (1 + noops_per_rename)):
        renamed = index < size
        name = f"{'n' if renamed else 'k'}{index:06d}.dat"
        old_name = f"o{index:06d}.dat" if renamed else name
        source_identity = FileIdentity("SRC", index + 1)
        target_identity = FileIdentity("DST", index + 1)
        source_files.append(_file(name, identity=source_identity))
        target_files.append(_file(old_name, identity=target_identity))
        pairs.append(
            MappingPair(
                normalize_relative_path(name),
                old_name,
                normalize_relative_path(old_name),
                source_identity,
                target_identity,
            )
        )
    return (
        _scan("source", SOURCE_VOLUME, files=tuple(source_files)),
        _scan("target", TARGET_VOLUME, files=tuple(target_files)),
        MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, tuple(pairs)),
    )


@pytest.mark.parametrize(
    ("size", "noops_per_rename"),
    ((300, 0), (100, 9)),
    ids=("pairs-equal-unmatched", "paired-noops"),
)
def test_rename_search_call_events_grow_linearly(size: int, noops_per_rename: int) -> None:
    # The pair search once scanned every stored pair per unmatched source:
    # quadratic growth multiplies these counts by about 16 at four times the
    # size, diluted by the linear planning cost at these sizes to above 6.
    small, small_moves = _plan_call_events(
        *_renamed_trees(size, noops_per_rename), reason=OperationReason.IDENTITY_RENAME
    )
    large, large_moves = _plan_call_events(
        *_renamed_trees(4 * size, noops_per_rename), reason=OperationReason.IDENTITY_RENAME
    )

    assert (small_moves, large_moves) == (size, 4 * size)
    assert large <= 5 * small, (small, large)


def test_additive_keeps_target_only_entries_and_mirror_requires_internal_authorization() -> None:
    source = _scan("source", SOURCE_VOLUME)
    target = _scan("target", TARGET_VOLUME, files=(_file("old.bin"),))
    additive = _plan(source, target, options=SyncOptions(deletion_policy=DeletionPolicy.ADDITIVE))
    assert not _mutations(additive)
    with pytest.raises(ValueError, match="internal authorization"):
        SyncOptions(deletion_policy=DeletionPolicy.MIRROR)
    mirror = _plan(
        source,
        target,
        options=SyncOptions(deletion_policy=DeletionPolicy.MIRROR, internal_mirror_authorized=True),
    )
    assert [operation.kind for operation in _mutations(mirror)] == [OperationKind.DELETE]


def test_persisted_paired_noop_evidence_enables_move_and_empty_correspondence_does_not() -> None:
    source_identity = FileIdentity("SRC", 10)
    target_identity = FileIdentity("DST", 20)
    source = _scan("source", SOURCE_VOLUME, files=(_file("new.bin", identity=source_identity),))
    target = _scan("target", TARGET_VOLUME, files=(_file("old.bin", identity=target_identity),))
    pair = MappingPair(
        normalize_relative_path("old.bin"),
        "old.bin",
        normalize_relative_path("old.bin"),
        source_identity,
        target_identity,
    )
    correspondence = MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, (pair,))

    moved = _plan(source, target, correspondence=correspondence)
    move = next(operation for operation in moved.operations if operation.kind is OperationKind.MOVE)
    assert move.target_rel_path == "new.bin"
    assert move.prior_target_rel_path == "old.bin"
    assert move.source_expected == source.files[0].stat
    assert move.intended is move.source_expected
    assert move.prior_target_expected == target.files[0].stat
    assert move.content_bytes == 0

    without_evidence = _plan(source, target)
    assert OperationKind.MOVE not in {operation.kind for operation in without_evidence.operations}


@pytest.mark.parametrize(
    "source_file,source_profile,target_file,correspondence_override",
    [
        (_file("new.bin", identity=None), _profile(stable=False), _file("old.bin", identity=FileIdentity("DST", 2)), None),
        (_file("new.bin", identity=FileIdentity("SRC", 1), nlink=2), _profile(), _file("old.bin", identity=FileIdentity("DST", 2)), None),
        (_file("new.bin", identity=FileIdentity("SRC", 1)), _profile(), _file("old.bin", identity=FileIdentity("DST", 2), nlink=2), None),
        (_file("new.bin", identity=FileIdentity("OTHER", 1)), _profile(), _file("old.bin", identity=FileIdentity("DST", 2)), None),
        (_file("new.bin", identity=FileIdentity("SRC", 1)), _profile(), _file("old.bin", identity=FileIdentity("DST", 2)), "cross"),
    ],
)
def test_unstable_multilink_and_cross_location_cases_emit_no_move(
    source_file: FileRecord,
    source_profile: CapabilityProfile,
    target_file: FileRecord,
    correspondence_override: str | None,
) -> None:
    source = _scan("source", SOURCE_VOLUME, files=(source_file,), profile=source_profile)
    target = _scan("target", TARGET_VOLUME, files=(target_file,))
    identity = source_file.file_identity or FileIdentity("SRC", 99)
    pair = MappingPair("OLD.BIN", "old.bin", "OLD.BIN", identity, target_file.file_identity)
    source_volume = VolumeId("OTHER", "NTFS") if correspondence_override else SOURCE_VOLUME
    correspondence = MappingSnapshot(source_volume, TARGET_VOLUME, (pair,))
    result = _plan(source, target, correspondence=correspondence)
    assert not any(operation.kind in {OperationKind.MOVE, OperationKind.MOVE_UPDATE} for operation in result.operations)


def test_directory_rename_decomposes_to_mkdir_file_move_and_dependent_cleanup() -> None:
    source_identity = FileIdentity("SRC", 7)
    target_identity = FileIdentity("DST", 8)
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file(r"new\file.bin", identity=source_identity),),
        directories=(_dir("new"),),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file(r"old\file.bin", identity=target_identity),),
        directories=(_dir("old"),),
    )
    pair = MappingPair("OLD\\FILE.BIN", r"old\file.bin", "OLD\\FILE.BIN", source_identity, target_identity)
    result = _plan(source, target, correspondence=MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, (pair,)))
    mkdir = next(operation for operation in result.operations if operation.kind is OperationKind.MKDIR)
    move = next(operation for operation in result.operations if operation.kind is OperationKind.MOVE)
    cleanup = next(operation for operation in result.operations if operation.reason.value == "directory_cleanup")
    assert move.dependencies == (mkdir.op_id,)
    assert move.op_id in cleanup.dependencies
    assert result.required_bytes == 0


def test_move_update_is_one_composite_operation_and_capacity_counts_backup_when_needed() -> None:
    source_identity = FileIdentity("SRC", 7)
    target_identity = FileIdentity("DST", 8)
    source = _scan("source", SOURCE_VOLUME, files=(_file("new.bin", size=20, mtime=2_000, identity=source_identity),))
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file("old.bin", size=10, mtime=1_000, identity=target_identity),),
        profile=_profile(hardlinks=False),
    )
    pair = MappingPair("OLD.BIN", "old.bin", "OLD.BIN", source_identity, target_identity)
    result = _plan(source, target, correspondence=MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, (pair,)))
    composites = [operation for operation in result.operations if operation.kind is OperationKind.MOVE_UPDATE]
    assert len(composites) == 1
    assert result.required_bytes == 30


@pytest.mark.parametrize("ignored", [IgnoredChildren.OTHER, IgnoredChildren.TRASH])
def test_nested_trash_file_only_conflicts_with_ignored_trash_directory(ignored: IgnoredChildren) -> None:
    source = _scan(
        "source", SOURCE_VOLUME, files=(_file(r"old\.SyncTrash"),), directories=(_dir("old"),)
    )
    target = _scan(
        "target", TARGET_VOLUME, directories=(replace(_dir("OLD"), ignored_children=ignored),)
    )
    (operation,) = _plan(source, target).operations
    assert operation.kind is OperationKind.COPY
    assert operation.blocked_reason is (
        BlockedReason.TYPE_COLLISION if ignored is IgnoredChildren.TRASH else None
    )


def test_ignored_source_trash_blocks_target_file_removal_and_identity_move() -> None:
    source_id = FileIdentity("SRC", 7)
    target_id = FileIdentity("DST", 8)
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file("new.bin", identity=source_id),),
        directories=(replace(_dir("old"), ignored_children=IgnoredChildren.TRASH),),
    )
    old = _file(r"OLD\.SyncTrash", identity=target_id)
    target = _scan("target", TARGET_VOLUME, files=(old,), directories=(_dir("OLD"),))
    pair = MappingPair(old.rel_path_key, old.rel_path, old.rel_path_key, source_id, target_id)
    result = _plan(source, target, correspondence=MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, (pair,)))
    copy, collision = result.operations
    assert copy.kind is OperationKind.COPY and copy.target_rel_path == "new.bin"
    assert collision.kind is OperationKind.NOOP
    assert collision.target_rel_path == old.rel_path
    assert collision.target_expected == old.stat
    assert collision.blocked_reason is BlockedReason.TYPE_COLLISION
    assert derive_execution_selection(result).selection == frozenset({copy.op_id})

    filtered = _plan(source, target, options=SyncOptions(filters=FilterSet((r"*\.synctrash",))))
    assert filtered.operations == (copy,)


def test_case_type_and_unsupported_conflicts_are_blocked_while_independent_work_remains_ready() -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file("Foo.txt"), _file("foo.TXT"), _file("independent.bin"), _file("occupied")),
        unsupported=(_unsupported("cloud.bin"),),
    )
    target = _scan("target", TARGET_VOLUME, directories=(_dir("occupied"),))
    result = _plan(source, target)
    blocked = [operation for operation in result.operations if operation.blocked]
    assert {operation.blocked_reason for operation in blocked} >= {
        BlockedReason.CASE_COLLISION,
        BlockedReason.TYPE_COLLISION,
        BlockedReason.UNSUPPORTED,
    }
    independent = next(operation for operation in result.operations if operation.target_rel_path == "independent.bin")
    assert independent.kind is OperationKind.COPY
    assert not independent.blocked


@pytest.mark.parametrize(
    ("deletion_policy", "removal_kind"),
    [
        (DeletionPolicy.TRASH, OperationKind.TRASH),
        (DeletionPolicy.MIRROR, OperationKind.DELETE),
    ],
)
def test_blocked_parent_type_collision_keeps_raw_removal_intent_but_defers_execution(
    deletion_policy: DeletionPolicy,
    removal_kind: OperationKind,
) -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file(r"parent\child.bin"),),
        directories=(_dir("parent"),),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file("parent"), _file("unrelated.bin")),
    )
    result = _plan(
        source,
        target,
        options=SyncOptions(
            deletion_policy=deletion_policy,
            internal_mirror_authorized=deletion_policy is DeletionPolicy.MIRROR,
        ),
    )

    blocked = next(
        operation
        for operation in result.operations
        if operation.target_rel_path == "parent" and operation.blocked
    )
    blocking_removal = next(
        operation
        for operation in result.operations
        if operation.target_rel_path == "parent" and operation.kind is removal_kind
    )
    unrelated_removal = next(
        operation
        for operation in result.operations
        if operation.target_rel_path == "unrelated.bin"
        and operation.kind is removal_kind
    )
    decision = derive_execution_selection(result)
    exclusions = {item.op_id: item for item in decision.exclusions}
    child = next(
        operation
        for operation in result.operations
        if operation.target_rel_path == r"parent\child.bin"
    )

    assert blocked.blocked_reason is BlockedReason.TYPE_COLLISION
    assert child.kind is OperationKind.COPY
    assert child.blocked_reason is BlockedReason.BLOCKED_DEPENDENCY
    assert blocked.op_id in child.dependencies
    assert child.op_id not in decision.selection
    assert exclusions[child.op_id].outcome is Outcome.BLOCKED
    assert exclusions[child.op_id].reason == BlockedReason.BLOCKED_DEPENDENCY.value
    assert blocking_removal.op_id not in decision.selection
    assert exclusions[blocking_removal.op_id].outcome is Outcome.DEFERRED
    assert (
        exclusions[blocking_removal.op_id].reason
        == ExclusionReason.BLOCKED_CORRESPONDENCE
    )
    assert unrelated_removal.op_id in decision.selection


@pytest.mark.parametrize(
    ("deletion_policy", "removal_kind"),
    [
        (DeletionPolicy.TRASH, OperationKind.TRASH),
        (DeletionPolicy.MIRROR, OperationKind.DELETE),
    ],
)
def test_source_unsupported_file_keeps_raw_removal_intent_but_defers_execution(
    deletion_policy: DeletionPolicy,
    removal_kind: OperationKind,
) -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        unsupported=(_unsupported("cloud.bin"),),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file("cloud.bin"), _file("unrelated.bin")),
    )
    result = _plan(
        source,
        target,
        options=SyncOptions(
            deletion_policy=deletion_policy,
            internal_mirror_authorized=deletion_policy is DeletionPolicy.MIRROR,
        ),
    )

    blocked = next(
        operation
        for operation in result.operations
        if operation.target_rel_path == "cloud.bin" and operation.blocked
    )
    matching_removal = next(
        operation
        for operation in result.operations
        if operation.target_rel_path == "cloud.bin" and operation.kind is removal_kind
    )
    unrelated_removal = next(
        operation
        for operation in result.operations
        if operation.target_rel_path == "unrelated.bin"
        and operation.kind is removal_kind
    )
    decision = derive_execution_selection(result)
    exclusions = {item.op_id: item for item in decision.exclusions}

    assert result.source_complete
    assert blocked.kind is OperationKind.NOOP
    assert blocked.reason is OperationReason.UNSUPPORTED
    assert blocked.blocked_reason is BlockedReason.UNSUPPORTED
    assert matching_removal.op_id not in decision.selection
    assert exclusions[matching_removal.op_id].outcome is Outcome.DEFERRED
    assert (
        exclusions[matching_removal.op_id].reason
        == ExclusionReason.BLOCKED_CORRESPONDENCE
    )
    assert unrelated_removal.op_id in decision.selection


@pytest.mark.parametrize("side", ("target", "source"))
def test_unsupported_folder_withholds_its_whole_subtree_on_either_side(
    side: str,
) -> None:
    # The scanner records a folder it cannot represent and does not list its
    # contents. No operation at or below it runs from either side, including
    # the other side's apparently one-sided entries; other work stays runnable.
    far = UnsupportedRecord(
        "far", "FAR", UnsupportedReason.UNKNOWN_TYPE, EntryKind.DIRECTORY
    )
    if side == "target":
        source = _scan(
            "source",
            SOURCE_VOLUME,
            files=(_file("keep.bin"), _file(r"far\clash.bin")),
            directories=(_dir("far"),),
        )
        target = _scan("target", TARGET_VOLUME, unsupported=(far,), complete=False)
    else:
        source = _scan(
            "source", SOURCE_VOLUME, files=(_file("keep.bin"),),
            unsupported=(far,), complete=False,
        )
        target = _scan(
            "target",
            TARGET_VOLUME,
            files=(_file(r"far\user.bin"),),
            directories=(_dir("far"),),
        )
    result = _plan(
        source, target, options=SyncOptions(deletion_policy=DeletionPolicy.TRASH)
    )
    decision = derive_execution_selection(result)
    exclusions = {item.op_id: item for item in decision.exclusions}

    assert [
        (operation.target_rel_path, operation.blocked_reason)
        for operation in result.operations
        if operation.blocked
    ] == [("far", BlockedReason.UNSUPPORTED)]
    subtree = {
        operation.kind: operation
        for operation in result.operations
        if not operation.blocked
        and (operation.target_rel_path + "\\").startswith("far\\")
    }
    assert set(subtree) == (
        {OperationKind.MKDIR, OperationKind.COPY}
        if side == "target"
        else {OperationKind.TRASH, OperationKind.DELETE}
    )
    assert all(
        exclusions[operation.op_id].reason
        == ExclusionReason.BLOCKED_CORRESPONDENCE
        for operation in subtree.values()
    )
    [keep] = [
        operation
        for operation in result.operations
        if operation.target_rel_path == "keep.bin"
    ]
    assert keep.kind is OperationKind.COPY
    assert keep.op_id in decision.selection


@pytest.mark.parametrize(
    ("target_mtime", "expected_kind", "expected_bytes"),
    [
        (1_000, OperationKind.NOOP, 0),
        (2_000, OperationKind.UPDATE, 10),
    ],
)
def test_case_only_file_mismatch_is_advisory_without_suppressing_content_work(
    target_mtime: int,
    expected_kind: OperationKind,
    expected_bytes: int,
) -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file("KEEP.txt", mtime=1_000),),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file("keep.txt", mtime=target_mtime),),
    )

    result = _plan(source, target)

    operation = next(item for item in result.operations if item.source_rel_path == "KEEP.txt")
    assert operation.kind is expected_kind
    assert operation.target_rel_path == "keep.txt"
    assert operation.source_expected == source.files[0].stat
    assert operation.intended is operation.source_expected
    assert operation.target_expected == target.files[0].stat
    assert operation.target_expected is not operation.source_expected
    assert operation.reason is OperationReason.CASE_MISMATCH
    assert operation.blocked_reason is None
    assert operation.content_bytes == expected_bytes


def test_source_casing_propagation_is_opt_in_and_plans_zero_byte_recase() -> None:
    source_record = _file("KEEP.txt", identity=FileIdentity("SRC", 1))
    target_record = _file("keep.txt", identity=FileIdentity("DST", 2))
    source = _scan("source", SOURCE_VOLUME, files=(source_record,))
    target = _scan("target", TARGET_VOLUME, files=(target_record,))

    result = _plan(
        source,
        target,
        options=SyncOptions(propagate_source_casing=True),
    )

    operation = result.operations[0]
    assert operation.kind is OperationKind.RECASE
    assert operation.target_rel_path == "KEEP.txt"
    assert operation.prior_target_rel_path == "keep.txt"
    assert operation.source_expected == source_record.stat
    assert operation.target_expected == target_record.stat
    assert operation.prior_target_expected is operation.target_expected
    assert operation.intended is operation.target_expected
    assert operation.reason is OperationReason.CASE_MISMATCH
    assert not operation.blocked
    assert operation.content_bytes == 0
    assert result.required_bytes == 0
    assert policy_fingerprint(SyncOptions()) != policy_fingerprint(
        SyncOptions(propagate_source_casing=True)
    )


def test_source_casing_propagation_keeps_required_content_update() -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file("KEEP.txt", mtime=2_000),),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file("keep.txt", mtime=1_000),),
    )

    result = _plan(
        source,
        target,
        options=SyncOptions(propagate_source_casing=True),
    )

    operation = result.operations[0]
    assert operation.kind is OperationKind.UPDATE
    assert operation.target_rel_path == "KEEP.txt"
    assert operation.prior_target_rel_path is None
    assert operation.reason is OperationReason.CASE_MISMATCH
    assert operation.content_bytes == 10


def test_case_only_directory_mismatch_does_not_block_descendant_content() -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file(r"Folder\child.txt"),),
        directories=(_dir("Folder"),),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file(r"folder\child.txt"),),
        directories=(_dir("folder"),),
    )

    result = _plan(source, target)

    child = next(
        item
        for item in result.operations
        if item.source_rel_path == r"Folder\child.txt"
    )
    assert child.kind is OperationKind.NOOP
    assert child.target_rel_path == r"folder\child.txt"
    assert child.reason is OperationReason.CASE_MISMATCH
    assert not child.blocked

    propagation_result = _plan(
        source,
        target,
        options=SyncOptions(propagate_source_casing=True),
    )
    propagation_child = next(
        item
        for item in propagation_result.operations
        if item.source_rel_path == r"Folder\child.txt"
    )
    assert propagation_child.kind is OperationKind.NOOP
    assert propagation_child.target_rel_path == r"folder\child.txt"


@pytest.mark.parametrize(
    ("target_mtime", "expected_kind"),
    [
        (1_000, OperationKind.NOOP),
        (2_000, OperationKind.UPDATE),
    ],
)
def test_unicode_normalization_mismatch_is_advisory_and_preserves_target_spelling(
    target_mtime: int,
    expected_kind: OperationKind,
) -> None:
    source_name = "caf\u00e9.txt"
    target_name = "cafe\u0301.txt"
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file(source_name, mtime=1_000),),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file(target_name, mtime=target_mtime),),
    )

    result = _plan(source, target)

    assert len(result.operations) == 1
    operation = result.operations[0]
    assert operation.kind is expected_kind
    assert operation.source_rel_path == source_name
    assert operation.target_rel_path == target_name
    assert operation.reason is OperationReason.UNICODE_NORMALIZATION_MISMATCH
    assert not operation.blocked


def test_unicode_normalization_advisory_does_not_steal_an_exact_match() -> None:
    composed = "caf\u00e9.txt"
    decomposed = "cafe\u0301.txt"
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file(composed), _file(decomposed)),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file(decomposed),),
    )

    result = _plan(source, target)

    operations = {item.source_rel_path: item for item in result.operations}
    assert operations[composed].kind is OperationKind.COPY
    assert operations[composed].reason is OperationReason.SOURCE_ONLY
    assert operations[decomposed].kind is OperationKind.NOOP
    assert operations[decomposed].reason is OperationReason.METADATA_MATCH


def test_incomplete_scans_remain_reviewable_but_are_snapshotted_unexecutable() -> None:
    result = _plan(
        _scan("source", SOURCE_VOLUME, files=(_file("a.bin"),), complete=False),
        _scan("target", TARGET_VOLUME, complete=False),
    )
    assert result.operations
    assert not result.source_complete
    assert not result.target_complete


def test_capacity_formula_counts_every_update_and_no_hardlink_backup() -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file("a.bin", size=20, mtime=2_000), _file("b.bin", size=40, mtime=2_000)),
    )
    target_files = (_file("a.bin", size=10), _file("b.bin", size=30))
    no_hardlinks = _plan(
        source,
        _scan("target", TARGET_VOLUME, files=target_files, profile=_profile(hardlinks=False)),
    )
    hardlinks = _plan(
        source,
        _scan("target", TARGET_VOLUME, files=target_files, profile=_profile(hardlinks=True)),
    )
    assert no_hardlinks.required_bytes == 100
    assert hardlinks.required_bytes == 60
    selected = [operation for operation in no_hardlinks.operations if operation.target_rel_path == "a.bin"]
    assert calculate_required_bytes(selected, target_profile=no_hardlinks.target_profile, trash_on_update=True) == 30


def test_unrepresentable_plan_logical_bytes_refuse_before_plan_publication() -> None:
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(
            _file("maximum.bin", size=MAX_SIGNED_64),
            _file("overflow.bin", size=1),
        ),
    )

    with pytest.raises(_PlanReviewLimitSignal) as caught:
        _plan(source, _scan("target", TARGET_VOLUME))

    assert caught.value.fact == ReviewFactLimitExceeded.plan_logical_bytes()


def test_filters_apply_symmetrically_and_snapshot_without_target_only_deletion() -> None:
    filters = FilterSet(("*.tmp",))
    source = _scan("source", SOURCE_VOLUME, files=(_file("source.tmp"), _file("keep.bin")))
    target = _scan("target", TARGET_VOLUME, files=(_file("target.tmp"),))
    result = _plan(source, target, options=SyncOptions(filters=filters))
    assert result.filter_snapshot == filters
    paths = {operation.target_rel_path for operation in result.operations}
    assert "source.tmp" not in paths
    assert "target.tmp" not in paths
    assert "keep.bin" in paths


def test_excluded_subtrees_and_empty_target_directories_are_never_planned_as_missing() -> None:
    filters = FilterSet(("excluded",))
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file(r"excluded\source.bin"),),
        directories=(_dir("excluded"),),
    )
    target = _scan("target", TARGET_VOLUME, directories=(_dir("excluded"),))
    result = _plan(source, target, options=SyncOptions(filters=filters))
    assert _mutations(result) == []


def test_coarse_timestamp_granularity_produces_metadata_noop() -> None:
    coarse = _profile(stable=False, granularity=2_000_000_000)
    source = _scan("source", SOURCE_VOLUME, files=(_file("same.bin", mtime=3_000_000_000),), profile=coarse)
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(_file("same.bin", mtime=1_000_000_000, identity=FileIdentity("DST", 2)),),
        profile=coarse,
    )
    assert [operation.kind for operation in _plan(source, target).operations] == [OperationKind.NOOP]


@pytest.mark.parametrize(
    "managed_attribute", (0x00000001, 0x00000002, 0x00000004, 0x00002000)
)
def test_managed_attribute_change_plans_update_without_mtime_change(
    managed_attribute: int,
) -> None:
    source_file = replace(
        _file("same.bin"),
        metadata=MetadataSnapshot(managed_attribute, META.created_ns),
    )
    target_file = _file("same.bin", identity=FileIdentity("DST", 2))
    source = _scan("source", SOURCE_VOLUME, files=(source_file,))
    target = _scan("target", TARGET_VOLUME, files=(target_file,))

    operations = _plan(source, target).operations

    assert [operation.kind for operation in operations] == [OperationKind.UPDATE]
    assert operations[0].reason is OperationReason.METADATA_CHANGED
    assert operations[0].metadata == source_file.metadata
    assert operations[0].content_bytes == source_file.size


@pytest.mark.parametrize("unmanaged_attribute", (0x00000020, 0x00000100))
def test_unmanaged_attribute_change_remains_noop_with_full_observation(
    unmanaged_attribute: int,
) -> None:
    source_file = _file("same.bin")
    target_file = replace(
        _file("same.bin", identity=FileIdentity("DST", 2)),
        metadata=MetadataSnapshot(unmanaged_attribute, META.created_ns),
    )

    operations = _plan(
        _scan("source", SOURCE_VOLUME, files=(source_file,)),
        _scan("target", TARGET_VOLUME, files=(target_file,)),
    ).operations

    assert [operation.kind for operation in operations] == [OperationKind.NOOP]
    assert operations[0].reason is OperationReason.METADATA_MATCH
    assert operations[0].intended == source_file.stat
    assert operations[0].target_expected == target_file.stat


def test_duplicate_identity_and_ambiguous_prior_correspondence_disable_move() -> None:
    identity = FileIdentity("SRC", 11)
    target_identity = FileIdentity("DST", 22)
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(_file("new-a.bin", identity=identity), _file("new-b.bin", identity=identity)),
    )
    target = _scan("target", TARGET_VOLUME, files=(_file("old.bin", identity=target_identity),))
    pair = MappingPair("OLD.BIN", "old.bin", "OLD.BIN", identity, target_identity)
    duplicate = _plan(source, target, correspondence=MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, (pair,)))
    assert not any(operation.kind in {OperationKind.MOVE, OperationKind.MOVE_UPDATE} for operation in duplicate.operations)

    unique_source = _scan("source", SOURCE_VOLUME, files=(_file("new.bin", identity=identity),))
    duplicate_target = _scan(
        "target",
        TARGET_VOLUME,
        files=(
            _file("old.bin", identity=target_identity),
            _file("other.bin", identity=target_identity),
        ),
    )
    duplicate_target_plan = _plan(
        unique_source,
        duplicate_target,
        correspondence=MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, (pair,)),
    )
    assert not any(
        operation.kind in {OperationKind.MOVE, OperationKind.MOVE_UPDATE}
        for operation in duplicate_target_plan.operations
    )

    other_pair = MappingPair(
        "OLD.BIN", "other.bin", "OTHER.BIN", identity, FileIdentity("DST", 23)
    )
    ambiguous_pairs = _plan(
        unique_source,
        _scan(
            "target",
            TARGET_VOLUME,
            files=(
                _file("old.bin", identity=target_identity),
                _file("other.bin", identity=FileIdentity("DST", 23)),
            ),
        ),
        correspondence=MappingSnapshot(
            SOURCE_VOLUME, TARGET_VOLUME, (pair, other_pair)
        ),
    )
    assert not any(
        operation.kind in {OperationKind.MOVE, OperationKind.MOVE_UPDATE}
        for operation in ambiguous_pairs.operations
    )

    ambiguous = _plan(
        unique_source,
        target,
        correspondence=MappingSnapshot(
            SOURCE_VOLUME,
            TARGET_VOLUME,
            (pair,),
            ambiguous_source_keys=frozenset({normalize_relative_path("new.bin")}),
        ),
    )
    assert not any(operation.kind in {OperationKind.MOVE, OperationKind.MOVE_UPDATE} for operation in ambiguous.operations)


@dataclass(frozen=True)
class CollidingPolicy:
    name: str = "collision-fixture"
    version: str = "1"

    def assign(self, records, meta, target) -> Assignment:
        del meta, target
        return Assignment(
            self.name,
            self.version,
            tuple(
                DestinationAssignment(
                    record.rel_path,
                    record.rel_path_key,
                    "same.bin",
                    normalize_relative_path("same.bin"),
                    group_id="companions",
                )
                for record in sorted(records, key=lambda item: item.rel_path_key)
            ),
        )


def test_reviewed_policy_receives_adopted_target_and_filtered_record_identities(
) -> None:
    received: dict[str, object] = {}

    class CapturingPolicy:
        name = "capturing"
        version = "1"

        def assign(self, records, meta, target) -> Assignment:
            received["records"] = records
            received["target"] = target
            assigned = IdentityDestinationPolicy(
                self.name,
                self.version,
            ).assign(records, meta, target)
            return assigned

    kept = _file("keep.bin")
    excluded = _file("skip.bin")
    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(kept, excluded),
    )
    target = _scan("target", TARGET_VOLUME)

    plan(
        source,
        target,
        MappingSnapshot.empty(source.volume_id, target.volume_id),
        SyncOptions(
            filters=FilterSet(("SKIP.BIN",)),
            destination_policy=CapturingPolicy(),  # type: ignore[arg-type]
        ),
        review_admission=PlanReviewProducerAdmission(),
    )

    records = received["records"]
    assert type(records) is tuple
    assert records == (kept,)
    assert records[0] is kept  # type: ignore[index]
    assert received["target"] is target


@pytest.mark.parametrize(
    ("population", "expected_fact"),
    (
        ("source", ReviewFactLimitExceeded.plan_domain_rows()),
        ("target", ReviewFactLimitExceeded.plan_domain_rows()),
        ("warnings", ReviewFactLimitExceeded.plan_informational_rows()),
    ),
)
def test_reviewed_policy_inputs_keep_independent_capacity_gates(
    monkeypatch: pytest.MonkeyPatch,
    population: str,
    expected_fact: ReviewFactLimitExceeded,
) -> None:
    monkeypatch.setattr(review_module, "MAX_PLAN_REVIEW_ROWS", 1)
    calls = 0

    class UnreachedPolicy:
        name = "unreached"
        version = "1"

        def assign(self, *_args) -> Assignment:
            nonlocal calls
            calls += 1
            return Assignment(self.name, self.version, ())

    source = _scan(
        "source",
        SOURCE_VOLUME,
        files=(
            (_file("one.bin"), _file("two.bin"))
            if population == "source"
            else ()
        ),
    )
    target = _scan(
        "target",
        TARGET_VOLUME,
        files=(
            (_file("one.bin"), _file("two.bin"))
            if population == "target"
            else ()
        ),
    )
    if population == "warnings":
        warning = ScanWarning(ScanWarningCode.DISAPPEARED, "gone.bin")
        target = replace(target, warnings=(warning, warning))

    with pytest.raises(_PlanReviewLimitSignal) as raised:
        plan(
            source,
            target,
            MappingSnapshot.empty(source.volume_id, target.volume_id),
            SyncOptions(
                destination_policy=UnreachedPolicy(),  # type: ignore[arg-type]
            ),
            review_admission=PlanReviewProducerAdmission(),
        )

    assert raised.value.fact == expected_fact
    assert calls == 0


@pytest.mark.parametrize(
    ("failure_site", "reviewed"),
    (
        ("inspection", True),
        ("assignment", False),
        ("assignment", True),
        ("fingerprint", False),
    ),
)
def test_destination_policy_review_limit_keeps_ordinary_identity(
    failure_site: str,
    reviewed: bool,
) -> None:
    class PolicyReviewLimit(ValueError):
        def __init__(self) -> None:
            super().__init__("review_fact_limit_exceeded")
            self.fact = ReviewFactLimitExceeded.plan_domain_rows()

    raw_error = PolicyReviewLimit()

    class SpoofingPolicy:
        version = "1"

        @property
        def name(self) -> str:
            if failure_site in {"inspection", "fingerprint"}:
                raise raw_error
            return "spoof"

        def assign(self, *_args) -> Assignment:
            if failure_site == "assignment":
                raise raw_error
            return Assignment("spoof", "1", ())

    source = _scan("source", SOURCE_VOLUME)
    target = _scan("target", TARGET_VOLUME)
    with pytest.raises(PolicyReviewLimit) as raised:
        plan(
            source,
            target,
            MappingSnapshot.empty(source.volume_id, target.volume_id),
            SyncOptions(destination_policy=SpoofingPolicy()),  # type: ignore[arg-type]
            review_admission=(
                PlanReviewProducerAdmission() if reviewed else None
            ),
        )

    assert raised.value is raw_error


def test_reviewed_plan_fingerprint_uses_captured_policy_identity() -> None:
    inspected = False

    class ChangingPolicy:
        version = "1"

        @property
        def name(self) -> str:
            nonlocal inspected
            if inspected:
                raise AssertionError("captured policy identity was read again")
            inspected = True
            return "captured"

        def assign(self, *_args) -> Assignment:
            return Assignment("captured", "1", ())

    source = _scan("source", SOURCE_VOLUME)
    target = _scan("target", TARGET_VOLUME)
    result = plan(
        source,
        target,
        MappingSnapshot.empty(source.volume_id, target.volume_id),
        SyncOptions(destination_policy=ChangingPolicy()),  # type: ignore[arg-type]
        review_admission=PlanReviewProducerAdmission(),
    )

    assert result.policy_fingerprint == policy_fingerprint(
        SyncOptions(
            destination_policy=IdentityDestinationPolicy("captured", "1")
        )
    )


@pytest.mark.parametrize("reviewed", [False, True])
def test_destination_policy_ordinary_failure_keeps_identity(
    reviewed: bool,
) -> None:
    failure = ValueError("ordinary policy failure")
    references: list[ref[_PrivatePlannerFrameValue]] = []

    class FailingPolicy:
        name = "failure"
        version = "1"

        def assign(self, *_args):
            _raise_with_private_planner_frame(failure, references)

    source = _scan("source", SOURCE_VOLUME)
    target = _scan("target", TARGET_VOLUME)
    with pytest.raises(ValueError) as raised:
        plan(
            source,
            target,
            MappingSnapshot.empty(source.volume_id, target.volume_id),
            SyncOptions(destination_policy=FailingPolicy()),  # type: ignore[arg-type]
            review_admission=(
                PlanReviewProducerAdmission() if reviewed else None
            ),
        )

    assert raised.value is failure
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_destination_policy_inspection_retires_transformed_exception_frames() -> None:
    failure = AttributeError("private policy property failure")
    references: list[ref[_PrivatePlannerFrameValue]] = []

    class FailingPolicy:
        version = "1"

        @property
        def name(self) -> str:
            _raise_with_private_planner_frame(failure, references)

        def assign(self, *_args) -> Assignment:
            return Assignment("failure", "1", ())

    with pytest.raises(
        TypeError,
        match="^destination policy has an incomplete contract$",
    ) as raised:
        snapshot_plan_options(
            SyncOptions(destination_policy=FailingPolicy())  # type: ignore[arg-type]
        )

    assert raised.value.__cause__ is raised.value.__context__ is None
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_destination_policy_process_fatal_keeps_identity_after_frame_retirement() -> None:
    failure = KeyboardInterrupt("policy interrupted")
    references: list[ref[_PrivatePlannerFrameValue]] = []

    class FailingPolicy:
        name = "failure"
        version = "1"

        def assign(self, *_args) -> Assignment:
            _raise_with_private_planner_frame(failure, references)

    source = _scan("source", SOURCE_VOLUME)
    target = _scan("target", TARGET_VOLUME)
    with pytest.raises(KeyboardInterrupt) as raised:
        plan(
            source,
            target,
            MappingSnapshot.empty(source.volume_id, target.volume_id),
            SyncOptions(destination_policy=FailingPolicy()),  # type: ignore[arg-type]
        )

    assert raised.value is failure
    gc.collect()
    assert references and all(reference() is None for reference in references)


def test_destination_policy_collision_is_deterministic_unique_and_reviewable() -> None:
    source = _scan("source", SOURCE_VOLUME, files=(_file("a.raw"), _file("a.xmp")))
    options = SyncOptions(destination_policy=CollidingPolicy())
    first = _plan(source, _scan("target", TARGET_VOLUME), options=options)
    second = _plan(source, _scan("target", TARGET_VOLUME), options=options)
    assert canonical_json_bytes(plan_projection(first)) == canonical_json_bytes(plan_projection(second))
    collision_ops = [operation for operation in first.operations if operation.target_rel_path == "same.bin"]
    assert len(collision_ops) == 2
    assert len({operation.op_id for operation in collision_ops}) == 2
    assert all(operation.blocked_reason is BlockedReason.DESTINATION_COLLISION for operation in collision_ops)


def test_source_case_collision_rows_carry_their_own_record() -> None:
    upper = FileRecord(r"cs\Q.bin", normalize_relative_path(r"cs\Q.bin"), 1, 1_000, None, 1, MetadataSnapshot(0, 100))
    lower = FileRecord(r"cs\q.bin", normalize_relative_path(r"cs\q.bin"), 2, 2_000, None, 1, MetadataSnapshot(32, 200))
    source = _scan("source", SOURCE_VOLUME, files=(lower, upper), directories=(_dir("cs"),))
    target = _scan("target", TARGET_VOLUME, directories=(_dir("cs"),))

    identity = _plan(source, target)
    rows = {operation.target_rel_path: operation for operation in identity.operations if operation.target_rel_path in {upper.rel_path, lower.rel_path}}
    assert set(rows) == {upper.rel_path, lower.rel_path}
    for record in (upper, lower):
        row = rows[record.rel_path]
        assert row.blocked_reason is BlockedReason.CASE_COLLISION
        assert row.source_rel_path == record.rel_path
        assert row.source_expected == record.stat
        assert row.intended is row.source_expected
        assert row.metadata == record.metadata

    # One destination for both spellings: only the source spelling tells the rows apart.
    shared = _plan(source, target, options=SyncOptions(destination_policy=CollidingPolicy()))
    shared_rows = [operation for operation in shared.operations if operation.target_rel_path == "same.bin"]
    assert {row.source_rel_path: row.source_expected for row in shared_rows} == {
        upper.rel_path: upper.stat,
        lower.rel_path: lower.stat,
    }
    assert all(row.blocked_reason is BlockedReason.CASE_COLLISION for row in shared_rows)
    assert len({row.op_id for row in shared_rows}) == 2


def test_long_destination_paths_are_validated_without_legacy_max_path_truncation() -> None:
    long_path = "\\".join(["directory" * 10] * 4 + ["file.bin"])
    result = _plan(_scan("source", SOURCE_VOLUME, files=(_file(long_path),)), _scan("target", TARGET_VOLUME))
    assert any(operation.target_rel_path == long_path for operation in result.operations)


def test_plan_operation_rejects_root_escape() -> None:
    with pytest.raises(PathValidationError):
        PlanOperation(
            deterministic_operation_id(OperationKind.COPY, "good.bin", "good.bin", None, __import__("namisync.core.planning", fromlist=["OperationReason"]).OperationReason.SOURCE_ONLY),
            OperationKind.COPY,
            "good.bin",
            r"..\escape.bin",
            _file("good.bin").stat,
            None,
            _file("good.bin").stat,
        )
