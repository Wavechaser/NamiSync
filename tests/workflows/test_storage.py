"""Storage tasks publish only a completed in-memory census."""

import _winapi
from contextlib import closing
from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from namisync.core.session import Canceled, SessionState
from namisync.modules import scanner
from namisync.workflows import (
    ComparisonRequest, LocalWorkflowRuntime, StorageLocationUnavailable, StorageRequest, disk_scheduling, storage,
)


@pytest.fixture
def runtime(tmp_path):
    with closing(LocalWorkflowRuntime(tmp_path / "ledger.db", tmp_path / "history.db")) as runtime:
        yield runtime
    assert not (tmp_path / "ledger.db").exists()
    assert not (tmp_path / "history.db").exists()


def _scan(runtime, folder):
    prepared = runtime.prepare_storage(StorageRequest("read", str(folder)))
    invocation = runtime.open_storage(prepared.checkpoint)
    assert invocation.snapshot() is prepared.checkpoint
    result = invocation.run(SimpleNamespace(checkpoint=lambda: None))
    assert result.status == SessionState.COMPLETED
    return runtime.get_storage("read")


def test_storage_custody_and_snapshot_lifetime(runtime, tmp_path, monkeypatch):
    trash = tmp_path / ".synctrash"
    trash.mkdir()
    (trash / "previous").write_bytes(b"abc")
    name = "new.synctmp-" + "a" * 32 + "-" + "f" * 32
    (tmp_path / name).write_bytes(b"de")
    (tmp_path / "desktop.ini").hardlink_to(tmp_path / name)
    prepared = runtime.prepare_storage(StorageRequest("read", str(tmp_path)))
    compare = runtime.prepare_comparison(ComparisonRequest("pair", str(tmp_path), str(tmp_path)))
    assert len(prepared.resources) == 1 and prepared.resources == compare.resources
    monkeypatch.setattr(disk_scheduling, "volume_name", lambda path: path)
    monkeypatch.setattr(disk_scheduling, "disk_facts", lambda path: (SimpleNamespace(disk_number=32),))
    monkeypatch.setattr(disk_scheduling, "counts_as_spinning", lambda fact: True)
    assert disk_scheduling.read_disk_scheduling_keys(prepared.checkpoint) == {("disk", 32)}
    snapshot = _scan(runtime, tmp_path)
    assert not snapshot.volume and snapshot.used is None and not snapshot.unread
    assert snapshot.repeated_bytes is None
    root, child = snapshot.folders
    assert isinstance(snapshot.folders, tuple)
    with pytest.raises(FrozenInstanceError):
        root.size = 0
    assert (root.size, root.files, root.folders, root.direct_files, root.direct_bytes) == (7, 3, 1, 2, 4)
    assert child.size == 3 and child.owned and snapshot.path(1) == str(trash)
    first = snapshot.listing(0)
    assert first.children == (1,) and not first.changed and first.error is None
    assert {f.name: f.owned for f in first.files} == {name: True, "desktop.ini": False}
    (tmp_path / "extra").write_bytes(b"more")
    assert snapshot.listing(0).changed and root.size == 7
    assert not snapshot.listing(1).changed
    runtime.drop_storage("read")
    runtime.drop_storage("read")
    with pytest.raises(KeyError):
        runtime.get_storage("read")


def test_storage_child_ranges_follow_scanner_order(runtime, tmp_path):
    for path in ("a/one/deep", "a/two", "empty", "z/three", "z/four"):
        (tmp_path / path).mkdir(parents=True)
    snapshot = _scan(runtime, tmp_path)
    parents = [folder.parent for folder in snapshot.folders]
    assert parents[0] is None and parents[1:] == sorted(parents[1:])
    for index in range(len(parents)):
        expected = tuple(i for i, parent in enumerate(parents) if parent == index)
        assert tuple(snapshot.child_range(index)) == expected
        assert snapshot.listing(index).children == expected
        assert snapshot.failed_listing(index, "busy").children == expected


@pytest.mark.parametrize("replacement", ("vanished", "file", "folder", "junction", "root", "same"))
def test_focused_read_requires_original_child_and_root(runtime, tmp_path, replacement, monkeypatch):
    root = tmp_path / "root"
    parent = root / "parent"
    child = parent / "child"
    child.mkdir(parents=True)
    (child / "original").write_bytes(b"1234")
    snapshot = _scan(runtime, root)
    assert snapshot.listing(2).files[0].name == "original"
    old = tmp_path / "moved"
    if replacement == "root":
        root.rename(old)
        child.mkdir(parents=True)
    else:
        parent.rename(old)
        if replacement == "same":
            _winapi.CreateJunction(str(old), str(parent))
            assert snapshot.listing(2).files[0].name == "original"
            assert snapshot.listing(1) == storage.StorageListing((2,), error="unavailable")
            return
        elif replacement == "junction":
            other = tmp_path / "other"
            (other / "child").mkdir(parents=True)
            _winapi.CreateJunction(str(other), str(parent))
        elif replacement == "file":
            parent.touch()
        elif replacement == "folder":
            child.mkdir(parents=True)
    monkeypatch.setattr(scanner, "_storage_page", lambda *a: pytest.fail("entered replacement"))
    assert snapshot.listing(2) == storage.StorageListing((), error="unavailable")
    assert snapshot.folders[2].size == 4
    assert snapshot.listing(1).children == (2,)


