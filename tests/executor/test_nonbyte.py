from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import time

import pytest

from namisync.core.evidence import RecordingStatus
from namisync.core.execution import ItemRecordingReason
from namisync.core.models import EntryKind, FileIdentity, FileStat
from namisync.core.planning import OperationKind, OperationReason
from namisync.core.session import SessionState
from namisync.modules.executor import NativeFileSystem, UnsafeExecutionPath

from _executor_fixtures import (
    RUN_ID,
    FakeRecorder,
    _item_outcome,
    _operation,
    _plan,
    _recorder_names,
    _roots,
    _run,
    _xset,
)


def test_nonempty_directory_delete_refuses_without_recursive_removal(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (target / "folder").mkdir()
    (target / "folder" / "child.txt").write_text("keep", encoding="utf-8")
    fs = NativeFileSystem()
    directory_stat = fs.stat(target, "folder")
    assert directory_stat is not None and directory_stat.kind is EntryKind.DIRECTORY
    operation = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="folder",
        source_expected=None,
        target_expected=directory_stat,
        intended=None,
        reason=OperationReason.DIRECTORY_CLEANUP,
    )

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.FAILED
    assert (target / "folder" / "child.txt").read_text(encoding="utf-8") == "keep"
    assert recorder.calls == []


def test_directory_cleanup_succeeds_after_last_child_is_trashed(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    folder = target / "obsolete"
    folder.mkdir()
    child = folder / "child.bin"
    child.write_bytes(b"old")
    fs = NativeFileSystem()
    child_stat = fs.stat(target, r"obsolete\child.bin")
    directory_stat = fs.stat(target, "obsolete")
    assert child_stat is not None and directory_stat is not None
    time.sleep(0.02)
    trash = _operation(
        1,
        OperationKind.TRASH,
        source_rel_path=None,
        target_rel_path=r"obsolete\child.bin",
        source_expected=None,
        target_expected=child_stat,
        intended=None,
    )
    cleanup = _operation(
        2,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="obsolete",
        source_expected=None,
        target_expected=directory_stat,
        intended=None,
        dependencies=(trash.op_id,),
        reason=OperationReason.DIRECTORY_CLEANUP,
    )

    result, _, recorder = _run(
        _xset(_plan(source, target, (trash, cleanup))), fs=fs
    )

    assert result.status is SessionState.COMPLETED
    assert not folder.exists()
    assert (
        target / ".synctrash" / str(RUN_ID) / "obsolete" / "child.bin"
    ).read_bytes() == b"old"
    assert _recorder_names(recorder) == ["trashed", "deleted"]


def test_directory_cleanup_succeeds_after_last_child_is_moved(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    source_new_folder = source / "new"
    source_new_folder.mkdir()
    old_folder = target / "old"
    new_folder = target / "new"
    old_folder.mkdir()
    new_folder.mkdir()
    child = old_folder / "child.bin"
    child.write_bytes(b"content")
    fs = NativeFileSystem()
    child_stat = fs.stat(target, r"old\child.bin")
    directory_stat = fs.stat(target, "old")
    assert child_stat is not None and directory_stat is not None
    source_child = source_new_folder / "child.bin"
    source_child.write_bytes(b"content")
    os.utime(
        source_child,
        ns=(child_stat.mtime_ns, child_stat.mtime_ns),
    )
    source_stat = fs.stat(source, r"new\child.bin")
    assert source_stat is not None
    time.sleep(0.02)
    move = _operation(
        1,
        OperationKind.MOVE,
        source_rel_path=r"new\child.bin",
        target_rel_path=r"new\child.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
        prior_target_rel_path=r"old\child.bin",
        prior_target_expected=child_stat,
        reason=OperationReason.IDENTITY_RENAME,
    )
    cleanup = _operation(
        2,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="old",
        source_expected=None,
        target_expected=directory_stat,
        intended=None,
        dependencies=(move.op_id,),
        reason=OperationReason.DIRECTORY_CLEANUP,
    )

    result, _, recorder = _run(
        _xset(_plan(source, target, (move, cleanup))), fs=fs
    )

    assert result.status is SessionState.COMPLETED
    assert not old_folder.exists()
    assert (new_folder / "child.bin").read_bytes() == b"content"
    assert _recorder_names(recorder) == ["moved", "deleted"]


def test_directory_cleanup_rejects_replaced_empty_directory(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    folder = target / "folder"
    folder.mkdir()
    fs = NativeFileSystem()
    expected = fs.stat(target, "folder")
    assert expected is not None and expected.file_identity is not None
    folder.rmdir()
    folder.mkdir()
    replacement = fs.stat(target, "folder")
    assert replacement is not None
    assert replacement.file_identity != expected.file_identity
    cleanup = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="folder",
        source_expected=None,
        target_expected=expected,
        intended=None,
        reason=OperationReason.DIRECTORY_CLEANUP,
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (cleanup,))), fs=fs
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "target-drift"
    assert folder.is_dir()
    assert recorder.calls == []


def test_directory_cleanup_allows_absent_reviewed_identity(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    folder = target / "folder"
    folder.mkdir()
    fs = NativeFileSystem()
    actual = fs.stat(target, "folder")
    assert actual is not None
    cleanup = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="folder",
        source_expected=None,
        target_expected=replace(
            actual,
            file_identity=None,
            mtime_ns=actual.mtime_ns - 1,
            nlink=actual.nlink + 1,
        ),
        intended=None,
        reason=OperationReason.DIRECTORY_CLEANUP,
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (cleanup,))), fs=fs
    )

    assert result.status is SessionState.COMPLETED
    assert not folder.exists()
    assert recorder.calls[0][0] == "deleted"


