from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

import namisync.workflows.plan_projection as projection_module
from namisync.core.models import DirRecord, EntryKind, ScanWarning, ScanWarningCode
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import BlockedReason, OpId, OperationKind
from namisync.core.scalars import MAX_SIGNED_64
from namisync.core.preflight import Refusal, RefusalCode, Verdict
from namisync.workflows.models import PlanArtifact, PlanRequest
from namisync.workflows.plan_projection import (
    PlanSortColumn,
    SortDirection,
    apply_plan_projection_selection,
    build_plan_projection,
    sort_plan_projection,
)
from namisync.workflows.selection import derive_execution_selection

from _db_fixtures import file_stat, operation, plan


@pytest.mark.parametrize("largest,width", [
    (255, 1), (256, 2), (65535, 2), (65536, 4),
    (2**32 - 1, 4), (2**32, 8), (2**64 - 1, 8),
])
def test_compact_unsigned_sequence(largest, width):
    values = (0, largest, 1)
    packed = projection_module.CompactUnsignedIntegers(values)
    assert packed.byte_width == width
    assert packed._storage == b"".join(v.to_bytes(width, "little") for v in values)
    assert tuple(packed) == values
    assert packed[-2] == largest and packed[::-2] == values[::-2]
    with pytest.raises(IndexError):
        packed[3]
    with pytest.raises(TypeError):
        packed[True]

    source = bytearray([1, 2, 3])
    copied = projection_module.CompactUnsignedIntegers(source, maximum=largest)
    assert copied == projection_module.CompactUnsignedIntegers(bytes(source), maximum=largest)
    source.clear()
    assert copied.byte_length == 3 * width
    assert tuple(copied) == (1, 2, 3)


@pytest.mark.parametrize("values,maximum", [
    ([True], None), ([1.0], 2), ([-1], 2), ([2], 1), ([2**64], None),
    ([], 2**64), ([], True), ([], -1),
])
def test_compact_unsigned_rejects_invalid_values_and_bounds(values, maximum):
    with pytest.raises(ValueError):
        projection_module.CompactUnsignedIntegers(values, maximum=maximum)


def test_recall_summary_counts_scan_files_not_operations_and_bounds_bytes():
    from namisync.core.models import FileRecord, MetadataSnapshot, UnsupportedRecord, UnsupportedReason
    from namisync.workflows.recall import scan_recall_summary
    marked = MetadataSnapshot(0x400000, None)
    file = FileRecord("cloud", "CLOUD", MAX_SIGNED_64, 1, None, 1, marked)
    unknown_size = UnsupportedRecord("blocked", "BLOCKED", UnsupportedReason.PLACEHOLDER,
                                     EntryKind.FILE, 0x400000, None)
    scan = SimpleNamespace(files=(file,), directories=(), unsupported=(unknown_size,))
    summary = scan_recall_summary(scan)
    assert (summary.file_count, summary.size, summary.size_partial, summary.size_overflow) == (2, MAX_SIGNED_64, True, False)
    scan.unsupported += (replace(unknown_size, rel_path="more", rel_path_key="MORE", observed_size=1),)
    overflow = scan_recall_summary(scan)
    assert (overflow.file_count, overflow.size, overflow.size_partial, overflow.size_overflow) == (3, None, True, True)
    scan.files = ()
    scan.unsupported = (replace(unknown_size, kind=None), replace(unknown_size, kind=EntryKind.DIRECTORY))
    assert scan_recall_summary(scan).file_count == 0


def test_recall_projection_uses_scan_evidence_and_survives_selection():
    from namisync.core.models import FileRecord, MetadataSnapshot, UnsupportedRecord, UnsupportedReason
    marked = MetadataSnapshot(0x400000, None)
    copied = operation(OperationKind.COPY, source_path="cloud", target_path="cloud", source=file_stat(size=7))
    blocked = replace(operation(OperationKind.NOOP, source_path="blocked", target_path="blocked"),
                      blocked_reason=BlockedReason.UNSUPPORTED)
    artifact = _artifact(
        copied, blocked,
        source_files=(FileRecord("cloud", "CLOUD", 7, 1, None, 1, marked),
                      FileRecord("filtered", "FILTERED", 11, 1, None, 1, marked)),
        target_unsupported=(UnsupportedRecord("blocked", "BLOCKED", UnsupportedReason.PLACEHOLDER,
                                              EntryKind.FILE, 0x400000, 13),),
    )
    projection = build_plan_projection(REQUEST_ID, artifact)
    assert projection.source_recall.size == 18
    assert projection.source_recall.file_count == 2
    assert projection.target_recall.size == 13
    assert all(projection.node_for_id(projection.operation_node_id_by_id[str(op.op_id)]).recall for op in (copied, blocked))
    changed = apply_plan_projection_selection(projection, selected_operation_ids=frozenset(), exclusion_reasons={})
    assert (changed.source_recall, changed.target_recall) == (projection.source_recall, projection.target_recall)


def test_space_shortfall_uses_review_verdict_and_survives_selection():
    copied = operation(OperationKind.COPY, source_path="file", target_path="file", source=file_stat())
    drift = Refusal(RefusalCode.SOURCE_DRIFT, detail="insufficient_space")
    projection = build_plan_projection(REQUEST_ID, _artifact(copied, refusals=(drift,)))
    assert projection.insufficient_space is False
    projection = build_plan_projection(REQUEST_ID, _artifact(
        copied, refusals=(drift, Refusal(RefusalCode.INSUFFICIENT_SPACE)),
    ))
    assert projection.insufficient_space is True
    changed = apply_plan_projection_selection(projection, selected_operation_ids=frozenset(), exclusion_reasons={})
    assert changed.insufficient_space is True


def test_recall_directory_flag_requires_its_own_observation():
    from namisync.core.models import MetadataSnapshot
    copied = operation(OperationKind.COPY, source_path=r"parent\cloud\leaf", target_path=r"parent\cloud\leaf", source=file_stat())
    artifact = _artifact(copied, source_directories=(
        replace(_directory(r"parent\cloud"), metadata=MetadataSnapshot(0x400000, None)),
    ))
    projection = build_plan_projection(REQUEST_ID, artifact)
    flags = {node.rel_path_key: node.recall for node in projection.nodes}
    assert flags["PARENT\\CLOUD"] is True
    assert flags["PARENT"] is False
    assert flags["PARENT\\CLOUD\\LEAF"] is False
    assert projection.source_recall.file_count == 0


REQUEST_ID = "1" * 32


def _ordered_nodes(order):
    return tuple(order.projection.nodes[position] for position in order.ordered_source_positions)


