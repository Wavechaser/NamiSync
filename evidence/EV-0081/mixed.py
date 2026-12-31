"""O34 mixed-plan controls. Run with PYTHONHASHSEED=7 and a frozen sibling tree."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import os, sys

root = Path(__file__).resolve().parent / sys.argv[1]
assert (root / "namisync").is_dir() and os.environ["PYTHONHASHSEED"] == "7"
os.environ["LOCALAPPDATA"] = str(root.parent)
sys.path[:0] = [str(root), str(root / "tests" / "planner")]
from test_planner import _scan, _file, _dir, _unsupported, SOURCE_VOLUME, TARGET_VOLUME
from namisync.core.models import FileIdentity
from namisync.core.pathing import normalize_relative_path as key
from namisync.core.planning import (Assignment, DestinationAssignment, MappingPair,
    MappingSnapshot, OperationKind, SyncOptions, canonical_json_bytes, plan_projection)
from namisync.core.preflight import Verdict
from namisync.modules.planner import plan
from namisync.workflows.models import PlanRequest, PlanArtifact
from namisync.workflows.plan_projection import (build_plan_projection,
    apply_plan_projection_selection, PlanSortColumn, SortDirection)
from namisync.workflows.selection import derive_execution_selection
from namisync.interfaces.web.plan_review import PlanReviewState

class Remap:
    name, version = "remap", "1"
    paths = {"a.raw": "both", "a.xmp": "both", "Mixed": "mIXED", "in": "out"}

    def assign(self, records, meta, target):
        items = []
        for row in records:
            dest = self.paths.get(row.rel_path, row.rel_path)
            items.append(DestinationAssignment(row.rel_path, row.rel_path_key, dest,
                key(dest), group_id="pair" if dest == "both" else None))
        return Assignment(self.name, self.version, tuple(items))

deep = "目录" * 70
parent = deep + "\\" + "é界" * 70
long_path = parent + "\\𠮷e\u0301.txt"
src = [*map(_file, (*Remap.paths, "same", "update", "KEEP", "occupied", long_path)),
       *(_file(fr"new\{n}.bin", size=n+1) for n in range(256))]
dst = [_file("same"), _file("update", size=22), _file("keep"), _file("extra")]
pairs = []
for n in (1, 2):
    s, t = FileIdentity("SRC", n), FileIdentity("DST", n)
    prior = fr"old\{n}.txt"
    src.append(_file(fr"new\{n}.txt", identity=s, size=10*n))
    dst.append(_file(prior, identity=t))
    pairs.append(MappingPair(key(prior), prior, key(prior), s, t))
source = _scan("source", SOURCE_VOLUME, files=tuple(src), unsupported=(_unsupported("cloud"),),
               directories=tuple(map(_dir, ("new", deep, parent))))
target = _scan("target", TARGET_VOLUME, files=tuple(dst), directories=(_dir("old"), _dir("occupied")))
mapping = MappingSnapshot(SOURCE_VOLUME, TARGET_VOLUME, tuple(pairs))
digest = sha256()

def record(*values):
    digest.update(repr(values).encode("utf-8"))

for path, wrong in (("out", "IN"), ("mIXED", "OUT"), (r"..\escape", "IN")):
    try:
        DestinationAssignment("Mixed" if path == "mIXED" else "in", "MIXED" if path == "mIXED" else "IN", path, wrong)
    except ValueError as exc:
        record(path, type(exc).__name__, str(exc))
    else:
        raise AssertionError(path)
print("rejected=3 unicode_chars=", len(long_path))

for policy in (SyncOptions(propagate_source_casing=True), SyncOptions(destination_policy=Remap())):
    value = plan(source, target, mapping, policy)
    operations = value.operations
    kinds = Counter(op.kind.value for op in operations)
    blocked = Counter(op.blocked_reason.value for op in operations if op.blocked)
    if policy.propagate_source_casing:
        assert set(kinds) == set(OperationKind)
    else:
        assert blocked["destination_collision"] == 2
        assert {op.source_rel_path: op.target_rel_path for op in operations
                if op.source_rel_path in Remap.paths} == Remap.paths
    assert any(op.target_rel_path == long_path for op in operations)
    record(value, canonical_json_bytes(plan_projection(value)), value.fingerprint)
    request = PlanRequest("1"*32, source.root.path, target.root.path, policy)
    artifact = PlanArtifact.from_scans(request, source, target, value, Verdict(True, (), SimpleNamespace()))
    view = build_plan_projection(request.request_id, artifact)
    record(view)
    allowed = derive_execution_selection(value).selection
    parent_id = next(op.op_id for op in operations if op.target_rel_path == "new")
    counts, windows = [], 0
    for revision, excluded in enumerate((frozenset(), frozenset({parent_id}), allowed, frozenset())):
        decision = derive_execution_selection(value, user_deselected=excluded)
        counts.append(len(decision.selection))
        view = apply_plan_projection_selection(view, selected_operation_ids=decision.selection,
            exclusion_reasons={item.op_id: item.reason for item in decision.exclusions})
        assert view == build_plan_projection(request.request_id, artifact, user_deselected=excluded)
        record(excluded, decision, view)
        state = PlanReviewState("task-"+request.request_id, request.request_id, view, revision,
            request.source_path, request.target_path, decision.requires_destructive_confirmation,
            decision.irreversible_update_count, decision.destructive_operation_count,
            decision.irreversible_operation_count, asdict(decision.destructive_operation_counts),
            decision.required_bytes)
        for filters in (None, (), ("blocked",), ("copy", "move", "move_update")):
            if filters is not None:
                state.update(expected_revision=state.view_revision, search_query="", filters=frozenset(filters),
                    sort_column=PlanSortColumn.FILENAME, sort_direction=SortDirection.DESCENDING,
                    collapse_node_id=None, collapsed=None)
            record(state.summary(), tuple(state.current_order.ordered_source_positions),
                   tuple(state.current_order.order_rank_by_source_position),
                   tuple(state.current_sequence.visible_source_positions))
            total = len(state.current_sequence.visible_source_positions)-1
            for offset in range(0, total, 256):
                window = state.window(expected_revision=state.view_revision, offset=offset, limit=256)
                assert window["total"] == total and len(window["rows"]) == min(total-offset, 256)
                record(window)
                windows += 1
    print(value.assignment.policy_name, value.fingerprint, len(operations), dict(kinds), dict(blocked),
          "nodes", len(view.nodes), "selected", counts, "windows", windows)
print(digest.hexdigest())