def test_identityless_directory_cleanup_still_rejects_metadata_drift(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    folder = target / "folder"
    folder.mkdir()
    fs = NativeFileSystem()
    actual = fs.stat(target, "folder")
    assert actual is not None
    cleanup = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="folder",
        source_expected=None,
        target_expected=replace(
            actual,
            file_identity=None,
            metadata=replace(
                actual.metadata,
                attributes=actual.metadata.attributes ^ 0x2,
            ),
        ),
        intended=None,
        reason=OperationReason.DIRECTORY_CLEANUP,
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (cleanup,))), fs=fs
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "target-drift"
    assert folder.is_dir()
    assert recorder.calls == []


def test_directory_cleanup_reason_does_not_relax_file_evidence(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    path = target / "file.bin"
    path.write_bytes(b"old")
    fs = NativeFileSystem()
    expected = fs.stat(target, "file.bin")
    assert expected is not None
    time.sleep(0.02)
    path.write_bytes(b"new")
    cleanup = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="file.bin",
        source_expected=None,
        target_expected=expected,
        intended=None,
        reason=OperationReason.DIRECTORY_CLEANUP,
    )

    result, _, recorder = _run(
        _xset(_plan(source, target, (cleanup,))), fs=fs
    )

    assert result.status is SessionState.FAILED
    assert path.read_bytes() == b"new"
    assert recorder.calls == []


def test_noop_drift_does_not_refresh_recorder_evidence(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"same")
    (target / "file.bin").write_bytes(b"same")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    target_stat = fs.stat(target, "file.bin")
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.NOOP,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=target_stat,
        intended=target_stat,
    )
    (target / "file.bin").write_bytes(b"drift")

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.FAILED
    assert recorder.calls == []