def _artifact(*operations, warnings=(), refusals=(), target_directories=(),
              source_directories=(), source_files=(), target_unsupported=()) -> PlanArtifact:
    plan_value = plan(tuple(operations))
    request = PlanRequest(
        REQUEST_ID,
        plan_value.source_root.path,
        plan_value.target_root.path,
    )
    return PlanArtifact.from_scans(
        request,
        SimpleNamespace(warnings=tuple(warnings), directories=source_directories, files=source_files, unsupported=()),
        SimpleNamespace(warnings=(), directories=target_directories, files=(), unsupported=target_unsupported),
        plan_value,
        Verdict(not refusals, tuple(refusals), SimpleNamespace()),
    )


def test_saved_projection_can_be_abandoned_during_materialization():
    from namisync.workflows.queued import CommittedPlan

    copied = operation(OperationKind.COPY, source_path="file", target_path="file", source=file_stat())
    artifact = _artifact(copied)
    intent = frozenset()
    decision = derive_execution_selection(artifact.plan, user_deselected=intent)
    saved = CommittedPlan(artifact.request, artifact.plan, decision, intent)
    checks = []

    def abandon():
        checks.append(True)
        if len(checks) == 4:
            raise InterruptedError

    with pytest.raises(InterruptedError):
        build_plan_projection(REQUEST_ID, saved, selection_decision=decision,
                              user_deselected=intent, checkpoint=abandon)
    assert build_plan_projection(REQUEST_ID, saved).selected_operation_ids == decision.selection


def test_projection_keeps_original_spelling_and_notice_path_origin() -> None:
    moved = operation(OperationKind.MOVE, target_path=r"Destination\Mixed.txt",
                      prior_target_path=r"Surviving\Old\Mixed.txt", target=file_stat())
    source_warning = ScanWarning(ScanWarningCode.ACCESS_DENIED, r"Source\Case.txt", "source warning")
    target_warning = ScanWarning(ScanWarningCode.DISAPPEARED, r"Target\Case.txt", "target warning")
    artifact = _artifact(moved, warnings=(source_warning,))
    artifact = replace(artifact, target_scan=replace(artifact.target_scan, warnings=(target_warning,)))
    projection = build_plan_projection(REQUEST_ID, artifact)
    canonical = projection.node_for_id(projection.operation_node_id_by_id[str(moved.op_id)])
    assert (canonical.path, canonical.path_origin) == (r"Destination\Mixed.txt", "target")
    prior = next(node for node in projection.nodes if node.row_kind == "prior-operation")
    assert (prior.path, prior.path_origin) == (r"Surviving\Old\Mixed.txt", "target")
    prior_folder = next(node for node in projection.nodes if node.row_kind == "prior-folder" and node.display == "Old")
    assert prior_folder.path == r"Surviving\Old"
    warnings = [node for node in projection.nodes if node.row_kind == "notice"]
    assert [(node.path, node.path_origin) for node in warnings] == [
        (r"Source\Case.txt", "source"), (r"Target\Case.txt", "target"),
    ]
    assert [node.scan_warning for node in warnings] == [source_warning, target_warning]
    rebound = apply_plan_projection_selection(
        projection, selected_operation_ids=frozenset(), exclusion_reasons={},
    )
    assert [(node.path, node.path_origin) for node in rebound.nodes] == [
        (node.path, node.path_origin) for node in projection.nodes
    ]
    context = build_plan_projection(REQUEST_ID, replace(
        artifact, target_scan=replace(artifact.target_scan, warnings=(), directories=(_directory(r"Surviving\Old"),)),
    ))
    inferred = next(node for node in context.nodes if node.rel_path_key == "SURVIVING")
    assert inferred.path == "Surviving"
    assert inferred.display == "SURVIVING"  # Existing raw search/display fact stays intact.


def test_real_planner_source_paths_require_observed_source_and_keep_spelling() -> None:
    from _db_fixtures import _file, _scan
    from namisync.core.models import UnsupportedRecord, UnsupportedReason
    from namisync.core.planning import MappingSnapshot, SyncOptions
    from namisync.interfaces.web.plan_review import PlanReviewState
    from namisync.modules.planner import plan as build_plan

    source = _scan(None, (_file("KEEP.txt", 1), _file("café.txt", 4)))
    base = plan(())
    target = replace(source, root=base.target_root, volume_id=base.target_volume_id,
        volume_evidence=base.target_volume_evidence,
        files=(_file("keep.txt", 2), _file("old.bin", 3), _file("cafe\u0301.txt", 5)),
        unsupported=(UnsupportedRecord("cloud.bin", "CLOUD.BIN", UnsupportedReason.PLACEHOLDER, EntryKind.FILE),))
    reviewed = build_plan(source, target, MappingSnapshot.empty(source.volume_id, target.volume_id),
                          SyncOptions())
    artifact = PlanArtifact.from_scans(PlanRequest(REQUEST_ID, source.root.path, target.root.path),
                            source, target, reviewed, Verdict(True, (), SimpleNamespace()))
    projection = build_plan_projection(REQUEST_ID, artifact)
    state = PlanReviewState("task-" + "2" * 32, REQUEST_ID, projection, 0,
                            source.root.path, target.root.path)
    expected = {"keep.txt": "KEEP.txt", "old.bin": None, "cloud.bin": None, "cafe\u0301.txt": "café.txt"}
    assigned = {item.source_rel_path: item.target_rel_path_key for item in reviewed.assignment.items}
    keys = {node.path: node.rel_path_key for node in projection.nodes if node.operation_id}
    assert keys == {path: normalize_relative_path(path) for path in expected}
    assert keys["keep.txt"] is assigned["KEEP.txt"]
    assert keys["cafe\u0301.txt"] != assigned["café.txt"]
    for operation in reviewed.operations:
        node_id = projection.operation_node_id_by_id[str(operation.op_id)]
        detail = state.detail(expected_revision=0, node_id=node_id)["detail"]
        assert detail["path"] == operation.target_rel_path
        assert detail["source_path"] == expected[operation.target_rel_path]
    unsupported = next(item for item in reviewed.operations if item.target_rel_path == "cloud.bin")
    assert unsupported.source_rel_path == "cloud.bin" and unsupported.source_expected is None
    rebound = apply_plan_projection_selection(projection, selected_operation_ids=frozenset(), exclusion_reasons={})
    assert [node.source_path for node in rebound.nodes] == [node.source_path for node in projection.nodes]


