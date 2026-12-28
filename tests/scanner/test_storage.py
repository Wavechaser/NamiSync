"""Listing-only observations, directory admission and no-follow guards."""

import _winapi
import stat
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from namisync.modules import scanner


def test_directory_limit_charged_on_enqueue_including_unreadable(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    assert scanner.STORAGE_DIRECTORY_LIMIT == 100_000
    calls = []
    count = 99_999

    def entries(root, path, check):
        calls.append(path)
        for i in range(count):
            yield scanner.StorageEntry(str(i), True, None, 0, False, False, True)
        if count == 100_000:
            pytest.fail("read on past first excess")

    monkeypatch.setattr(scanner, "_storage_entries", entries)
    result = scanner.walk_storage(root, lambda: None)
    assert len(result) == 100_000 and all(d.incomplete for d in result[1:])
    del result
    count += 1
    with pytest.raises(scanner.StorageLimit):
        scanner.walk_storage(root, lambda: None)
    assert calls == [str(tmp_path), str(tmp_path)]


def test_ordinary_folders_are_bounded_before_any_child_is_probed(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(scanner, "STORAGE_DIRECTORY_LIMIT", 2)
    original = scanner.NativeScannerBackend.lstat

    def only_root(self, path):
        assert path not in {str(tmp_path / "first"), str(tmp_path / "second")}
        return original(self, path)

    monkeypatch.setattr(scanner.NativeScannerBackend, "lstat", only_root)
    with pytest.raises(scanner.StorageLimit):
        scanner.walk_storage(root, lambda: None)


def test_unreadable_and_linked_folders_are_retained_without_entering_links(tmp_path, monkeypatch):
    chosen = tmp_path / "chosen"
    denied = chosen / "denied"
    denied.mkdir(parents=True)
    (chosen / "ok").write_bytes(b"ok")
    _winapi.CreateJunction(str(tmp_path), str(chosen / "link"))
    original = scanner.NativeScannerBackend.scandir

    def guarded(self, path):
        if path == str(denied):
            raise PermissionError
        assert path == str(chosen)
        return original(self, path)

    monkeypatch.setattr(scanner.NativeScannerBackend, "scandir", guarded)
    root = scanner.storage_root(str(chosen))
    parent, *children = scanner.walk_storage(root, lambda: None)
    assert parent.direct_files == 1 and parent.direct_bytes == 2
    assert {child.name for child in children} == {"denied", "link"}
    assert all(not child.listed and child.incomplete for child in children)
    assert {child.name: child.skipped for child in children} == {"denied": False, "link": True}
    with pytest.raises(OSError):
        scanner.storage_root(str(chosen / "link"))


def test_walk_checks_root_only_at_boundaries_even_on_child_failure(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    parent = tmp_path / "parent"
    denied = parent / "denied"
    denied.mkdir(parents=True)
    events = []
    admit = scanner.admit_root
    scandir = scanner.NativeScannerBackend.scandir

    def admission(authority):
        events.append("check")
        return admit(authority)

    def listing(self, path):
        events.append(path)
        if path == str(denied):
            raise PermissionError
        return scandir(self, path)

    monkeypatch.setattr(scanner, "admit_root", admission)
    monkeypatch.setattr(scanner.NativeScannerBackend, "scandir", listing)
    walk = scanner.walk_storage(root, lambda: None)
    assert events == ["check", str(tmp_path), str(parent), str(denied), "check"]
    assert walk[2].incomplete and not walk[2].listed

    events.clear()
    list(scanner.list_storage(root, scanner.storage_chain(walk, 1), lambda: None))
    assert events == ["check", str(parent), "check"]


def test_walk_rechecks_ancestors_below_root(tmp_path, monkeypatch):
    chosen = tmp_path / "chosen"
    parent = chosen / "parent"
    child = parent / "child"
    child.mkdir(parents=True)
    entries = scanner._storage_entries

    def listing(root, path, check):
        assert path != str(child)
        yield from entries(root, path, check)
        if path == str(parent):
            parent.rename(tmp_path / "old")
            child.mkdir(parents=True)

    monkeypatch.setattr(scanner, "_storage_entries", listing)
    _, parent_row, child_row = scanner.walk_storage(scanner.storage_root(str(chosen)), lambda: None)
    assert parent_row.listed and child_row.incomplete and not child_row.listed


def test_repeated_identity_is_not_listed_twice(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    (tmp_path / "alias").mkdir()
    monkeypatch.setattr(scanner, "_directory_identity", lambda *a, **kw: root.identity)
    parent, child = scanner.walk_storage(root, lambda: None)
    assert parent.listed and child.incomplete and not child.listed


def test_storage_ownership_uses_windows_name_matching(tmp_path):
    (tmp_path / ".ſynctrash").mkdir()
    (tmp_path / ".SyncTrash").mkdir()
    _, *folders = scanner.walk_storage(scanner.storage_root(str(tmp_path)), lambda: None)
    assert {d.name: d.owned for d in folders} == {".ſynctrash": False, ".SyncTrash": True}


@pytest.mark.parametrize("attributes, cloud", [(0x20, False), (0x400400, True)])
def test_listing_metadata_includes_cloud_without_per_file_stat(tmp_path, monkeypatch, attributes, cloud):
    root = scanner.storage_root(str(tmp_path))
    observations = []

    def metadata(*, follow_symlinks):
        observations.append(follow_symlinks)
        return SimpleNamespace(st_mode=stat.S_IFREG, st_size=123, st_mtime_ns=1,
                               st_file_attributes=attributes)

    entry = SimpleNamespace(name="cloud", stat=metadata)
    monkeypatch.setattr(scanner.NativeScannerBackend, "scandir", lambda *a: nullcontext(iter([entry])))
    lstat = scanner.NativeScannerBackend.lstat

    def directories_only(self, path):
        assert not path.endswith("cloud")
        return lstat(self, path)

    monkeypatch.setattr(scanner.NativeScannerBackend, "lstat", directories_only)
    walk = scanner.walk_storage(root, lambda: None)
    assert walk[0].direct_bytes == 123 and not walk[0].incomplete
    file, = scanner.list_storage(root, walk, lambda: None)
    assert file.size == 123 and file.cloud is cloud and not file.directory
    assert observations == [False, False]


@pytest.mark.parametrize("name, reason", [("CON", "unsupported-name"), ("denied", "incomplete")])
def test_entry_gap_keeps_safe_siblings_but_invalidates_live_ranking(tmp_path, monkeypatch, name, reason):
    root = scanner.storage_root(str(tmp_path))
    (tmp_path / "ok").write_bytes(b"safe")
    original = scanner.NativeScannerBackend.scandir

    def denied(*, follow_symlinks):
        raise PermissionError

    def listing(self, path):
        with original(self, path) as entries:
            return nullcontext(iter([*entries, SimpleNamespace(name=name, stat=denied)]))

    monkeypatch.setattr(scanner.NativeScannerBackend, "scandir", listing)
    walk = scanner.walk_storage(root, lambda: None)
    assert walk[0].incomplete and walk[0].direct_bytes == 4
    with pytest.raises(scanner.StorageEntryError) as failure:
        list(scanner.list_storage(root, walk, lambda: None))
    assert failure.value.reason == reason
