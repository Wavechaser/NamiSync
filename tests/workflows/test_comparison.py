"""A comparison uses only metadata, walk coverage and the two populations."""

from contextlib import closing
from dataclasses import replace
from uuid import uuid4

import pytest

from namisync.core.integrity import VerificationInvalidation, VerificationInvalidationReason
from namisync.core.models import (
    DirRecord, EntryKind, MetadataSnapshot, Root, ScanWarning, ScanWarningCode,
    UnsupportedReason, UnsupportedRecord,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.session import SessionState
from namisync.db.repositories import InventoryPresence, InventorySnapshot
from namisync.workflows import LocalWorkflowRuntime, comparison
from _db_fixtures import NOW, _file, _scan, attestation


class _Context:
    def __init__(self):
        self.events = []

    def emit(self, event):
        self.events.append(event)

    def checkpoint(self):
        pass


def _dir(path):
    return DirRecord(path, normalize_relative_path(path), 1, MetadataSnapshot(16, 1), None)


def _merge(left, right):
    result = comparison.merge_comparison(
        uuid4().hex, left, right, comparison._Admission(_Context()),
    )
    return {node.rel_path: result.rows[node.position] for node in result.tree.nodes}


def test_comparison_omits_nested_trash_folders_but_keeps_ordinary_files(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for root in (a, b):
        trash = root / "child" / ".synctrash"
        trash.mkdir(parents=True)
        (trash / root.name).write_bytes(b"old")
    (a / "child" / "live.bin").write_bytes(b"live")
    (b / "other").mkdir()
    (b / "other" / ".synctrash").write_bytes(b"ordinary")

    request = comparison.ComparisonRequest(uuid4().hex, str(a), str(b))
    with closing(LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")) as runtime:
        prepared = runtime.prepare_comparison(request)
        result = runtime.open_comparison(prepared.checkpoint).run(_Context())
        assert result.status is SessionState.COMPLETED
        snapshot = runtime.get_comparison(request.request_id)
        assert {node.rel_path for node in snapshot.tree.nodes} == {
            "", "child", r"child\live.bin", "other", r"other\.synctrash",
        }


def test_comparison_uses_planner_tolerance_attributes_size_and_both_spellings():
    a = _scan(None, tuple(_file(path, i + 1) for i, path in enumerate(
        ("equal", "outside", "hidden", "length", "Upper", "Conflict"),
    )))
    a = replace(a, profile=replace(a.profile, mtime_granularity_ns=1))
    b = replace(a, profile=replace(a.profile, mtime_granularity_ns=100),
                directories=(_dir("Conflict"),), files=(
                    replace(a.files[0], mtime_ns=a.files[0].mtime_ns + 100,
                            metadata=MetadataSnapshot(a.files[0].metadata.attributes ^ 32, 1)),
                    replace(a.files[1], mtime_ns=a.files[1].mtime_ns + 101),
                    replace(a.files[2], metadata=MetadataSnapshot(a.files[2].metadata.attributes ^ 2, 1)),
                    replace(a.files[3], size=a.files[3].size + 1),
                    replace(a.files[4], rel_path="upper"),
                ))
    for left, right in ((a, b), (b, a)):
        rows = _merge(left, right)
        assert rows["equal"].status == "same"
        for side, scan in ((rows["equal"].a, left), (rows["equal"].b, right)):
            assert side.modified == scan.files[0].mtime_ns
            assert side.attributes == scan.files[0].metadata.attributes
        for key in ("outside", "hidden", "length"):
            assert rows[key].status == "differs"
        assert rows["Conflict"].status == "type"
        case = rows[left.files[4].rel_path]
        assert case.status == "case"
        assert (case.a.path, case.b.path) == (left.files[4].rel_path, right.files[4].rel_path)
        assert rows[""].differences == 5


def test_unrecorded_comparison_shares_only_exact_side_values():
    left = _scan(None, (_file("same", 1), _file("changed", 2)))
    right = _scan(None, (_file("same", 3), _file("CHANGED".lower(), 4, size=8)))
    rows = _merge(left, right)
    assert rows["same"].a is rows["same"].b
    changed = rows["changed"]
    assert (changed.a.size, changed.b.size) == (7, 8)
    assert changed.a.path is changed.b.path


def test_coverage_is_local_and_missing_observations_below_unknown_folders_are_not_absent():
    blocked = UnsupportedRecord("hidden", normalize_relative_path("hidden"),
                                UnsupportedReason.ACCESS_DENIED, EntryKind.DIRECTORY)
    a = replace(_scan(None, (_file(r"folder\observed", 1), _file("Twin", 2), _file("twin", 3)),
                      complete=False, unsupported=(blocked,)),
                directories=(_dir("folder"),),
                warnings=(ScanWarning(ScanWarningCode.ENUMERATION_ERROR, "folder"),
                          ScanWarning(ScanWarningCode.CASE_COLLISION, "twin")))
    b = replace(_scan(None, (_file(r"folder\observed", 1), _file("Twin", 2),
                             _file(r"folder\sub\missing", 3), _file(r"hidden\missing", 4), _file("extra", 5))),
                directories=(_dir("folder"), _dir(r"folder\sub"), _dir("hidden")))
    for left, right, expected in ((a, b, "only-b"), (b, a, "only-a")):
        rows = _merge(left, right)
        assert rows["extra"].status == expected
        assert rows[r"folder\observed"].status == "same"
        assert rows["folder"].differences == 2
        for path in ("hidden", r"hidden\missing", "folder", r"folder\sub", r"folder\sub\missing", "Twin"):
            assert rows[path].status == "unreadable"

    root = replace(_scan(None, (), complete=False),
                   warnings=(ScanWarning(ScanWarningCode.ENUMERATION_ERROR, ""),))
    assert all(row.status == "unreadable" for path, row in _merge(root, b).items() if path)


def test_current_evidence_requires_exact_subject_live_scope_and_no_invalidation():
    file = _file("one", 1)
    valid = InventorySnapshot(
        "1", 1, file.rel_path, file.rel_path_key, EntryKind.FILE, InventoryPresence.PRESENT, file.stat,
        attestation(file.stat), NOW, NOW, "current", None, None, None, None, None,
    )
    assert comparison._evidence(file, valid, "current") == ("current", valid.attestation.content.digest)
    copied = replace(valid, observed=replace(file.stat, metadata=replace(file.metadata)))
    recorded = comparison._readback(file, copied, "current")[2]
    assert recorded.stat == copied.observed
    assert recorded.stat.metadata is file.metadata
    for different in (
        replace(valid, rel_path="ONE"),
        replace(valid, scope_token="previous"),
        replace(valid, presence=InventoryPresence.MISSING),
        replace(valid, observed=replace(file.stat, nlink=2)),
        replace(valid, observed=replace(file.stat, mtime_ns=file.mtime_ns + 1)),
    ):
        assert comparison._readback(file, different, "current")[2] is None
    assert comparison._evidence(file, None, "current") == ("missing", None)
    assert comparison._evidence(file, replace(valid, presence=InventoryPresence.MISSING), "current") == ("missing", None)
    for stale in (
        replace(valid, scope_token="previous"),
        replace(valid, observed=_file("one", 2).stat),
        replace(valid, attestation=attestation(_file("one", 2).stat)),
        replace(valid, attestation=attestation(replace(file.stat, mtime_ns=file.stat.mtime_ns + 1))),
        *(replace(valid, invalidation=VerificationInvalidation(NOW, reason)) for reason in VerificationInvalidationReason),
    ):
        assert comparison._evidence(file, stale, "current") == ("stale", None)


def test_comparison_crossings():
    ctx = _Context()
    counter = comparison._Admission(ctx)
    counter.require_source_rows(120_000)
    assert not ctx.events
    counter.require_source_rows(120_001)
    counter.require_source_rows(150_000)
    assert counter.large and len(ctx.events) == 1
    with pytest.raises(comparison._TooLarge):
        counter.require_source_rows(150_001)


@pytest.mark.parametrize("a, b, rows, large", [
    ("abc", "abc", 3, False), ("abcd", "abcd", 4, True), ("abcde", "abcde", 5, True),
    ("ab", "c", 3, False), ("ab", "cd", 4, True), ("abc", "de", 5, True),
    ("abc", "def", None, True), ("abcdef", "abc", None, True), ("", "abcdef", None, True),
])
def test_independent_populations_and_merged_population(monkeypatch, a, b, rows, large):
    monkeypatch.setattr(comparison, "_ADVISORY", 3)
    monkeypatch.setattr(comparison, "_LIMIT", 5)
    request = comparison.ComparisonRequest(uuid4().hex, r"C:\a", r"C:\b")
    sample = _scan(None, ())
    checkpoint = comparison.ComparisonCheckpoint(request, (sample.volume_id, sample.volume_id))
    published = []

    class Scanner:
        def scan(self, root, ignores, ctx, *, population_admission):
            names = a if root == Root(request.a, "a") else b
            return replace(sample, root=root, files=tuple(_file(n, i + 1) for i, n in enumerate(names)))

    ctx = _Context()
    outcome = comparison.ComparisonInvocation(
        checkpoint, Scanner(), lambda _: sample.volume_id, lambda _, v: published.append(v),
    ).run(ctx)
    assert sum(event.phase == "comparison-large" for event in ctx.events) == int(large)
    if rows is None:
        assert outcome.status == SessionState.REFUSED and not published
    else:
        snapshot, = published
        assert len(snapshot.rows) == rows + 1 and snapshot.large is large
        assert outcome.status == SessionState.COMPLETED


@pytest.mark.parametrize("warning", [ScanWarningCode.ROOT_UNAVAILABLE, ScanWarningCode.VOLUME_UNAVAILABLE])
def test_root_became_unavailable_after_volume_was_observed(warning):
    request = comparison.ComparisonRequest(uuid4().hex, "C:\\a\\", r"C:\b")
    assert request.a == r"C:\a"
    sample = _scan(None, (_file("opposite", 1),))
    checkpoint = comparison.ComparisonCheckpoint(request, (sample.volume_id, sample.volume_id))

    class Scanner:
        def scan(self, root, ignores, ctx, *, population_admission):
            if root.path == request.a:
                return replace(sample, root=root)
            return replace(sample, root=root, files=(), complete=False, warnings=(ScanWarning(warning, None),))

    outcome = comparison.ComparisonInvocation(
        checkpoint, Scanner(), lambda _: sample.volume_id, lambda *_: pytest.fail("published on root failure"),
    ).run(_Context())
    assert outcome.status is SessionState.REFUSED


def test_volume_changed_while_waiting_does_not_walk_either_tree():
    request = comparison.ComparisonRequest(uuid4().hex, r"C:\a", r"C:\b")
    volume = _scan(None, ()).volume_id
    checkpoint = comparison.ComparisonCheckpoint(request, (volume, volume))

    def disconnected(_):
        raise OSError

    outcome = comparison.ComparisonInvocation(
        checkpoint, None, disconnected, lambda *_: pytest.fail("published after volume change"),
    ).run(_Context())
    assert outcome.status is SessionState.REFUSED