def test_plan_projection_preserves_groups_selection_and_move_old_path_ancestry() -> None:
    from namisync.core.planning import Assignment, DestinationAssignment, plan_fingerprint

    copied = operation(
        OperationKind.COPY,
        source_path=r"source\one.txt",
        target_path=r"target\same.txt",
        source=file_stat(size=13, mtime_ns=31),
    )
    updated = operation(
        OperationKind.UPDATE,
        source_path=r"source\two.txt",
        target_path=r"target\same.txt",
        source=file_stat(size=17, mtime_ns=41, identity_index=2),
    )
    moved = operation(
        OperationKind.MOVE,
        source_path=r"source\new.txt",
        target_path=r"new\deep\name.txt",
        prior_target_path=r"old\deep\name.txt",
        target=file_stat(size=19, mtime_ns=51, identity_index=3),
    )
    artifact = _artifact(copied, updated, moved)
    baseline = build_plan_projection(
        REQUEST_ID,
        artifact,
        user_deselected=frozenset({updated.op_id}),
    )
    items = tuple(
        DestinationAssignment(
            op.source_rel_path, normalize_relative_path(op.source_rel_path),
            op.target_rel_path, normalize_relative_path(op.target_rel_path),
        )
        for op in (copied, updated, moved)
    )
    reviewed = replace(artifact.plan, assignment=Assignment("remap", "1", items))
    reviewed = replace(reviewed, fingerprint=plan_fingerprint(reviewed))
    projection = build_plan_projection(
        REQUEST_ID,
        replace(artifact, plan=reviewed),
        user_deselected=frozenset({updated.op_id}),
    )
    assert projection == baseline

    group = next(node for node in projection.nodes if node.row_kind == "operation-group")
    assert group.is_container is True
    assert group.selection == "mixed"
    assert group.operation_count == 2
    assert group.selectable_operation_count == 2
    assert group.selected_operation_count == 1
    assert group.filename_key is group.display
    members = [node for node in projection.nodes if node.parent_index == group.position]
    assert len(members) == 2
    assert {node.display for node in members} == {"copy", "update"}
    assert all(node.filename_key is group.filename_key for node in members)
    assert all(node.rel_path_key is group.rel_path_key for node in members)
    assert any(group.rel_path_key is item.target_rel_path_key for item in items[:2])
    moved_node = projection.node_for_id(
        projection.operation_node_id_by_id[str(moved.op_id)]
    )
    assert moved_node.move_peer_id is not None
    assert moved_node.rel_path_key is items[2].target_rel_path_key
    prior = projection.node_for_id(moved_node.move_peer_id)
    assert prior.rel_path_key == normalize_relative_path(moved.prior_target_rel_path)
    assert prior.row_kind == "prior-operation"
    assert prior.selection == "disabled"
    assert prior.move_peer_id == moved_node.node_id
    assert any(
        node.row_kind == "prior-folder" and node.display == "old"
        for node in projection.nodes
    )


def _directory(path: str) -> DirRecord:
    stat = file_stat()
    return DirRecord(path, normalize_relative_path(path), 11, stat.metadata, stat.file_identity)


def test_move_groups_use_deepest_scanned_survivor_and_target_parent_without_totals() -> None:
    moved = tuple(operation(
        OperationKind.MOVE, target_path=path, prior_target_path=old,
        target=file_stat(size=13, identity_index=index),
    ) for index, (path, old) in enumerate([
        (r"destination\a.txt", r"Old\deep\a.txt"),
        (r"destination\b.txt", r"Old\deep\b.txt"),
        (r"other\c.txt", r"Old\deep\c.txt"),
    ], 1))
    projection = build_plan_projection(REQUEST_ID, _artifact(
        *moved, target_directories=(_directory("Old"), _directory(r"Old\deep")),
    ))
    groups = [node for node in projection.nodes if node.row_kind == "prior-group"]
    assert {node.display for node in groups} == {"2 items moved to destination", "1 item moved to other"}
    for group in groups:
        parent = projection.nodes[group.parent_index]
        assert parent.rel_path_key == r"OLD\DEEP" and parent.row_kind == "folder"
        assert parent.size == 0
        assert group.selection == "disabled" and group.operation_count == 0 and group.size is None
        target = projection.node_for_id(group.move_peer_id)
        assert target.row_kind == "folder" and target.rel_path_key == normalize_relative_path(group.move_destination_path)
        assert all(node.display not in {"Old", "deep"} for node in projection.nodes[group.position + 1:group.subtree_end])
    assert projection.nodes[0].operation_count == 3 and projection.nodes[0].selected_operation_count == 3
    assert next(node for node in projection.nodes if node.rel_path_key == "DESTINATION").size == 26
    refreshed = apply_plan_projection_selection(projection, selected_operation_ids=frozenset(), exclusion_reasons={})
    assert [(node.node_id, node.parent_index, node.size, node.move_item_count) for node in refreshed.nodes] == [
        (node.node_id, node.parent_index, node.size, node.move_item_count) for node in projection.nodes
    ]


@pytest.mark.parametrize("kind", [OperationKind.DELETE, OperationKind.TRASH, OperationKind.MOVE, OperationKind.RECASE])
def test_removed_or_moved_old_directory_prefix_cannot_host_group(kind) -> None:
    moved = operation(OperationKind.MOVE, target_path=r"destination\file", prior_target_path=r"old\deep\inner\file", target=file_stat())
    directory_stat = replace(file_stat(), kind=EntryKind.DIRECTORY, size=0)
    directory = operation(kind, source_path=None, target_path=r"elsewhere\deep" if kind in {OperationKind.MOVE, OperationKind.RECASE} else r"old\deep",
                          prior_target_path=r"old\deep" if kind in {OperationKind.MOVE, OperationKind.RECASE} else None, target=directory_stat)
    artifact = _artifact(moved, directory, target_directories=tuple(_directory(path) for path in ["old", r"old\deep", r"old\deep\inner"]))
    projection = build_plan_projection(REQUEST_ID, artifact)
    group = next(node for node in projection.nodes if node.move_destination_path == "destination")
    assert projection.nodes[group.parent_index].rel_path_key == "OLD"
    deselected = build_plan_projection(REQUEST_ID, artifact, user_deselected=frozenset({directory.op_id}))
    assert [(node.node_id, node.parent_index) for node in deselected.nodes] == [(node.node_id, node.parent_index) for node in projection.nodes]