def test_network_refusal_before_path_admission(runtime, monkeypatch):
    monkeypatch.setattr(scanner, "admit_root", lambda *a: pytest.fail("network probe"))
    with pytest.raises(StorageLocationUnavailable, match="local"):
        runtime.prepare_storage(StorageRequest("read", r"\\server\share"))


def test_unreadable_child_rolls_up_coverage_and_keeps_partial_bytes(runtime, tmp_path, monkeypatch):
    hidden = tmp_path / "parent" / "denied"
    hidden.mkdir(parents=True)
    (hidden.parent / "ok").write_bytes(b"abc")
    original = scanner._StorageReader._open

    def listing(self, path):
        if path == str(hidden):
            raise PermissionError
        return original(self, path)

    monkeypatch.setattr(scanner._StorageReader, "_open", listing)
    snapshot = _scan(runtime, tmp_path)
    assert snapshot.unread and all(folder.unread for folder in snapshot.folders)
    assert [folder.size for folder in snapshot.folders] == [3, 3, None]
    assert snapshot.folders[2].allocated is None
    assert snapshot.listing(2).error == "unavailable"


def test_failed_listing_passes_measured_files_and_queued_children_to_ancestors(runtime, tmp_path, monkeypatch):
    parent = tmp_path / "parent"
    child = parent / "child"
    child.mkdir(parents=True)
    (parent / "direct").write_bytes(b"abc")
    (child / "inside").write_bytes(b"defg")
    entries = scanner._StorageReader.entries

    def listing(self, path, identity):
        for entry in entries(self, path, identity):
            name, directory, size, allocation, *metadata = entry
            yield name, directory, size, allocation if directory else 4096, *metadata
        if path == str(parent):
            raise PermissionError

    monkeypatch.setattr(scanner._StorageReader, "entries", listing)
    snapshot = _scan(runtime, tmp_path)
    root, failed, listed = snapshot.folders
    assert (root.size, root.files, root.folders) == (7, 2, 2)
    assert (root.allocated, failed.allocated, listed.allocated) == (8192, None, 4096)
    assert failed.direct_allocated == 4096
    assert root.unread and not root.incomplete
    assert failed.unread and failed.incomplete and not failed.skipped
    assert failed.size is None and failed.direct_bytes == 3
    assert listed.size == 4 and not listed.unread


def test_changed_root_during_custody_wait_is_refused(runtime, tmp_path):
    chosen = tmp_path / "chosen"
    chosen.mkdir()
    prepared = runtime.prepare_storage(StorageRequest("read", str(chosen)))
    chosen.rename(tmp_path / "old")
    chosen.mkdir()
    result = runtime.open_storage(prepared.checkpoint).run(SimpleNamespace(checkpoint=lambda: None))
    assert result.status == SessionState.REFUSED and result.error.type_name == "FolderUnavailable"
    with pytest.raises(KeyError):
        runtime.get_storage("read")


@pytest.mark.parametrize("focus", [False, True])
def test_root_replaced_after_child_listing_discards_result(runtime, tmp_path, monkeypatch, focus):
    chosen = tmp_path / "chosen"
    child = chosen / "child"
    child.mkdir(parents=True)
    (child / "file").write_bytes(b"abc")
    prepared = runtime.prepare_storage(StorageRequest("read", str(chosen)))
    if focus:
        snapshot = _scan(runtime, chosen)
    entries = scanner._StorageReader.entries

    def listing(self, path, identity):
        yield from entries(self, path, identity)
        if path == str(child):
            chosen.rename(tmp_path / "old")
            chosen.mkdir()

    monkeypatch.setattr(scanner._StorageReader, "entries", listing)
    if focus:
        assert snapshot.listing(1) == storage.StorageListing((), error="unavailable")
        assert (tmp_path / "old").exists()
        return
    result = runtime.open_storage(prepared.checkpoint).run(SimpleNamespace(checkpoint=lambda: None))
    assert (tmp_path / "old").exists()
    assert result.status == SessionState.REFUSED and result.error.type_name == "FolderUnavailable"
    with pytest.raises(KeyError):
        runtime.get_storage("read")