def test_trash_collision_preserves_live_item(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (target / "file.bin").write_bytes(b"live")
    collision = target / ".synctrash" / str(RUN_ID) / "file.bin"
    collision.parent.mkdir(parents=True)
    collision.write_bytes(b"existing-trash")
    fs = NativeFileSystem()
    target_stat = fs.stat(target, "file.bin")
    assert target_stat is not None
    operation = _operation(
        1,
        OperationKind.TRASH,
        source_rel_path=None,
        target_rel_path="file.bin",
        source_expected=None,
        target_expected=target_stat,
        intended=None,
    )

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.FAILED
    assert (target / "file.bin").read_bytes() == b"live"
    assert collision.read_bytes() == b"existing-trash"
    assert recorder.calls == []


class UnsafeTrashFileSystem(NativeFileSystem):
    def trash_destination(self, target_root, run_id, relative_path):
        raise UnsafeExecutionPath("injected reparse/off-volume trash")


def test_unsafe_trash_is_refused_before_move(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (target / "file.bin").write_bytes(b"live")
    fs = UnsafeTrashFileSystem()
    target_stat = fs.stat(target, "file.bin")
    assert target_stat is not None
    operation = _operation(
        1,
        OperationKind.TRASH,
        source_rel_path=None,
        target_rel_path="file.bin",
        source_expected=None,
        target_expected=target_stat,
        intended=None,
    )

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.FAILED
    assert (target / "file.bin").read_bytes() == b"live"
    assert recorder.calls == []


def test_move_uses_nonreplacing_target_rename_and_records_result(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (target / "old.bin").write_bytes(b"moved")
    fs = NativeFileSystem()
    old_stat = fs.stat(target, "old.bin")
    assert old_stat is not None
    source_file = source / "new.bin"
    source_file.write_bytes(b"moved")
    os.utime(
        source_file,
        ns=(old_stat.mtime_ns, old_stat.mtime_ns),
    )
    source_stat = fs.stat(source, "new.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.MOVE,
        source_rel_path="new.bin",
        target_rel_path="new.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
        prior_target_rel_path="old.bin",
        prior_target_expected=old_stat,
    )

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.COMPLETED
    assert not (target / "old.bin").exists()
    assert (target / "new.bin").read_bytes() == b"moved"
    assert recorder.calls[0][0] == "moved"
    assert result.bytes_total == 0


def test_move_refuses_vanished_reviewed_source_before_target_rename(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    source_file = source / "new.bin"
    source_file.write_bytes(b"same")
    (target / "old.bin").write_bytes(b"same")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "new.bin")
    old_stat = fs.stat(target, "old.bin")
    assert source_stat is not None and old_stat is not None
    operation = _operation(
        1,
        OperationKind.MOVE,
        source_rel_path="new.bin",
        target_rel_path="new.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
        prior_target_rel_path="old.bin",
        prior_target_expected=old_stat,
        reason=OperationReason.IDENTITY_RENAME,
    )
    source_file.unlink()

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
    )

    assert result.status is SessionState.FAILED
    item = _item_outcome(events)
    assert item.reason == "source-missing"
    assert (target / "old.bin").read_bytes() == b"same"
    assert not (target / "new.bin").exists()
    assert recorder.calls == []


def test_recase_renames_in_place_without_copy_or_trash(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "KEEP.txt").write_bytes(b"same")
    (target / "keep.txt").write_bytes(b"same")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "KEEP.txt")
    target_stat = fs.stat(target, "keep.txt")
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.RECASE,
        source_rel_path="KEEP.txt",
        target_rel_path="KEEP.txt",
        source_expected=source_stat,
        target_expected=target_stat,
        intended=target_stat,
        prior_target_rel_path="keep.txt",
        prior_target_expected=target_stat,
        reason=OperationReason.CASE_MISMATCH,
    )

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    recased = fs.stat(target, "KEEP.txt")
    assert result.status is SessionState.COMPLETED
    assert recased is not None
    assert recased.file_identity == target_stat.file_identity
    assert (target / "KEEP.txt").read_bytes() == b"same"
    assert [path.name for path in target.iterdir()] == ["KEEP.txt"]
    assert _recorder_names(recorder) == ["recased"]
    assert result.bytes_total == 0
    assert not (target / ".synctrash").exists()


def test_recase_refuses_source_drift_before_renaming_target(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    source_file = source / "KEEP.txt"
    source_file.write_bytes(b"same")
    (target / "keep.txt").write_bytes(b"same")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "KEEP.txt")
    target_stat = fs.stat(target, "keep.txt")
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.RECASE,
        source_rel_path="KEEP.txt",
        target_rel_path="KEEP.txt",
        source_expected=source_stat,
        target_expected=target_stat,
        intended=target_stat,
        prior_target_rel_path="keep.txt",
        prior_target_expected=target_stat,
        reason=OperationReason.CASE_MISMATCH,
    )
    source_file.unlink()

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.FAILED
    assert [path.name for path in target.iterdir()] == ["keep.txt"]
    assert recorder.calls == []