def test_root_group_uses_first_canonical_item_and_directory_counts_once() -> None:
    directory = operation(OperationKind.MOVE, target_path="z-directory", prior_target_path=r"virtual\old", target=replace(file_stat(), kind=EntryKind.DIRECTORY, size=0))
    file = operation(OperationKind.MOVE, target_path="a-file", prior_target_path=r"virtual\new\file", target=file_stat())
    created = operation(OperationKind.MKDIR, target_path="virtual", intended=replace(file_stat(), kind=EntryKind.DIRECTORY, size=0))
    projection = build_plan_projection(REQUEST_ID, _artifact(directory, file, created))
    group = next(node for node in projection.nodes if node.row_kind == "prior-group")
    assert group.parent_index == 0 and group.display == "2 items moved to root"
    assert group.move_item_count == 2
    assert group.move_peer_id == projection.operation_node_id_by_id[str(file.op_id)]


def test_move_group_directory_reads_do_not_grow_with_group_count() -> None:
    class Directories:
        visits = 0
        def __iter__(self):
            for index in range(300):
                self.visits += 1
                yield _directory(f"old-{index}")
    directories = Directories()
    moves = tuple(operation(OperationKind.MOVE, target_path=fr"new-{i}\file", prior_target_path=fr"old-{i}\file", target=file_stat(identity_index=i + 1)) for i in range(300))
    projection = build_plan_projection(REQUEST_ID, _artifact(*moves, target_directories=directories))
    assert len([node for node in projection.nodes if node.row_kind == "prior-group"]) == 300
    assert directories.visits <= 900  # bounded scans, not directories times groups


@pytest.mark.parametrize("kind,old_path,target_path,presentation", [
    (OperationKind.RECASE, r"folder\old.TXT", r"folder\old.txt", "rename"),
    (OperationKind.MOVE, "old.txt", "new.txt", "rename"),
    (OperationKind.MOVE, r"Folder\old.txt", "folder/new.txt", "rename"),
    (OperationKind.MOVE, r"old\file.txt", r"new\file.txt", "move"),
    (OperationKind.MOVE, r"Straße\file.txt", r"STRASSE\file.txt", "move"),
    (OperationKind.MOVE_UPDATE, r"folder\old.txt", r"folder\new.txt", "move_update"),
    (OperationKind.MOVE_UPDATE, r"old\file.txt", r"new\file.txt", "move_update"),
])
def test_rename_classification_preserves_operations_and_only_removes_rename_origins(
    kind, old_path, target_path, presentation,
) -> None:
    item = operation(kind, prior_target_path=old_path, target_path=target_path,
                     target=file_stat(size=7), source=file_stat(size=13))
    artifact = _artifact(item)
    projection = build_plan_projection(REQUEST_ID, artifact)
    node = projection.node_for_id(projection.operation_node_id_by_id[str(item.op_id)])
    assert node.operation_kind == kind.value
    assert node.presentation_kind == presentation
    assert node.prior_path == old_path
    assert artifact.plan.operations == (item,)
    assert projection.selected_operation_ids == frozenset({item.op_id})
    assert projection.nodes[0].operation_count == 1
    assert projection.nodes[0].selected_operation_count == 1
    if presentation == "rename":
        assert node.move_peer_id is None
        assert not any(row.row_kind.startswith("prior-") for row in projection.nodes)
    else:
        prior = projection.node_for_id(node.move_peer_id)
        assert prior.prior_path is None
        assert prior.operation_id is None
        assert prior.selection == "disabled"
        assert prior.move_peer_id == node.node_id
        group = next(row for row in projection.nodes if row.row_kind == "prior-group")
        assert group.move_item_count == 1


def test_rename_classification_and_prior_path_survive_selection_refresh() -> None:
    renamed = operation(OperationKind.MOVE, prior_target_path="old.txt",
                        target_path="new.txt", target=file_stat())
    projection = build_plan_projection(REQUEST_ID, _artifact(renamed))
    refreshed = apply_plan_projection_selection(
        projection, selected_operation_ids=frozenset(), exclusion_reasons={},
    )
    node = refreshed.node_for_id(refreshed.operation_node_id_by_id[str(renamed.op_id)])
    assert (node.operation_kind, node.presentation_kind, node.prior_path) == (
        "move", "rename", "old.txt",
    )
    assert node.selection == "unselected"


def test_plan_projection_reuses_exact_workflow_selection_membership() -> None:
    copied = operation(
        OperationKind.COPY,
        source_path="source.txt",
        target_path="target.txt",
        source=file_stat(identity_index=101),
    )
    artifact = _artifact(copied)
    user_deselected = frozenset()
    decision = derive_execution_selection(
        artifact.plan,
        user_deselected=user_deselected,
    )

    projection = build_plan_projection(
        REQUEST_ID,
        artifact,
        user_deselected=user_deselected,
        selection_decision=decision,
    )

    assert projection.selected_operation_ids is decision.selection

    equal_but_distinct_intent = frozenset({copied.op_id}) - {copied.op_id}
    assert equal_but_distinct_intent == user_deselected
    assert equal_but_distinct_intent is not user_deselected
    with pytest.raises(ValueError, match="different user intent"):
        build_plan_projection(
            REQUEST_ID,
            artifact,
            user_deselected=equal_but_distinct_intent,
            selection_decision=decision,
        )


def test_move_peers_are_assigned_before_node_materialization(monkeypatch) -> None:
    moved = operation(
        OperationKind.MOVE,
        source_path=r"source\new.txt",
        target_path=r"new\name.txt",
        prior_target_path=r"old\name.txt",
        target=file_stat(identity_index=12),
    )
    replacements = 0
    original = projection_module.replace

    def observed(value, **changes):
        nonlocal replacements
        replacements += 1
        return original(value, **changes)

    monkeypatch.setattr(projection_module, "replace", observed)

    projection = build_plan_projection(REQUEST_ID, _artifact(moved))
    moved_node = projection.node_for_id(
        projection.operation_node_id_by_id[str(moved.op_id)]
    )

    assert replacements == 0
    assert moved_node.move_peer_id is not None
    assert (
        projection.node_for_id(moved_node.move_peer_id).move_peer_id
        == moved_node.node_id
    )


