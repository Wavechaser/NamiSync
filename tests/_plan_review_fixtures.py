from __future__ import annotations

import stat as stat_module
from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Callable
from weakref import ref

import namisync.core.review as review_module
from namisync.core.execution import ExecutionReview, validated_run_id
from namisync.core.models import (
    CapabilityProfile,
    DirRecord,
    EntryKind,
    FileIdentity,
    FileRecord,
    MetadataSnapshot,
    Root,
    ScanResult,
    ScanScope,
    ScanWarning,
    UnsupportedReason,
    UnsupportedRecord,
    VolumeEvidence,
    VolumeId,
)
from namisync.core.pathing import normalize_relative_path
from namisync.core.planning import (
    MappingPair,
    MappingSnapshot,
    OperationKind,
    OperationReason,
    Plan,
    SyncOptions,
)
from namisync.core.preflight import (
    RootObservation,
    StatObservation,
    TrashObservation,
    Verdict,
)
from namisync.core.review import PlanReviewAdmission
from namisync.modules.planner import plan
from namisync.modules.scanner import VolumeSnapshot
from namisync.workflows.selection import derive_execution_selection


META = MetadataSnapshot(0, None)


PROFILE = CapabilityProfile("NTFS", 100, True, False, 32_767, False, True)


NOW = datetime(2026, 8, 27, 12, 0, tzinfo=timezone.utc)


SOURCE_ROOT = Root(r"C:\source", "source")


TARGET_ROOT = Root(r"D:\target", "target")


class _PrivatePlanFrameValue:
    pass


def _raise_with_private_plan_frame(
    error: BaseException,
    references: list[ref[_PrivatePlanFrameValue]],
) -> None:
    private = _PrivatePlanFrameValue()
    references.append(ref(private))
    raise error


def _volume(root: Root) -> VolumeId:
    return VolumeId(root.root_id.upper(), "NTFS")


def _evidence(root: Root) -> VolumeEvidence:
    return VolumeEvidence(device_id=str(root.path[:3]))


def _file(
    path: str,
    *,
    size: int = 1,
    mtime_ns: int = 1,
    identity: FileIdentity | None = None,
) -> FileRecord:
    return FileRecord(
        path,
        normalize_relative_path(path),
        size,
        mtime_ns,
        identity,
        1,
        META,
    )


def _directory(path: str) -> DirRecord:
    return DirRecord(
        path,
        normalize_relative_path(path, allow_root=True),
        1,
        META,
        None,
    )


def _unsupported(path: str) -> UnsupportedRecord:
    return UnsupportedRecord(
        path,
        normalize_relative_path(path),
        UnsupportedReason.REPARSE_POINT,
        EntryKind.FILE,
    )


def _scan(
    root: Root,
    *,
    files: tuple[FileRecord, ...] = (),
    directories: tuple[DirRecord, ...] = (),
    unsupported: tuple[UnsupportedRecord, ...] = (),
    warnings: tuple[ScanWarning, ...] = (),
    complete: bool = True,
) -> ScanResult:
    return ScanResult(
        root,
        _volume(root),
        _evidence(root),
        PROFILE,
        files,
        directories,
        unsupported,
        warnings,
        ScanScope.full(),
        complete,
    )


def _mapping(source: ScanResult, target: ScanResult) -> MappingSnapshot:
    return MappingSnapshot.empty(source.volume_id, target.volume_id)


def _planned(
    source: ScanResult,
    target: ScanResult,
    mapping: MappingSnapshot | None = None,
    options: SyncOptions = SyncOptions(),
) -> Plan:
    return plan(
        source,
        target,
        mapping or _mapping(source, target),
        options,
    )


def _xset(value: Plan, token: str = "c" * 32) -> ExecutionReview:
    return ExecutionReview(
        value,
        derive_execution_selection(value).selection,
        validated_run_id(token),
        {},
    )


def _fill_final_ledger(admission: PlanReviewAdmission) -> None:
    admission.admit(
        domain_rows=review_module.MAX_PLAN_REVIEW_ROWS,
        domain_bytes=review_module.MAX_PLAN_DOMAIN_RETAINED_BYTES,
        informational_rows=review_module.MAX_PLAN_REVIEW_ROWS,
        informational_bytes=review_module.MAX_PLAN_INFORMATIONAL_RETAINED_BYTES,
    )


class _ObservationFileSystem:
    def __init__(self, source: ScanResult, target: ScanResult) -> None:
        self._records = {
            source.root.root_id: {
                record.rel_path: record.stat
                for record in (*source.files, *source.directories)
            },
            target.root.root_id: {
                record.rel_path: record.stat
                for record in (*target.files, *target.directories)
            },
        }

    def observe_root(self, authority: object) -> RootObservation:
        return RootObservation(
            authority.logical_root,  # type: ignore[attr-defined]
            authority.expected_volume_id,  # type: ignore[attr-defined]
            VolumeEvidence(
                device_id=authority.reviewed_anchor  # type: ignore[attr-defined]
            ),
        )

    def stat(
        self,
        authority: object,
        rel_path: str,
        profile: CapabilityProfile,
    ) -> StatObservation:
        del profile
        logical_root = authority.logical_root  # type: ignore[attr-defined]
        root_id = "source" if logical_root.startswith("C:") else "target"
        return StatObservation(self._records[root_id].get(rel_path))

    def free_space(self, authority: object) -> int:
        del authority
        return 1_000_000

    def reclaimable_temp_bytes(
        self,
        authority: object,
        parent_paths: frozenset[str],
        run_id: str,
    ) -> int:
        del authority, parent_paths, run_id
        return 0

    def observe_trash(self, authority: object) -> TrashObservation:
        return TrashObservation(
            authority.logical_root + r"\.synctrash",  # type: ignore[attr-defined]
            True,
            True,
            True,
            True,
            True,
        )

    def now_utc(self) -> datetime:
        return NOW