@pytest.mark.parametrize(
    ("kind", "expected_reason", "expected_message"),
    (
        (
            OperationKind.MOVE,
            "source-missing",
            "move operation lacks source evidence",
        ),
        (
            OperationKind.RECASE,
            "target-missing",
            "move operation lacks prior-target evidence",
        ),
    ),
    ids=("move", "recase"),
)
def test_pure_rename_both_invalid_prologue_precedence(
    tmp_path: Path,
    kind: OperationKind,
    expected_reason: str,
    expected_message: str,
) -> None:
    source, target = _roots(tmp_path)
    operation = _operation(
        1,
        kind,
        source_rel_path=None,
        target_rel_path="new.bin",
        source_expected=None,
        target_expected=None,
        intended=None,
        prior_target_rel_path=None,
        prior_target_expected=None,
        reason=(
            OperationReason.IDENTITY_RENAME
            if kind is OperationKind.MOVE
            else OperationReason.CASE_MISMATCH
        ),
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,)))
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == expected_reason
    assert item.detail["message"] == expected_message
    assert recorder.calls == []


@pytest.mark.parametrize(
    ("kind", "source_name", "old_name", "new_name", "recorder_method"),
    (
        (
            OperationKind.MOVE,
            "new.bin",
            "old.bin",
            "new.bin",
            "record_moved",
        ),
        (
            OperationKind.RECASE,
            "KEEP.txt",
            "keep.txt",
            "KEEP.txt",
            "record_recased",
        ),
    ),
    ids=("move", "recase"),
)
def test_pure_rename_recorder_method_is_resolved_only_after_durability(
    tmp_path: Path,
    kind: OperationKind,
    source_name: str,
    old_name: str,
    new_name: str,
    recorder_method: str,
) -> None:
    source, target = _roots(tmp_path)
    source_file = source / source_name
    source_file.write_bytes(b"same")
    (target / old_name).write_bytes(b"same")

    class RenameOrderFileSystem(NativeFileSystem):
        def __init__(self) -> None:
            self.renamed = False
            self.durability_flushes = 0
            self.post_rename_stats = 0

        def rename_new(self, old: Path, new: Path) -> None:
            super().rename_new(old, new)
            self.renamed = True

        def flush_directory(self, path: Path) -> bool:
            if self.renamed:
                self.durability_flushes += 1
            return super().flush_directory(path)

        def stat_path(self, path: Path) -> FileStat | None:
            result = super().stat_path(path)
            if self.renamed:
                self.post_rename_stats += 1
            return result

    class LateAccessRecorder(FakeRecorder):
        def __init__(self, fs: RenameOrderFileSystem) -> None:
            super().__init__()
            self.fs = fs
            self.method_accesses: list[str] = []

        def __getattribute__(self, name: str) -> object:
            if name in {"record_moved", "record_recased"}:
                fs = object.__getattribute__(self, "fs")
                if not fs.renamed or not fs.durability_flushes:
                    raise RuntimeError("recorder method resolved before durability")
                if not fs.post_rename_stats:
                    raise RuntimeError("recorder method resolved before post-stat")
                object.__getattribute__(self, "method_accesses").append(name)
            return super().__getattribute__(name)

    fs = RenameOrderFileSystem()
    old_stat = fs.stat(target, old_name)
    assert old_stat is not None
    os.utime(source_file, ns=(old_stat.mtime_ns, old_stat.mtime_ns))
    source_stat = fs.stat(source, source_name)
    assert source_stat is not None
    operation = _operation(
        1,
        kind,
        source_rel_path=source_name,
        target_rel_path=new_name,
        source_expected=source_stat,
        target_expected=old_stat if kind is OperationKind.RECASE else None,
        intended=old_stat if kind is OperationKind.RECASE else source_stat,
        prior_target_rel_path=old_name,
        prior_target_expected=old_stat,
        reason=(
            OperationReason.IDENTITY_RENAME
            if kind is OperationKind.MOVE
            else OperationReason.CASE_MISMATCH
        ),
    )
    recorder = LateAccessRecorder(fs)

    result, _, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        recorder=recorder,
    )

    assert result.status is SessionState.COMPLETED
    assert recorder.method_accesses == [recorder_method]