def test_plan_projection_keeps_notices_and_raw_sort_facts_distinct() -> None:
    directory_stat = replace(
        file_stat(size=0, mtime_ns=80),
        kind=EntryKind.DIRECTORY,
    )
    directory = operation(
        OperationKind.MKDIR,
        source_path="folder",
        target_path="folder",
        intended=directory_stat,
    )
    small = operation(
        OperationKind.COPY,
        source_path="small.txt",
        target_path="small.txt",
        source=file_stat(size=3, mtime_ns=30, identity_index=2),
    )
    large = operation(
        OperationKind.COPY,
        source_path="large.txt",
        target_path="large.txt",
        source=file_stat(size=9, mtime_ns=20, identity_index=3),
    )
    warning = ScanWarning(
        ScanWarningCode.ACCESS_DENIED,
        "private",
        "scan detail",
    )
    refusal = Refusal(RefusalCode.SOURCE_DRIFT, detail="review changed")
    projection = build_plan_projection(
        REQUEST_ID,
        _artifact(
            directory,
            small,
            large,
            warnings=(warning,),
            refusals=(refusal,),
        ),
    )

    folder = projection.node_for_id(
        projection.operation_node_id_by_id[str(directory.op_id)]
    )
    notice = next(node for node in projection.nodes if node.row_kind == "notice")
    assert folder.size == 0
    assert folder.mtime_ns == 80
    assert notice.size is None and notice.mtime_ns is None
    assert projection.preflight_ready is False
    assert projection.preflight_refusal_count == 1
    assert projection.warning_count == 1
    assert {node.notice for node in projection.nodes if node.notice is not None} == {
        "source: private — access_denied — scan detail",
        "plan: source_drift — review changed",
    }
    ascending = sort_plan_projection(
        projection,
        PlanSortColumn.SIZE,
        SortDirection.ASCENDING,
    )
    descending = sort_plan_projection(
        projection,
        PlanSortColumn.SIZE,
        SortDirection.DESCENDING,
    )
    ascending_root = [node.display for node in _ordered_nodes(ascending) if node.parent_index == 0]
    descending_root = [node.display for node in _ordered_nodes(descending) if node.parent_index == 0]
    assert ascending_root[:2] == ["small.txt", "large.txt"]
    assert descending_root[:2] == ["large.txt", "small.txt"]
    unavailable = {
        "folder",
        "source: private — access_denied — scan detail",
        "plan: source_drift — review changed",
    }
    assert set(ascending_root[2:]) == unavailable
    assert set(descending_root[2:]) == unavailable
    assert all(
        node.subtree_end > node.position
        and (node.parent_index is None or node.parent_index < node.position)
        for node in _ordered_nodes(descending)
    )


def test_plan_projection_separates_safety_eligibility_from_current_selection() -> None:
    dependency = operation(
        OperationKind.COPY,
        source_path="dependency.txt",
        target_path="dependency.txt",
        source=file_stat(identity_index=4),
    )
    dependent = replace(
        operation(
            OperationKind.MOVE_UPDATE,
            source_path="dependent.txt",
            target_path="dependent.txt",
            prior_target_path="old-dependent.txt",
            source=file_stat(identity_index=5),
        ),
        dependencies=(dependency.op_id,),
    )
    projection = build_plan_projection(
        REQUEST_ID,
        _artifact(dependency, dependent),
        user_deselected=frozenset({dependency.op_id}),
    )

    dependency_node = projection.node_for_id(
        projection.operation_node_id_by_id[str(dependency.op_id)]
    )
    dependent_node = projection.node_for_id(
        projection.operation_node_id_by_id[str(dependent.op_id)]
    )
    assert dependency_node.selection == "unselected"
    assert dependency_node.selection_exclusion_reason == "user-deselected"
    assert dependent_node.selection == "unselected"
    assert dependent_node.selectable_operation_count == 1
    assert dependent_node.selection_exclusion_reason == "blocked-dependency"
    assert dependent_node.risk == "reversible"

    # The outcome changes from inherited exclusion to explicit exclusion
    # without changing the selected count or state of either operation.
    direct = apply_plan_projection_selection(
        projection, selected_operation_ids=frozenset(),
        exclusion_reasons={str(op.op_id): "user-deselected" for op in (dependency, dependent)},
    )
    assert direct.node_for_id(dependency_node.node_id) is dependency_node
    assert direct.node_for_id(dependent_node.node_id).selection_exclusion_reason == "user-deselected"
    assert dependent_node.selection_exclusion_reason == "blocked-dependency"
    assert all(node.selection == "disabled" for node in direct.nodes if node.row_kind.startswith("prior-"))

    selected = frozenset({str(dependency.op_id), str(dependent.op_id)})
    updated = apply_plan_projection_selection(
        projection,
        selected_operation_ids=selected,
        exclusion_reasons={},
    )
    assert updated.nodes[0].selected_operation_count == 2
    assert all(
        updated.node_for_id(updated.operation_node_id_by_id[item]).selection
        == "selected"
        for item in selected
    )


@pytest.mark.parametrize("folder", ["folder", "long-component-" * 12 + "\\" + "nested-" * 18])
def test_selection_refresh_preserves_operation_bearing_directory(folder: str) -> None:
    directory = operation(
        OperationKind.MKDIR, source_path=folder, target_path=folder,
        source=replace(file_stat(identity_index=20), kind=EntryKind.DIRECTORY),
    )
    child = operation(
        OperationKind.COPY, source_path=folder + r"\child.txt", target_path=folder + r"\child.txt",
        source=file_stat(identity_index=21),
    )
    projection = build_plan_projection(REQUEST_ID, _artifact(directory, child))
    directory_node = projection.node_for_id(projection.operation_node_id_by_id[str(directory.op_id)])
    assert directory_node.selectable_operation_count == 2
    updated = apply_plan_projection_selection(
        projection, selected_operation_ids=frozenset({str(directory.op_id)}),
        exclusion_reasons={str(child.op_id): "user-deselected"},
    )
    assert updated.nodes[0].selected_operation_count == 1
    restored = apply_plan_projection_selection(
        updated, selected_operation_ids=projection.selected_operation_ids, exclusion_reasons={},
    )
    assert restored.nodes[0].selected_operation_count == 2


def test_selection_refresh_does_not_borrow_child_eligibility_for_blocked_parent() -> None:
    directory = operation(
        OperationKind.MKDIR, source_path="folder", target_path="folder",
        source=replace(file_stat(identity_index=20), kind=EntryKind.DIRECTORY),
    )
    child = operation(
        OperationKind.COPY, source_path=r"folder\child.txt", target_path=r"folder\child.txt",
        source=file_stat(identity_index=21),
    )
    projection = build_plan_projection(REQUEST_ID, _artifact(directory, child))
    node = projection.node_for_id(projection.operation_node_id_by_id[str(directory.op_id)])
    # Isolate the projection's own-operation guard from workflow quarantine:
    # a descendant rollup must never authorize the parent's operation.
    projection = replace(
        projection,
        nodes=tuple(replace(item, selectable_operation_count=1, selected_operation_count=1)
                    if item.position in (0, node.position) else item
                    for item in projection.nodes),
        selected_operation_ids=frozenset({str(child.op_id)}),
    )
    node = projection.node_for_id(node.node_id)
    assert node.selectable_operation_count == 1
    with pytest.raises(ValueError, match="unavailable operation"):
        apply_plan_projection_selection(
            projection, selected_operation_ids=frozenset({str(directory.op_id)}),
            exclusion_reasons={},
        )
    updated = apply_plan_projection_selection(
        projection, selected_operation_ids=frozenset({str(child.op_id)}),
        exclusion_reasons={str(directory.op_id): "unsupported"},
    )
    assert updated.nodes[0].selected_operation_count == 1