def test_cancellation_during_walk_leaves_no_snapshot(runtime, tmp_path):
    (tmp_path / "sub").mkdir()
    prepared = runtime.prepare_storage(StorageRequest("read", str(tmp_path)))
    checks = 0

    def cancel():
        nonlocal checks
        checks += 1
        if checks == 5:
            raise Canceled

    with pytest.raises(Canceled):
        runtime.open_storage(prepared.checkpoint).run(SimpleNamespace(checkpoint=cancel))
    with pytest.raises(KeyError):
        runtime.get_storage("read")


def test_cancellation_during_fold_leaves_no_snapshot(runtime, tmp_path, monkeypatch):
    (tmp_path / "one").mkdir()
    (tmp_path / "two").mkdir()
    prepared = runtime.prepare_storage(StorageRequest("read", str(tmp_path)))
    census = scanner.walk_storage(prepared.checkpoint.root, lambda: None)
    monkeypatch.setattr(storage, "walk_storage", lambda *_: census)

    def cancel():
        if census[0][0].folders == 1:
            raise Canceled

    with pytest.raises(Canceled):
        runtime.open_storage(prepared.checkpoint).run(SimpleNamespace(checkpoint=cancel))
    with pytest.raises(KeyError):
        runtime.get_storage("read")


@pytest.mark.parametrize("fold", [False, True])
@pytest.mark.parametrize("sizes", [(storage.MAX_SIGNED_64, 1), (1, storage.MAX_SIGNED_64)])
def test_size_overflow_refuses_publication(runtime, tmp_path, monkeypatch, fold, sizes):
    prepared = runtime.prepare_storage(StorageRequest("read", str(tmp_path)))

    def entries(self, path, identity):
        if path == str(tmp_path):
            yield "large", False, *sizes, 0, False, False, None
            if fold:
                yield "sub", True, None, None, 0, False, False, None
                return
        yield "extra", False, 1, 1, 0, False, False, None

    monkeypatch.setattr(scanner._StorageReader, "entries", entries)
    result = runtime.open_storage(prepared.checkpoint).run(SimpleNamespace(checkpoint=lambda: None))
    assert result.status == SessionState.REFUSED and result.error.type_name == "StorageSize"
    with pytest.raises(KeyError):
        runtime.get_storage("read")


@pytest.mark.parametrize("sizes", [(10, 2), (1, 20)])
def test_focused_read_checks_each_sum_for_drift_and_overflow(runtime, tmp_path, monkeypatch, sizes):
    def entries(self, path, identity):
        yield "first", False, *first, 1, False, False, None
        yield "second", False, 1, 1, 1, False, False, None

    monkeypatch.setattr(scanner._StorageReader, "entries", entries)
    first = (1, 2)
    snapshot = _scan(runtime, tmp_path)
    assert not snapshot.listing(0).changed
    first = sizes
    live = snapshot.listing(0)
    assert live.changed and (live.files[0].size, live.files[0].allocated) == sizes
    first = (storage.MAX_SIGNED_64, 2) if sizes[0] == 10 else (1, storage.MAX_SIGNED_64)
    assert snapshot.listing(0) == storage.StorageListing((), error="incomplete")
    assert (snapshot.folders[0].size, snapshot.folders[0].allocated) == (2, 3)


def test_first_excess_refuses_publication_before_any_child_read(runtime, tmp_path, monkeypatch):
    prepared = runtime.prepare_storage(StorageRequest("read", str(tmp_path)))

    def entries(self, path, identity):
        assert path == str(tmp_path)
        yield "queued", True, None, None, 0, False, False, None
        for i in range(999_999):
            yield str(i), True, None, None, 0, False, True, None
        pytest.fail("read on past first excess")

    monkeypatch.setattr(scanner._StorageReader, "entries", entries)
    result = runtime.open_storage(prepared.checkpoint).run(SimpleNamespace(checkpoint=lambda: None))
    assert result.status == SessionState.REFUSED and result.error.type_name == "StorageLimit"
    assert result.error.message == "More than 1,000,000 folders. Choose a smaller folder."
    with pytest.raises(KeyError):
        runtime.get_storage("read")


def test_volume_summary_includes_windows(runtime, tmp_path, monkeypatch):
    windows = tmp_path / "Windows"
    windows.mkdir()
    (windows / "system").write_bytes(b"1234")
    (tmp_path / "visible").write_bytes(b"12345")
    monkeypatch.setattr(scanner.StorageRoot, "volume", True)
    monkeypatch.setattr(storage, "drive_info", lambda path: SimpleNamespace(total=10, free=1))
    snapshot = _scan(runtime, tmp_path)
    assert snapshot.volume and snapshot.used == 9 and snapshot.scanned == snapshot.folders[0].allocated
    assert snapshot.capacity == 10
    assert snapshot.folders[0].size == 9 and snapshot.folders[0].folders == 1
    included = snapshot.folders[1]
    assert included.name == "Windows" and not included.skipped and included.size == 4
    assert snapshot.listing(1).files[0].name == "system"
    assert not snapshot.listing(0).changed