@pytest.mark.parametrize("old_missing", [False, True])
def test_move_occupancy_or_vanished_old_path_fails_without_overwrite(
    tmp_path: Path, old_missing: bool
) -> None:
    source, target = _roots(tmp_path)
    (target / "old.bin").write_bytes(b"old")
    fs = NativeFileSystem()
    old_stat = fs.stat(target, "old.bin")
    assert old_stat is not None
    source_file = source / "new.bin"
    source_file.write_bytes(b"old")
    os.utime(
        source_file,
        ns=(old_stat.mtime_ns, old_stat.mtime_ns),
    )
    source_stat = fs.stat(source, "new.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.MOVE,
        source_rel_path="new.bin",
        target_rel_path="new.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
        prior_target_rel_path="old.bin",
        prior_target_expected=old_stat,
    )
    if old_missing:
        (target / "old.bin").unlink()
    else:
        (target / "new.bin").write_bytes(b"occupant")

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))), fs=fs
    )

    assert result.status is SessionState.FAILED
    item = _item_outcome(events)
    assert item.reason == (
        "target-missing" if old_missing else "destination-occupied"
    )
    assert item.detail["message"] == (
        "planned path is missing: old.bin"
        if old_missing
        else "planned absent destination is occupied: new.bin"
    )
    if not old_missing:
        assert (target / "old.bin").read_bytes() == b"old"
        assert (target / "new.bin").read_bytes() == b"occupant"
    assert recorder.calls == []


@pytest.mark.parametrize(
    ("kind", "source_name", "old_name", "new_name", "reason"),
    (
        (
            OperationKind.MOVE,
            "new.bin",
            "old.bin",
            "new.bin",
            OperationReason.IDENTITY_RENAME,
        ),
        (
            OperationKind.RECASE,
            "KEEP.txt",
            "keep.txt",
            "KEEP.txt",
            OperationReason.CASE_MISMATCH,
        ),
    ),
    ids=("move", "recase"),
)
def test_pure_rename_refuses_substituted_post_rename_identity(
    tmp_path: Path,
    kind: OperationKind,
    source_name: str,
    old_name: str,
    new_name: str,
    reason: OperationReason,
) -> None:
    source, target = _roots(tmp_path)
    source_file = source / source_name
    old_target = target / old_name
    source_file.write_bytes(b"same")
    old_target.write_bytes(b"same")

    class SubstitutingPostRenameFileSystem(NativeFileSystem):
        def __init__(self) -> None:
            self.renamed = False

        def rename_new(self, old: Path, new: Path) -> None:
            super().rename_new(old, new)
            self.renamed = True

        def stat_path(self, path: Path) -> FileStat | None:
            actual = super().stat_path(path)
            if (
                self.renamed
                and actual is not None
                and path.name == new_name
            ):
                identity = actual.file_identity
                assert identity is not None
                return replace(
                    actual,
                    file_identity=FileIdentity(
                        identity.volume_serial,
                        identity.file_index + 1,
                    ),
                )
            return actual

    fs = SubstitutingPostRenameFileSystem()
    old_stat = fs.stat(target, old_name)
    assert old_stat is not None
    os.utime(
        source_file,
        ns=(old_stat.mtime_ns, old_stat.mtime_ns),
    )
    source_stat = fs.stat(source, source_name)
    assert source_stat is not None
    operation = _operation(
        1,
        kind,
        source_rel_path=source_name,
        target_rel_path=new_name,
        source_expected=source_stat,
        target_expected=(
            old_stat if kind is OperationKind.RECASE else None
        ),
        intended=(
            old_stat if kind is OperationKind.RECASE else source_stat
        ),
        prior_target_rel_path=old_name,
        prior_target_expected=old_stat,
        reason=reason,
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
    )

    assert result.status is SessionState.FAILED
    item = _item_outcome(events)
    assert item.reason == "target-drift"
    assert recorder.calls == []