def _two_mapping_items() -> dict[str, object]:
    source_ids = (FileIdentity("SOURCE", 1), FileIdentity("SOURCE", 2))
    target_ids = (FileIdentity("TARGET", 1), FileIdentity("TARGET", 2))
    return {
        "pairs": tuple(
            MappingPair(
                normalize_relative_path(f"source{index}.bin"),
                f"target{index}.bin",
                normalize_relative_path(f"target{index}.bin"),
                source_ids[index],
                target_ids[index],
            )
            for index in range(2)
        ),
        "ambiguous_source_keys": frozenset({"ONE.BIN", "TWO.BIN"}),
        "disqualified_source_identities": frozenset(source_ids),
        "disqualified_target_identities": frozenset(target_ids),
    }


def _scanner_stat(*, directory: bool, inode: int) -> SimpleNamespace:
    return SimpleNamespace(
        st_mode=(
            stat_module.S_IFDIR | 0o755
            if directory
            else stat_module.S_IFREG | 0o644
        ),
        st_ino=inode,
        st_size=0 if directory else 1,
        st_mtime_ns=1,
        st_birthtime_ns=1,
        st_file_attributes=0,
        st_nlink=1,
    )


class _ScannerEntry:
    name = "stable.bin"
    path = r"C:\source\stable.bin"

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        assert not follow_symlinks
        return False

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        assert not follow_symlinks
        return True

    def stat(self, *, follow_symlinks: bool = True) -> SimpleNamespace:
        assert not follow_symlinks
        return _scanner_stat(directory=False, inode=2)


class _ScannerBackend:
    def __init__(self, *, fail_enumeration: bool = False) -> None:
        self.fail_enumeration = fail_enumeration

    def resolve_root(self, path: str) -> str:
        return path

    def volume_snapshot(self, root: str) -> VolumeSnapshot:
        del root
        return VolumeSnapshot(
            _volume(SOURCE_ROOT),
            _evidence(SOURCE_ROOT),
            PROFILE,
        )

    def lstat(self, path: str) -> SimpleNamespace:
        del path
        return _scanner_stat(directory=True, inode=1)

    @contextmanager
    def scandir(self, path: str):
        del path
        if self.fail_enumeration:
            class _Failure:
                def __iter__(self) -> "_Failure":
                    return self

                def __next__(self) -> object:
                    raise OSError("enumeration failed")

            yield _Failure()
        else:
            yield iter((_ScannerEntry(),))


def _parity_case(
    name: str,
) -> tuple[
    ScanResult,
    ScanResult,
    MappingSnapshot,
    Callable[[Plan, Verdict], bool],
]:
    if name == "representative":
        source = _scan(
            SOURCE_ROOT,
            files=(
                _file(r"folder\copy.bin", size=5),
                _file("same.bin", size=3),
                _file("update.bin", size=4),
            ),
            directories=(_directory("folder"),),
        )
        target = _scan(
            TARGET_ROOT,
            files=(
                _file("obsolete.bin", size=7),
                _file("same.bin", size=3),
                _file("update.bin", size=2),
            ),
        )
        marker = lambda value, verdict: (
            {operation.kind for operation in value.operations}
            == {
                OperationKind.MKDIR,
                OperationKind.COPY,
                OperationKind.NOOP,
                OperationKind.UPDATE,
                OperationKind.TRASH,
            }
        )
        return source, target, _mapping(source, target), marker
    if name == "identity":
        source_identity = FileIdentity("SOURCE", 1)
        target_identity = FileIdentity("TARGET", 2)
        source = _scan(
            SOURCE_ROOT,
            files=(_file("new.bin", identity=source_identity),),
        )
        target = _scan(
            TARGET_ROOT,
            files=(_file("old.bin", identity=target_identity),),
        )
        mapping = MappingSnapshot(
            source.volume_id,
            target.volume_id,
            pairs=(
                MappingPair(
                    normalize_relative_path("new.bin"),
                    "old.bin",
                    normalize_relative_path("old.bin"),
                    source_identity,
                    target_identity,
                ),
            ),
        )
        marker = lambda value, verdict: any(
            operation.kind is OperationKind.MOVE
            for operation in value.operations
        )
        return source, target, mapping, marker
    if name == "unsupported":
        source = _scan(
            SOURCE_ROOT,
            unsupported=(_unsupported("link.bin"),),
        )
        target = _scan(TARGET_ROOT)
        marker = lambda value, verdict: any(
            operation.blocked_reason is not None
            for operation in value.operations
        )
        return source, target, _mapping(source, target), marker
    if name == "incomplete":
        source = _scan(SOURCE_ROOT, complete=False)
        target = _scan(TARGET_ROOT, files=(_file("obsolete.bin"),))
        marker = lambda value, verdict: (
            not value.source_complete and verdict.ok
        )
        return source, target, _mapping(source, target), marker
    source = _scan(SOURCE_ROOT)
    target = _scan(
        TARGET_ROOT,
        files=(_file(r"obsolete\file.bin"),),
        directories=(_directory("obsolete"),),
    )
    marker = lambda value, verdict: any(
        operation.reason is OperationReason.DIRECTORY_CLEANUP
        for operation in value.operations
    )
    return source, target, _mapping(source, target), marker
