"""Listing-only observations, directory admission and no-follow guards."""

import _winapi
import ctypes
import os
import struct
from dataclasses import replace

import pytest

from namisync.core.session import Canceled
from namisync.modules import scanner


def test_directory_limit_charged_on_enqueue_including_unreadable(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    assert scanner.STORAGE_DIRECTORY_LIMIT == 1_000_000
    calls = []

    def entries(self, path, identity):
        calls.append(path)
        if path == str(tmp_path / "denied"):
            raise PermissionError
        assert path == str(tmp_path)
        yield "denied", True, None, None, 0, False, False, None
        for i in range(999_998):
            yield str(i), True, None, None, 0, False, True, None

    monkeypatch.setattr(scanner._StorageReader, "entries", entries)
    result, _ = scanner.walk_storage(root, lambda: None)
    assert len(result) == 1_000_000
    assert all(d.incomplete for d in result if d.parent is not None)
    assert not result[1].skipped and result[-1].skipped
    assert calls == [str(tmp_path), str(tmp_path / "denied")]


def test_ordinary_folders_are_bounded_before_any_child_is_probed(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(scanner, "STORAGE_DIRECTORY_LIMIT", 2)
    original = scanner._StorageReader._open

    def only_root(self, path):
        assert path not in {str(tmp_path / "first"), str(tmp_path / "second")}
        return original(self, path)

    monkeypatch.setattr(scanner._StorageReader, "_open", only_root)
    with pytest.raises(scanner.StorageLimit):
        scanner.walk_storage(root, lambda: None)


def test_unreadable_and_linked_folders_are_retained_without_entering_links(tmp_path, monkeypatch):
    chosen = tmp_path / "chosen"
    denied = chosen / "denied"
    denied.mkdir(parents=True)
    (chosen / "ok").write_bytes(b"ok")
    _winapi.CreateJunction(str(tmp_path), str(chosen / "link"))
    original = scanner._StorageReader._open

    def guarded(self, path):
        if path == str(denied):
            raise PermissionError
        assert path == str(chosen)
        return original(self, path)

    monkeypatch.setattr(scanner._StorageReader, "_open", guarded)
    root = scanner.storage_root(str(chosen))
    (parent, *children), _ = scanner.walk_storage(root, lambda: None)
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
    original = scanner._StorageReader._open

    def admission(authority):
        events.append("check")
        return admit(authority)

    def listing(self, path):
        events.append(path)
        if path == str(denied):
            raise PermissionError
        return original(self, path)

    monkeypatch.setattr(scanner, "admit_root", admission)
    monkeypatch.setattr(scanner._StorageReader, "_open", listing)
    walk, _ = scanner.walk_storage(root, lambda: None)
    assert events == ["check", str(tmp_path), str(parent), str(denied), "check"]
    assert walk[2].incomplete and not walk[2].listed

    events.clear()
    list(scanner.list_storage(root, scanner.storage_chain(walk, 1), lambda: None))
    assert events == ["check", str(parent), "check"]


@pytest.mark.parametrize("change", ["child", "link", "parent", "redirect", "other"])
def test_walk_checks_child_itself_after_replacement(tmp_path, monkeypatch, change):
    chosen = tmp_path / "chosen"
    parent = chosen / "parent"
    child = parent / "child"
    child.mkdir(parents=True)
    (child / "original").write_bytes(b"abc")
    entries = scanner._StorageReader.entries

    def listing(self, path, identity):
        yield from entries(self, path, identity)
        if path == str(parent):
            old = parent.rename(tmp_path / "old")
            if change == "redirect":
                _winapi.CreateJunction(str(old), str(parent))
            elif change == "other":
                other = tmp_path / "other"
                (other / "child").mkdir(parents=True)
                _winapi.CreateJunction(str(other), str(parent))
            else:
                parent.mkdir()
                if change == "parent":
                    (old / "child").rename(child)
                elif change == "link":
                    _winapi.CreateJunction(str(old / "child"), str(child))
                else:
                    child.mkdir()

    monkeypatch.setattr(scanner._StorageReader, "entries", listing)
    (_, parent_row, child_row), _ = scanner.walk_storage(scanner.storage_root(str(chosen)), lambda: None)
    assert parent_row.listed
    if change in {"parent", "redirect"}:
        assert child_row.listed and child_row.direct_bytes == 3 and not child_row.incomplete
    else:
        assert child_row.incomplete and not child_row.listed


def test_storage_shares_exact_names_and_keeps_each_folder_index(tmp_path):
    for parent, child in (("one", "Shared"), ("two", "Shared"), ("three", "shared")):
        (tmp_path / parent / child).mkdir(parents=True)
    root = scanner.storage_root(str(tmp_path))
    walk, _ = scanner.walk_storage(root, lambda: None)
    leaves = {walk[d.parent].name: d for d in walk if d.parent}
    assert leaves["one"].name is leaves["two"].name
    assert leaves["one"].name == "Shared" and leaves["three"].name == "shared"
    for parent, folder in leaves.items():
        assert folder.file_index == (tmp_path / parent / folder.name).stat().st_ino


@pytest.mark.parametrize("changed", ["serial", "high_bits"])
def test_focused_storage_checks_full_child_identity(tmp_path, monkeypatch, changed):
    (tmp_path / "child").mkdir()
    root = scanner.storage_root(str(tmp_path))
    walk, _ = scanner.walk_storage(root, lambda: None)
    original = scanner.file_identity_from_windows_handle
    queried = []

    def mismatch(*args):
        observed = original(*args)
        queried.append(observed.file_index)
        if changed == "serial":
            return replace(observed, volume_serial="other")
        return replace(observed, file_index=observed.file_index ^ (1 << 100))

    monkeypatch.setattr(scanner, "file_identity_from_windows_handle", mismatch)
    with pytest.raises(OSError, match="Folder changed"):
        list(scanner.list_storage(root, walk, lambda: None))
    assert queried == [walk[1].file_index]


def test_repeated_identity_is_not_listed_twice(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    (tmp_path / "alias").mkdir()
    monkeypatch.setattr(scanner, "file_index_128_from_bytes", lambda raw: root.identity.file_index)
    original = scanner._StorageReader._open

    def only_root(self, path):
        assert path == str(tmp_path)
        return original(self, path)

    monkeypatch.setattr(scanner._StorageReader, "_open", only_root)
    (parent, child), _ = scanner.walk_storage(root, lambda: None)
    assert parent.listed and child.incomplete and not child.listed


def test_invalid_absolute_component_never_reaches_create_file(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    (tmp_path / "ok").write_bytes(b"safe")
    reader = scanner._StorageReader(root, lambda: None)
    create = reader.create
    original = scanner._storage_page

    def page(buffer, stable, file_ids):
        yield "bad?", 0x10, 0, 0, 0, root.identity.file_index + 1
        yield from original(buffer, stable, file_ids)

    def only_root(path, *args):
        assert path == scanner.to_extended_length_path(str(tmp_path))
        return create(path, *args)

    reader.create = only_root
    monkeypatch.setattr(scanner, "_StorageReader", lambda *args: reader)
    monkeypatch.setattr(scanner, "_storage_page", page)
    (parent, child), _ = scanner.walk_storage(root, lambda: None)
    assert parent.listed and parent.direct_bytes == 4
    assert child.name == "bad?" and child.incomplete and not child.listed


def test_missing_listed_directory_id_cannot_weaken_the_open_check(tmp_path, monkeypatch):
    root = scanner.storage_root(str(tmp_path))
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "hidden").touch()
    monkeypatch.setattr(scanner, "file_index_128_from_bytes", lambda raw: 0)
    (parent, child), _ = scanner.walk_storage(root, lambda: None)
    assert parent.listed and not child.listed and child.incomplete and not child.direct_files


def test_storage_ownership_uses_windows_name_matching(tmp_path):
    (tmp_path / ".ſynctrash").mkdir()
    (tmp_path / ".SyncTrash").mkdir()
    (_, *folders), _ = scanner.walk_storage(scanner.storage_root(str(tmp_path)), lambda: None)
    assert {d.name: d.owned for d in folders} == {".ſynctrash": False, ".SyncTrash": True}


@pytest.mark.parametrize("attributes, size, allocation, cloud, logical, expected", [
    (0x20, 123, 0, False, 123, 123),  # Ordinary resident file.
    (0x20, 0, 0, False, 0, 0),
    (0x20, 0, 4096, False, 0, 4096),
    (0x200, 123, 0, False, 123, 0),  # Sparse.
    (0x800, 123, 0, False, 123, 0),  # Compressed.
    (0x800, 8192, 4096, False, 8192, 4096),
    (0x1000, 123, 0, True, 123, 0),  # Offline.
    (0x40000, 123, 0, True, 123, 0),  # Recall on open.
    (0x400400, 123, 0, True, 123, 0),  # Recall on data access, reparse.
    (0x400400, 123, 4096, True, 123, 4096),
    (0x400, 123, 4096, False, None, None),
    (0x20, 123, -1, False, 123, None),
    (0x20, -1, 4096, False, None, 4096),
])
def test_listing_measures_both_sizes_without_per_file_stat(
    tmp_path, monkeypatch, attributes, size, allocation, cloud, logical, expected,
):
    root = scanner.storage_root(str(tmp_path))
    (tmp_path / "cloud").touch()

    def page(buffer, stable, file_ids):
        assert not file_ids
        yield "file", attributes, size, allocation, 1, None
        yield "recall", 0x400010, 0, 0, 1, 1

    monkeypatch.setattr(scanner, "_storage_page", page)
    lstat = scanner.NativeScannerBackend.lstat

    def directories_only(self, path):
        assert path == str(tmp_path)
        return lstat(self, path)

    monkeypatch.setattr(scanner.NativeScannerBackend, "lstat", directories_only)
    with monkeypatch.context() as census:
        census.setattr(scanner, "StorageEntry", lambda *a: pytest.fail("made a file row"))
        walk, _ = scanner.walk_storage(root, lambda: None)
    assert (walk[0].direct_bytes, walk[0].direct_allocated) == (logical or 0, expected or 0)
    assert walk[0].incomplete == (logical is None or expected is None)
    assert walk[1].cloud and walk[1].skipped
    file, folder = scanner.list_storage(root, walk[:1], lambda: None)
    assert (file.size, file.allocated) == (logical, expected)
    assert file.cloud is cloud and not file.directory
    assert folder.directory and folder.cloud and folder.allocated is None


@pytest.mark.parametrize("first, second", [(4096, 6144), (6144, 4096)])
def test_drive_correction_keeps_largest_per_full_id_after_fallback(tmp_path, monkeypatch, first, second):
    (tmp_path / "file").touch()
    root = scanner.storage_root(str(tmp_path))
    monkeypatch.setattr(scanner.StorageRoot, "volume", True)

    def page(buffer, stable, file_ids):
        assert stable and file_ids
        yield "a", 0, first, 0, 1, 7
        yield "b", 0, 8192, second, 1, 7
        yield "other", 0, 8192, 8192, 1, (1 << 127) + 7
        yield "redirect", 0x400, 1, 1, 1, None

    monkeypatch.setattr(scanner, "_storage_page", page)
    (folder,), repeated = scanner.walk_storage(root, lambda: None)
    assert folder.incomplete and folder.direct_allocated == 4096 + 6144 + 8192
    assert repeated == 4096


@pytest.mark.parametrize("last_id, expected", [(1, 10), (None, "missing-id"), (0, "missing-id"), (3, "id-limit")])
def test_drive_id_failure_abandons_only_the_correction(tmp_path, monkeypatch, last_id, expected):
    root = scanner.storage_root(str(tmp_path))
    monkeypatch.setattr(scanner.StorageRoot, "volume", True)
    monkeypatch.setattr(scanner, "STORAGE_FILE_ID_LIMIT", 2)

    def entries(self, path, identity):
        for i, (identifier, allocated) in enumerate(((1, 6), (2, 1), (1, 4), (last_id, 0), (1, 9))):
            yield str(i), False, 9, allocated, 1, False, False, identifier
        assert self.file_ids == isinstance(expected, int)

    monkeypatch.setattr(scanner._StorageReader, "entries", entries)
    (folder,), repeated = scanner.walk_storage(root, lambda: None)
    assert (folder.direct_files, folder.direct_bytes, folder.direct_allocated) == (5, 45, 20)
    assert not folder.incomplete and repeated == expected


def test_drive_distinct_id_ceiling_includes_zero_byte_files():
    links = scanner._DriveLinks()
    assert scanner.STORAGE_FILE_ID_LIMIT == 1_250_000
    for identifier in range(1, 1_250_001):
        assert links.add(identifier, 0) is None
    assert links.add(1, 7) is None and links.add(1, 3) is None and links.repeated == 3
    assert links.add(1_250_001, 0) == "id-limit"
    assert len(links.largest) == 1_250_000


@pytest.mark.parametrize("drive, hardlinks, expected", [(False, True, None), (True, False, 0)])
def test_only_hardlink_drives_decode_file_ids(tmp_path, monkeypatch, drive, hardlinks, expected):
    (tmp_path / "file").write_bytes(b"abc")
    root = scanner.storage_root(str(tmp_path))
    admit = scanner.admit_root

    def admission(authority):
        return replace(admit(authority), filesystem_flags=scanner.FILE_SUPPORTS_HARD_LINKS if hardlinks else 0)

    monkeypatch.setattr(scanner, "admit_root", admission)
    monkeypatch.setattr(scanner.StorageRoot, "volume", drive)
    monkeypatch.setattr(scanner, "file_index_128_from_bytes", lambda raw: pytest.fail("decoded file ID"))
    walk, repeated = scanner.walk_storage(root, lambda: None)
    assert repeated == expected and walk[0].direct_bytes == 3
    monkeypatch.setattr(scanner.StorageRoot, "volume", True)
    file, = scanner.list_storage(root, walk, lambda: None)
    assert file.size == 3


@pytest.mark.parametrize("name, reason", [("CON", "unsupported-name"), ("a/b", "unsupported-name"),
                                           ("\ud800", "unsupported-name"), ("long", "incomplete")])
def test_entry_gap_keeps_safe_siblings_but_invalidates_live_ranking(tmp_path, monkeypatch, name, reason):
    root = scanner.storage_root(str(tmp_path))
    (tmp_path / "ok").write_bytes(b"safe")
    original = scanner._storage_page

    def page(buffer, stable, file_ids):
        yield name, 0x10, 0, 0, 0, 123
        yield from original(buffer, stable, file_ids)

    def too_long(*args):
        raise ValueError("too long")

    monkeypatch.setattr(scanner, "_storage_page", page)
    monkeypatch.setattr(scanner, "require_utf16_path", too_long)
    walk, _ = scanner.walk_storage(root, lambda: None)
    assert walk[0].incomplete and walk[0].direct_bytes == 4
    with pytest.raises(scanner.StorageEntryError) as failure:
        list(scanner.list_storage(root, walk, lambda: None))
    assert failure.value.reason == reason


@pytest.mark.parametrize("stable", [False, True])
def test_native_records_keep_full_id_and_exact_ticks(stable):
    raw = bytes(range(15)) + b"\x80"
    name = "文件🐾".encode("utf-16-le")
    prefix = struct.pack("<IIqqqqqqIII", 0, 9, 1, 2, 116444736000000001, 3, 4, 5, 0x10, len(name), 0)
    extra = bytes(4) + raw if stable else b""
    record = prefix + extra + name
    assert list(scanner._storage_page(record, stable, False)) == [
        ("文件🐾", 0x10, 4, 5, 100, int.from_bytes(raw, "little") if stable else None),
    ]
    file = record[:56] + struct.pack("<I", 0x20) + record[60:]
    assert list(scanner._storage_page(file, stable, True)) == [
        ("文件🐾", 0x20, 4, 5, 100, int.from_bytes(raw, "little") if stable else None),
    ]
    for invalid in (record[:60], record[:-1], record[:60] + struct.pack("<I", 3) + record[64:],
                    struct.pack("<I", 8) + record[4:], struct.pack("<I", 512) + record[4:]):
        with pytest.raises(scanner.StorageEntryError, match="incomplete"):
            list(scanner._storage_page(invalid, stable, False))


@pytest.mark.parametrize("flags", [None, 0x80, 0])
def test_no_identity_requires_known_absence_of_reparse_support(tmp_path, monkeypatch, flags):
    volume = scanner.admit_root(scanner.RootAuthority(str(tmp_path)))
    fs = replace(volume.volume_id, fs_type="EXFAT")

    def admit(authority):
        if flags is None:
            raise OSError("flags unavailable")
        return replace(volume, volume_id=fs, filesystem_flags=flags)

    monkeypatch.setattr(scanner, "admit_root", admit)
    if flags != 0:
        with pytest.raises(OSError):
            scanner.storage_root(str(tmp_path))
        return
    root = scanner.storage_root(str(tmp_path))
    assert root.identity is None
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "hello").write_bytes(b"123")
    monkeypatch.setattr(scanner, "file_identity_from_windows_handle", lambda *a: pytest.fail("queried ID"))
    walk, _ = scanner.walk_storage(root, lambda: None)
    assert walk[1].direct_bytes == 3 and walk[1].file_index is None
    entry, = scanner.list_storage(root, walk, lambda: None)
    assert entry.name == "hello" and entry.size == 3


@pytest.mark.parametrize("case", ["empty", "continued", "child", "missing"])
def test_storage_empty_drive_requires_first_page_of_verified_root(tmp_path, monkeypatch, case):
    root = scanner.storage_root(str(tmp_path) if case == "child" else tmp_path.anchor)
    init = scanner._StorageReader.__init__
    pages = []

    def inject(self, *args):
        init(self, *args)
        query = self.query

        def read(handle, kind, buffer, size):
            if kind != self.info_class:
                return query(handle, kind, buffer, size)
            pages.append(kind)
            if case == "continued" and len(pages) == 1:
                # A successful page containing only "." still counts as a page.
                struct.pack_into("<I", buffer, 60, 2)
                buffer[88 if root.identity else 68] = b"."
                return True
            ctypes.set_last_error(3 if case == "missing" else 2)
            return False

        self.query = read

    monkeypatch.setattr(scanner._StorageReader, "__init__", inject)
    if case == "empty":
        walk, repeated = scanner.walk_storage(root, lambda: None)
        folder, = walk
        assert folder.listed and not folder.incomplete
        assert folder.files == folder.size == folder.allocated == repeated == 0
        assert list(scanner.list_storage(root, walk, lambda: None)) == []
        assert len(pages) == 2
    else:
        with pytest.raises(OSError) as failure:
            scanner.walk_storage(root, lambda: None)
        assert failure.value.winerror == (3 if case == "missing" else 2)
        assert len(pages) == (2 if case == "continued" else 1)


@pytest.mark.parametrize("failure", ["cancel", "limit", "identity", "volume", "page", "end", "focus"])
def test_reader_closes_one_handle_without_weaker_retry(tmp_path, monkeypatch, failure):
    (tmp_path / "folder").mkdir()
    root = scanner.storage_root(str(tmp_path))
    walk, _ = scanner.walk_storage(root, lambda: None)
    init = scanner._StorageReader.__init__
    opens, closes, pages = [], [], []

    def track(self, *args):
        init(self, *args)
        create, close, query = self.create, self.close, self.query

        def opened(*args):
            handle = create(*args)
            opens.append(handle)
            return handle

        def closed(handle):
            assert close(handle)
            closes.append(handle)

        def queried(handle, kind, buffer, size):
            if kind in (14, 19):
                pages.append(kind)
                if failure == "page":
                    ctypes.set_last_error(87)
                    return False
            return query(handle, kind, buffer, size)

        self.create, self.close, self.query = opened, closed, queried
        if failure == "volume":
            self.serial = "wrong"

    monkeypatch.setattr(scanner._StorageReader, "__init__", track)
    if failure == "identity":
        monkeypatch.setattr(scanner, "file_identity_from_windows_handle",
                            lambda *a: replace(root.identity, file_index=root.identity.file_index + (1 << 80)))
    if failure == "limit":
        monkeypatch.setattr(scanner, "STORAGE_DIRECTORY_LIMIT", 1)

    def check():
        if failure == "cancel" and opens:
            raise Canceled

    if failure == "focus":
        listing = scanner.list_storage(root, walk[:1], check)
        assert next(listing).name == "folder"
        listing.close()
    elif failure == "end":
        assert list(scanner.list_storage(root, walk[:1], check))
    else:
        with pytest.raises({"cancel": Canceled, "limit": scanner.StorageLimit}.get(failure, OSError)):
            scanner.walk_storage(root, check)
    assert len(opens) == 1 and opens == closes
    assert all(kind == 19 for kind in pages)
    if failure in {"identity", "volume"}:
        assert not pages
    if failure == "page":
        assert pages == [19]


def test_only_an_exact_folder_mount_follows_the_final_component(tmp_path):
    root = scanner.storage_root(str(tmp_path))
    authority = replace(root.authority, reviewed_anchor=str(tmp_path))
    reader = scanner._StorageReader(replace(root, authority=authority), lambda: None)
    reader.create = lambda path, access, share, security, mode, flags, template: flags
    assert not reader._open(str(tmp_path)) & 0x00200000
    assert reader._open(str(tmp_path / "child")) & 0x00200000


def test_native_listing_matches_stat_across_multiple_pages(tmp_path, monkeypatch):
    parent = tmp_path / "tree"
    parent.mkdir()
    for number in range(180):
        (parent / (f"{number}🐾" + "x" * 150)).write_bytes(bytes(number))
    os.utime(parent, ns=(1700000000000000000, 1700000000123456700))
    root = scanner.storage_root(str(tmp_path))
    monkeypatch.setattr(scanner, "storage_chain", lambda *a: pytest.fail("census rebuilt a chain"))
    walk, _ = scanner.walk_storage(root, lambda: None)
    assert len(walk) == 2 and walk[1].file_index == parent.stat().st_ino
    assert walk[1].modified == parent.stat().st_mtime_ns
    assert walk[1].direct_bytes == sum(range(180)) and walk[1].direct_files == 180
    files = scanner.list_storage(root, walk, lambda: None)
    assert {f.name: (f.size, f.modified) for f in files} == {
        p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in parent.iterdir()
    }