def test_composite_move_update_publishes_new_then_trashes_old(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "renamed.bin").write_bytes(b"changed")
    (target / "old.bin").write_bytes(b"old")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "renamed.bin")
    old_stat = fs.stat(target, "old.bin")
    assert source_stat is not None and old_stat is not None
    operation = _operation(
        1,
        OperationKind.MOVE_UPDATE,
        source_rel_path="renamed.bin",
        target_rel_path="renamed.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
        prior_target_rel_path="old.bin",
        prior_target_expected=old_stat,
    )

    xset = _xset(_plan(source, target, (operation,)))
    result, _, recorder = _run(xset, fs=fs)

    assert result.status is SessionState.COMPLETED
    assert (target / "renamed.bin").read_bytes() == b"changed"
    assert not (target / "old.bin").exists()
    assert (target / ".synctrash" / str(RUN_ID) / "old.bin").read_bytes() == b"old"
    assert _recorder_names(recorder) == ["move_updated"]
    assert recorder.flushes == 2
    assert set(xset.published_evidence) == {operation.op_id}
    assert (xset.published_evidence[operation.op_id].recorded_identity is not None)


def test_successful_trash_delete_and_noop_record_after_filesystem_result(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "same.bin").write_bytes(b"same")
    (target / "same.bin").write_bytes(b"same")
    (target / "trash.bin").write_bytes(b"trash")
    (target / "delete.bin").write_bytes(b"delete")
    fs = NativeFileSystem()
    source_same = fs.stat(source, "same.bin")
    target_same = fs.stat(target, "same.bin")
    trash_stat = fs.stat(target, "trash.bin")
    delete_stat = fs.stat(target, "delete.bin")
    assert all(value is not None for value in (source_same, target_same, trash_stat, delete_stat))
    noop = _operation(
        1,
        OperationKind.NOOP,
        source_rel_path="same.bin",
        target_rel_path="same.bin",
        source_expected=source_same,
        target_expected=target_same,
        intended=target_same,
    )
    trash = _operation(
        2,
        OperationKind.TRASH,
        source_rel_path=None,
        target_rel_path="trash.bin",
        source_expected=None,
        target_expected=trash_stat,
        intended=None,
    )
    delete = _operation(
        3,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="delete.bin",
        source_expected=None,
        target_expected=delete_stat,
        intended=None,
    )

    result, _, recorder = _run(_xset(_plan(source, target, (noop, trash, delete))), fs=fs)

    assert result.status is SessionState.COMPLETED
    assert not (target / "trash.bin").exists()
    assert (target / ".synctrash" / str(RUN_ID) / "trash.bin").read_bytes() == b"trash"
    assert not (target / "delete.bin").exists()
    assert _recorder_names(recorder) == ["noop", "trashed", "deleted"]


class FailFirstFlushRecorder(FakeRecorder):
    def flush(self) -> None:
        self.flushes += 1
        if self.flushes == 1:
            raise RuntimeError("injected first flush failure")


def test_recorder_flush_failure_blocks_destructive_delete(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (target / "file.bin").write_bytes(b"keep")
    fs = NativeFileSystem()
    target_stat = fs.stat(target, "file.bin")
    assert target_stat is not None
    operation = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="file.bin",
        source_expected=None,
        target_expected=target_stat,
        intended=None,
    )

    xset = _xset(_plan(source, target, (operation,)))
    result, _, _ = _run(
        xset,
        fs=fs,
        recorder=FailFirstFlushRecorder(),
    )

    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert xset.recording_reasons == {
        operation.op_id: ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
    }
    assert xset.recording_issues == ()
    assert (target / "file.bin").read_bytes() == b"keep"


class ReplacingFlushRecorder(FakeRecorder):
    def __init__(self, target: Path, replacement: bytes) -> None:
        super().__init__()
        self.target = target
        self.replacement = replacement

    def flush(self) -> None:
        super().flush()
        if self.flushes != 1:
            return
        reviewed = self.target.stat(follow_symlinks=False)
        foreign = self.target.with_name(f".{self.target.name}.foreign")
        foreign.write_bytes(self.replacement)
        os.utime(
            foreign,
            ns=(reviewed.st_atime_ns, reviewed.st_mtime_ns),
        )
        os.replace(foreign, self.target)