def test_filename_sort_uses_raw_basename_casefold_before_path_normalization() -> None:
    dotless_i = operation(
        OperationKind.COPY,
        source_path="ı.txt",
        target_path="ı.txt",
        source=file_stat(identity_index=6),
    )
    latin_j = operation(
        OperationKind.COPY,
        source_path="j.txt",
        target_path="j.txt",
        source=file_stat(identity_index=7),
    )
    projection = build_plan_projection(
        REQUEST_ID,
        _artifact(dotless_i, latin_j),
    )

    dotless_node = projection.node_for_id(
        projection.operation_node_id_by_id[str(dotless_i.op_id)]
    )
    assert dotless_node.filename_key == "ı.txt".casefold()
    ordered = sort_plan_projection(
        projection,
        PlanSortColumn.FILENAME,
        SortDirection.ASCENDING,
    )
    assert [node.display for node in _ordered_nodes(ordered) if node.parent_index == 0] == [
        "j.txt",
        "ı.txt",
    ]


@pytest.mark.parametrize("name", ("lowercase.txt", "MixedCase.txt", "ı.txt", "Straße.txt"))
def test_filename_key_shares_display_only_when_casefold_is_unchanged(name: str) -> None:
    copied = operation(
        OperationKind.COPY, source_path=name, target_path=name,
        source=file_stat(identity_index=8),
    )
    projection = build_plan_projection(REQUEST_ID, _artifact(copied))
    node = projection.node_for_id(projection.operation_node_id_by_id[str(copied.op_id)])
    assert node.display == name
    assert node.filename_key == name.casefold()
    if name == name.casefold():
        assert node.filename_key is node.display


def test_canonical_sort_reuses_source_nodes_and_returns_inverse_ranks() -> None:
    first = operation(
        OperationKind.COPY,
        source_path="alpha.txt",
        target_path="alpha.txt",
        source=file_stat(identity_index=8),
    )
    second = operation(
        OperationKind.COPY,
        source_path="beta.txt",
        target_path="beta.txt",
        source=file_stat(identity_index=9),
    )
    projection = build_plan_projection(REQUEST_ID, _artifact(first, second))

    canonical = sort_plan_projection(projection, PlanSortColumn.PATH, SortDirection.ASCENDING)
    assert canonical.projection is projection
    assert tuple(canonical.ordered_source_positions) == tuple(range(len(projection.nodes)))
    reversed_projection = sort_plan_projection(
        projection,
        PlanSortColumn.FILENAME,
        SortDirection.DESCENDING,
    )
    restored = sort_plan_projection(
        projection,
        PlanSortColumn.PATH,
        SortDirection.ASCENDING,
    )
    assert restored.projection.nodes is projection.nodes
    assert [node.display for node in _ordered_nodes(restored) if node.parent_index == 0] == [
        "alpha.txt",
        "beta.txt",
    ]


def test_real_sort_clones_no_source_nodes(monkeypatch) -> None:
    first = operation(
        OperationKind.COPY,
        source_path="alpha.txt",
        target_path="alpha.txt",
        source=file_stat(size=1, identity_index=10),
    )
    second = operation(
        OperationKind.COPY,
        source_path="beta.txt",
        target_path="beta.txt",
        source=file_stat(size=2, identity_index=11),
    )
    projection = build_plan_projection(REQUEST_ID, _artifact(first, second))
    original = projection_module.replace
    calls = 0

    def observed(value, **changes):
        nonlocal calls
        calls += 1
        return original(value, **changes)

    monkeypatch.setattr(projection_module, "replace", observed)

    ordered = sort_plan_projection(
        projection,
        PlanSortColumn.SIZE,
        SortDirection.DESCENDING,
    )

    assert calls == 0
    assert ordered.projection.nodes is projection.nodes
    assert [node.display for node in _ordered_nodes(ordered) if node.parent_index == 0] == [
        "beta.txt",
        "alpha.txt",
    ]


def test_canonical_order_does_not_assume_source_preorder_is_lexical() -> None:
    first = operation(OperationKind.COPY, source_path="alpha.txt", target_path="alpha.txt", source=file_stat(identity_index=12))
    second = operation(OperationKind.COPY, source_path="beta.txt", target_path="beta.txt", source=file_stat(identity_index=13))
    projection = build_plan_projection(REQUEST_ID, _artifact(first, second))
    nonlexical = replace(
        projection,
        nodes=(projection.nodes[0], replace(projection.nodes[1], rel_path_key="Z"), replace(projection.nodes[2], rel_path_key="A")),
    )

    order = sort_plan_projection(nonlexical, PlanSortColumn.PATH, SortDirection.ASCENDING)

    assert tuple(order.ordered_source_positions) == (0, 2, 1)
    assert tuple(order.order_rank_by_source_position) == (0, 2, 1)
    assert order.projection.nodes is nonlexical.nodes
    with pytest.raises(TypeError):
        order.ordered_source_positions[0] = 2  # type: ignore[index]


def test_canonical_order_breaks_equal_path_keys_by_node_id() -> None:
    first = operation(OperationKind.COPY, source_path="alpha.txt", target_path="alpha.txt", source=file_stat(identity_index=40))
    second = operation(OperationKind.COPY, source_path="beta.txt", target_path="beta.txt", source=file_stat(identity_index=41))
    projection = build_plan_projection(REQUEST_ID, _artifact(first, second))
    tied = replace(
        projection,
        nodes=(projection.nodes[0], replace(projection.nodes[1], rel_path_key="same", node_id="node-z"), replace(projection.nodes[2], rel_path_key="same", node_id="node-a")),
        position_by_node_id={projection.nodes[0].node_id: 0, "node-z": 1, "node-a": 2},
    )

    order = sort_plan_projection(tied, PlanSortColumn.PATH, SortDirection.ASCENDING)

    assert tuple(order.ordered_source_positions) == (0, 2, 1)
    assert tuple(order.order_rank_by_source_position) == (0, 2, 1)