def test_drive_correction_spans_sibling_folders_without_changing_by_name_totals(runtime, tmp_path, monkeypatch):
    left, right = tmp_path / "left", tmp_path / "right"
    left.mkdir()
    right.mkdir()
    original = left / "original"
    original.write_bytes(b"a" * 8192)
    (left / "alias").hardlink_to(original)
    (right / "alias").hardlink_to(original)
    (right / "other").write_bytes(b"a" * 8192)
    monkeypatch.setattr(scanner.StorageRoot, "volume", True)
    monkeypatch.setattr(storage, "drive_info", lambda path: SimpleNamespace(total=None, free=None))
    snapshot = _scan(runtime, tmp_path)
    root = snapshot.folders[0]
    assert root.size == 4 * 8192 and root.direct_allocated == 0
    by_name = []
    for i, folder in enumerate(snapshot.folders[1:], 1):
        listing = snapshot.listing(i)
        assert not listing.changed and not listing.error
        assert folder.allocated == folder.direct_allocated == sum(file.allocated for file in listing.files)
        by_name.extend(file.allocated for file in listing.files if file.name != "other")
    assert root.allocated == sum(folder.allocated for folder in snapshot.folders[1:])
    assert len(by_name) == 3 and snapshot.repeated_bytes == sum(by_name) - max(by_name) > 0
    assert snapshot.scanned == root.allocated - snapshot.repeated_bytes


def test_transition_to_largest_files_counts_folders_and_breaks_ties(runtime, tmp_path, monkeypatch):
    (tmp_path / "sub").mkdir()
    snapshot = _scan(runtime, tmp_path)
    assert (storage._FULL_LISTING, storage._LARGEST_FILES) == (32_768, 4_096)

    def entries(root, chain, check):
        for i in range(32_767, 0, -1):
            yield scanner.StorageEntry(str(i).zfill(5), False, 4 - i % 4, i % 4, 1, False, False)
        yield scanner.StorageEntry("sub", True, None, None, 1, False, False)
        if extra:
            yield scanner.StorageEntry("largest", False, 1, 9, 1, False, False)

    monkeypatch.setattr(storage, "list_storage", entries)
    extra = False
    full = snapshot.listing(0)
    assert not full.limited and len(full.files) == 32_767 and full.children == (1,)
    extra = True
    limited = snapshot.listing(0)
    assert limited.limited and limited.children == (1,) and len(limited.files) == 4096
    assert {f.name for f in limited.files} == {"largest"} | {f"{i:05d}" for i in range(3, 4095*4, 4)}
    assert limited.omitted_files == 32_768 - 4096
    assert limited.omitted_bytes == sum(f.allocated for f in full.files) - 4095*3
    assert limited.omitted_logical == sum(f.size for f in full.files) - 4095


@pytest.mark.parametrize("logical, allocated", [(123, None), (None, 0)])
def test_omitted_sizes_are_independent(runtime, tmp_path, monkeypatch, logical, allocated):
    snapshot = _scan(runtime, tmp_path)
    monkeypatch.setattr(storage, "_FULL_LISTING", 1)
    monkeypatch.setattr(storage, "_LARGEST_FILES", 1)

    def entries(root, chain, check):
        yield scanner.StorageEntry("omitted", False, logical, allocated, 0, False, False)
        yield scanner.StorageEntry("kept", False, 1, 1, 0, False, False)

    monkeypatch.setattr(storage, "list_storage", entries)
    listing = snapshot.listing(0)
    assert listing.limited and listing.files[0].name == "kept"
    assert (listing.omitted_logical, listing.omitted_bytes) == (logical, allocated)


@pytest.mark.parametrize("failure", ["timeout", "unavailable", "unsupported-name", "incomplete"])
def test_incomplete_listing_discards_survivors_and_omitted_totals(runtime, tmp_path, monkeypatch, failure):
    snapshot = _scan(runtime, tmp_path)
    monkeypatch.setattr(storage, "_FULL_LISTING", 2)
    monkeypatch.setattr(storage, "_LARGEST_FILES", 1)

    def entries(root, chain, check):
        for i in range(4):
            yield scanner.StorageEntry(str(i), False, i, i, 1, False, False)
        if failure == "timeout":
            monkeypatch.setattr(storage, "monotonic", lambda: float("inf"))
        elif failure == "unavailable":
            raise PermissionError
        else:
            raise scanner.StorageEntryError(failure)

    monkeypatch.setattr(storage, "list_storage", entries)
    assert snapshot.listing(0) == storage.StorageListing((), error=failure)