def test_update_final_guard_runs_after_recorder_barrier(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    live = target / "file.bin"
    live.write_bytes(b"reviewed-version")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    target_stat = fs.stat(target, "file.bin")
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.UPDATE,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=target_stat,
        intended=source_stat,
    )
    recorder = ReplacingFlushRecorder(live, b"foreign-version")
    xset = _xset(_plan(source, target, (operation,)))

    result, events, _ = _run(xset, fs=fs, recorder=recorder)

    item = _item_outcome(events)
    backup = target / ".synctrash" / str(RUN_ID) / "file.bin"
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.OK
    assert item.reason == "target-drift"
    assert live.read_bytes() == b"foreign-version"
    assert backup.read_bytes() == b"reviewed-version"
    assert recorder.calls == []
    assert xset.published_evidence == {}


def test_delete_final_guard_runs_after_recorder_barrier(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    live = target / "file.bin"
    live.write_bytes(b"reviewed-version")
    fs = NativeFileSystem()
    target_stat = fs.stat(target, "file.bin")
    assert target_stat is not None
    operation = _operation(
        1,
        OperationKind.DELETE,
        source_rel_path=None,
        target_rel_path="file.bin",
        source_expected=None,
        target_expected=target_stat,
        intended=None,
    )
    recorder = ReplacingFlushRecorder(live, b"foreign-version")

    result, events, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        recorder=recorder,
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.OK
    assert item.reason == "target-drift"
    assert live.read_bytes() == b"foreign-version"
    assert recorder.calls == []


@pytest.mark.parametrize(
    "kind",
    (
        OperationKind.MOVE,
        OperationKind.RECASE,
        OperationKind.MOVE_UPDATE,
        OperationKind.TRASH,
    ),
    ids=("move", "recase", "move-update", "trash"),
)
def test_rename_final_guards_run_after_recorder_barrier(
    tmp_path: Path,
    kind: OperationKind,
) -> None:
    source, target = _roots(tmp_path)
    old_name = "keep.txt" if kind is OperationKind.RECASE else "old.bin"
    new_name = "KEEP.txt" if kind is OperationKind.RECASE else "new.bin"
    source_name = new_name
    reviewed = target / old_name
    reviewed.write_bytes(b"reviewed-version")
    fs = NativeFileSystem()
    old_stat = fs.stat(target, old_name)
    assert old_stat is not None

    if kind is OperationKind.TRASH:
        operation = _operation(
            1,
            kind,
            source_rel_path=None,
            target_rel_path=old_name,
            source_expected=None,
            target_expected=old_stat,
            intended=None,
        )
    else:
        source_file = source / source_name
        source_file.write_bytes(
            b"changed-version!"
            if kind is OperationKind.MOVE_UPDATE
            else b"reviewed-version"
        )
        if kind is not OperationKind.MOVE_UPDATE:
            os.utime(
                source_file,
                ns=(old_stat.mtime_ns, old_stat.mtime_ns),
            )
        source_stat = fs.stat(source, source_name)
        assert source_stat is not None
        operation = _operation(
            1,
            kind,
            source_rel_path=source_name,
            target_rel_path=new_name,
            source_expected=source_stat,
            target_expected=(
                old_stat if kind is OperationKind.RECASE else None
            ),
            intended=(
                old_stat if kind is OperationKind.RECASE else source_stat
            ),
            prior_target_rel_path=old_name,
            prior_target_expected=old_stat,
            reason=(
                OperationReason.CASE_MISMATCH
                if kind is OperationKind.RECASE
                else OperationReason.IDENTITY_RENAME
            ),
        )

    recorder = ReplacingFlushRecorder(reviewed, b"foreign!-version")
    xset = _xset(_plan(source, target, (operation,)))
    result, events, _ = _run(xset, fs=fs, recorder=recorder)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "target-drift"
    assert reviewed.read_bytes() == b"foreign!-version"
    assert recorder.calls == []
    assert recorder.flushes == 2
    if kind is OperationKind.MOVE_UPDATE:
        assert (target / new_name).read_bytes() == b"changed-version!"
        assert result.recording is RecordingStatus.DEGRADED
        assert xset.published_evidence == {}
    elif kind is OperationKind.RECASE:
        assert [path.name for path in target.iterdir()] == [old_name]
        assert result.recording is RecordingStatus.OK
    else:
        assert not (target / new_name).exists()
        assert result.recording is RecordingStatus.OK
    trash = target / ".synctrash" / str(RUN_ID) / old_name
    assert not trash.exists()