@pytest.mark.parametrize("count", [0, 1])
def test_canonical_order_handles_empty_and_single_child(count: int) -> None:
    operations = () if count == 0 else (
        operation(OperationKind.COPY, source_path="only.txt", target_path="only.txt", source=file_stat(identity_index=42)),
    )
    projection = build_plan_projection(REQUEST_ID, _artifact(*operations))

    order = sort_plan_projection(projection, PlanSortColumn.PATH, SortDirection.ASCENDING)

    assert tuple(order.ordered_source_positions) == tuple(range(len(projection.nodes)))
    assert tuple(order.order_rank_by_source_position) == tuple(range(len(projection.nodes)))


def test_sort_refuses_invalid_source_tree_before_publishing_order() -> None:
    first = operation(OperationKind.COPY, source_path="alpha.txt", target_path="alpha.txt", source=file_stat(identity_index=14))
    projection = build_plan_projection(REQUEST_ID, _artifact(first))
    malformed = replace(
        projection,
        nodes=(replace(projection.nodes[0], is_container=False), projection.nodes[1]),
    )

    with pytest.raises(ValueError, match="leaf spans descendants"):
        sort_plan_projection(malformed, PlanSortColumn.PATH, SortDirection.ASCENDING)

    broken_parent = replace(
        projection,
        nodes=(projection.nodes[0], replace(projection.nodes[1], parent_index=99)),
    )
    with pytest.raises(ValueError, match="parent/subtree closure"):
        sort_plan_projection(broken_parent, PlanSortColumn.SIZE, SortDirection.DESCENDING)

    with pytest.raises(ValueError, match="permutation"):
        projection_module.PlanProjectionOrder(
            projection,
            projection_module.CompactUnsignedIntegers((0, 0), maximum=1),
            projection_module.CompactUnsignedIntegers((0, 1), maximum=1),
        )


@pytest.mark.parametrize(
    ("column", "direction", "expected"),
    [
        (PlanSortColumn.FILENAME, SortDirection.ASCENDING, (0, 1, 2, 3, 4)),
        (PlanSortColumn.FILENAME, SortDirection.DESCENDING, (0, 3, 2, 1, 4)),
        (PlanSortColumn.SIZE, SortDirection.ASCENDING, (0, 1, 2, 3, 4)),
        (PlanSortColumn.SIZE, SortDirection.DESCENDING, (0, 2, 3, 1, 4)),
        (PlanSortColumn.MTIME, SortDirection.ASCENDING, (0, 3, 2, 1, 4)),
        (PlanSortColumn.MTIME, SortDirection.DESCENDING, (0, 2, 1, 3, 4)),
    ],
)
def test_trusted_sort_matches_explicit_orders_for_all_real_sorts(
    column,
    direction,
    expected,
) -> None:
    first = operation(
        OperationKind.COPY,
        source_path="Å.txt",
        target_path="Å.txt",
        source=file_stat(size=7, mtime_ns=10, identity_index=15),
    )
    second = operation(
        OperationKind.COPY,
        source_path="z.txt",
        target_path="z.txt",
        source=file_stat(size=7, mtime_ns=20, identity_index=16),
    )
    third = operation(
        OperationKind.COPY,
        source_path="Beta.txt",
        target_path="Beta.txt",
        source=file_stat(size=3, mtime_ns=20, identity_index=17),
    )
    warning = ScanWarning(ScanWarningCode.ACCESS_DENIED, "unavailable", "detail")
    projection = build_plan_projection(
        REQUEST_ID, _artifact(first, second, third, warnings=(warning,))
    )
    root_children = [
        node for node in projection.nodes if node.parent_index == 0
    ]
    replacements = {
        root_children[0].position: "Z",
        root_children[1].position: "A",
        root_children[2].position: "M",
        root_children[3].position: "N",
    }
    nonlexical = replace(
        projection,
        nodes=tuple(
            replace(node, rel_path_key=replacements[node.position])
            if node.position in replacements
            else node
            for node in projection.nodes
        ),
    )
    canonical = sort_plan_projection(
        nonlexical, PlanSortColumn.PATH, SortDirection.ASCENDING
    )

    trusted = projection_module._sort_plan_projection_from_canonical(
        canonical, column, direction
    )

    assert tuple(trusted.ordered_source_positions) == expected
    assert tuple(trusted.order_rank_by_source_position)[0] == 0
    assert nonlexical.nodes[trusted.ordered_source_positions[-1]].row_kind == "notice"


def test_folder_size_rollup_nested_empty_duplicate_move_and_selection_independent() -> None:
    nested = operation(
        OperationKind.COPY,
        target_path=r"folder\deep\large.bin",
        source=file_stat(size=9, identity_index=100),
    )
    sibling = operation(
        OperationKind.COPY,
        target_path=r"folder\small.bin",
        source=file_stat(size=3, identity_index=101),
    )
    duplicate = operation(
        OperationKind.UPDATE,
        source_path="other.bin",
        target_path=r"folder\small.bin",
        source=file_stat(size=3, identity_index=102),
    )
    moved = operation(
        OperationKind.MOVE,
        target_path=r"folder\moved.bin",
        prior_target_path=r"old\moved.bin",
        target=file_stat(size=5, identity_index=103),
    )
    empty = operation(OperationKind.MKDIR, target_path=r"folder\empty")
    artifact = _artifact(nested, sibling, duplicate, moved, empty)
    selected = build_plan_projection(REQUEST_ID, artifact)
    deselected = build_plan_projection(
        REQUEST_ID,
        artifact,
        user_deselected=frozenset({nested.op_id}),
    )
    by_path = {node.rel_path_key: node for node in selected.nodes}
    assert by_path["FOLDER"].size == 17
    assert by_path["FOLDER\\DEEP"].size == 9
    assert by_path["FOLDER\\EMPTY"].size == 0
    assert next(node for node in selected.nodes if node.row_kind == "operation-group").size == 3
    assert by_path["FOLDER"].size == {
        node.rel_path_key: node for node in deselected.nodes
    }["FOLDER"].size
    assert all(
        node.size is None
        for node in selected.nodes
        if node.row_kind.startswith("prior-")
    )


def test_folder_size_conflict_unknown_blocked_and_incomplete_notes() -> None:
    conflict_a = operation(
        OperationKind.COPY,
        target_path=r"folder\conflict.bin",
        source=file_stat(size=4, identity_index=110),
    )
    conflict_b = operation(
        OperationKind.UPDATE,
        source_path="other.bin",
        target_path=r"folder\conflict.bin",
        source=file_stat(size=5, identity_index=111),
    )
    unknown = operation(OperationKind.COPY, target_path=r"folder\unknown.bin")
    blocked = replace(
        operation(
            OperationKind.COPY,
            target_path=r"folder\blocked.bin",
            source=file_stat(size=6, identity_index=112),
        ),
        blocked_reason=BlockedReason.UNSUPPORTED,
    )
    projection = build_plan_projection(
        REQUEST_ID,
        _artifact(conflict_a, conflict_b, unknown, blocked),
    )
    folder = next(node for node in projection.nodes if node.rel_path_key == "FOLDER")
    group = next(
        node for node in projection.nodes if node.row_kind == "operation-group"
    )
    assert group.size is None
    assert group.notice == "Partial size: conflicting facts"
    assert folder.size == 6
    assert folder.notice == "Partial size: incomplete file facts"

    incomplete = replace(
        _artifact(conflict_a),
        plan=replace(plan((conflict_a,)), source_complete=False),
    )
    incomplete_folder = next(
        node
        for node in build_plan_projection(REQUEST_ID, incomplete).nodes
        if node.rel_path_key == "FOLDER"
    )
    assert incomplete_folder.notice == "Partial size: incomplete file facts"


def test_folder_size_overflow_is_null_with_explicit_note() -> None:
    first = operation(
        OperationKind.NOOP,
        target_path=r"folder\first.bin",
        intended=file_stat(size=MAX_SIGNED_64, identity_index=120),
    )
    second = operation(
        OperationKind.NOOP,
        target_path=r"folder\second.bin",
        intended=file_stat(size=1, identity_index=121),
    )
    folder = next(
        node
        for node in build_plan_projection(REQUEST_ID, _artifact(first, second)).nodes
        if node.rel_path_key == "FOLDER"
    )
    assert folder.size is None
    assert folder.notice == "Partial size: overflow exceeds supported range"


def test_directory_cleanup_stat_is_a_zero_sized_folder_without_disclosure_change() -> None:
    directory_stat = replace(
        file_stat(size=0, identity_index=130),
        kind=EntryKind.DIRECTORY,
    )
    cleanup = operation(
        OperationKind.DELETE,
        source_path=None,
        target_path="empty",
        target=directory_stat,
    )
    row = next(
        node
        for node in build_plan_projection(REQUEST_ID, _artifact(cleanup)).nodes
        if node.rel_path_key == "EMPTY"
    )
    assert row.size == 0
    assert row.is_container is False
    assert row.is_directory is True


def test_size_sort_groups_known_unknown_files_then_directory_folders_both_directions() -> None:
    known = operation(
        OperationKind.NOOP,
        target_path="known.bin",
        intended=file_stat(size=2, identity_index=140),
    )
    unknown = operation(OperationKind.COPY, target_path="unknown.bin")
    nested = operation(
        OperationKind.NOOP,
        target_path=r"folder\nested.bin",
        intended=file_stat(size=5, identity_index=141),
    )
    directory_stat = replace(
        file_stat(size=0, identity_index=142),
        kind=EntryKind.DIRECTORY,
    )
    cleanup = operation(
        OperationKind.DELETE,
        source_path=None,
        target_path="empty",
        target=directory_stat,
    )
    projection = build_plan_projection(
        REQUEST_ID,
        _artifact(known, unknown, nested, cleanup),
    )
    for direction, expected in (
        (SortDirection.ASCENDING, ["KNOWN.BIN", "UNKNOWN.BIN", "EMPTY", "FOLDER"]),
        (SortDirection.DESCENDING, ["KNOWN.BIN", "UNKNOWN.BIN", "FOLDER", "EMPTY"]),
    ):
        order = sort_plan_projection(projection, PlanSortColumn.SIZE, direction)
        assert [
            node.rel_path_key
            for node in _ordered_nodes(order)
            if node.parent_index == 0
        ] == expected


def test_each_partial_size_cause_is_reported_independently() -> None:
    known = operation(
        OperationKind.COPY,
        target_path=r"folder\known.bin",
        source=file_stat(size=6, identity_index=150),
    )
    blocked = replace(
        known,
        blocked_reason=BlockedReason.UNSUPPORTED,
    )
    unknown = operation(OperationKind.COPY, target_path=r"folder\unknown.bin")
    conflict_a = operation(
        OperationKind.COPY,
        target_path=r"folder\conflict.bin",
        source=file_stat(size=1, identity_index=151),
    )
    conflict_b = operation(
        OperationKind.UPDATE,
        source_path="other.bin",
        target_path=r"folder\conflict.bin",
        source=file_stat(size=2, identity_index=152),
    )
    for operations, expected in (
        ((blocked,), "Partial size: incomplete file facts"),
        ((unknown,), "Partial size: incomplete file facts"),
        ((conflict_a, conflict_b), "Partial size: incomplete file facts"),
    ):
        projection = build_plan_projection(REQUEST_ID, _artifact(*operations))
        folder = next(node for node in projection.nodes if node.rel_path_key == "FOLDER")
        assert folder.notice == expected


def test_later_directory_member_cannot_erase_an_unknown_file_fact() -> None:
    unknown = replace(
        operation(OperationKind.DELETE, target_path=r"folder\same", source_path=None),
        op_id=OpId("1" * 32),
    )
    directory = replace(
        operation(OperationKind.MKDIR, target_path=r"folder\same"),
        op_id=OpId("2" * 32),
    )
    projection = build_plan_projection(REQUEST_ID, _artifact(unknown, directory))
    folder = next(node for node in projection.nodes if node.rel_path_key == "FOLDER")
    assert folder.size == 0
    assert folder.notice == "Partial size: incomplete file facts"


def test_overflow_folder_sorts_last_within_folders_in_both_directions() -> None:
    artifact = _artifact(
        operation(OperationKind.NOOP, target_path=r"overflow\large",
                  intended=file_stat(size=MAX_SIGNED_64)),
        operation(OperationKind.NOOP, target_path=r"overflow\extra",
                  intended=file_stat(size=1, identity_index=2)),
        operation(OperationKind.DELETE, target_path=r"small\removed", source_path=None,
                  target=file_stat(size=7, identity_index=3)),
        operation(OperationKind.COPY, target_path="unknown"),
    )
    projection = build_plan_projection(REQUEST_ID, artifact)
    small = next(node for node in projection.nodes if node.rel_path_key == "SMALL")
    assert small.size == 7
    for direction in (SortDirection.ASCENDING, SortDirection.DESCENDING):
        ordered = sort_plan_projection(projection, PlanSortColumn.SIZE, direction)
        assert [node.rel_path_key for node in _ordered_nodes(ordered)
                if node.parent_index == 0] == ["UNKNOWN", "SMALL", "OVERFLOW"]
