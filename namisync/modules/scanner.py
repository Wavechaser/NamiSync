"""Deterministic walking and path-scoped filesystem scanner."""

from __future__ import annotations

import ctypes
import os
import stat as stat_module
import struct
from collections import deque
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, closing
from ctypes import wintypes
from dataclasses import dataclass, replace
from itertools import chain
from pathlib import Path, PureWindowsPath
from typing import Iterator, Literal, Protocol

from namisync.core.disk_topology import volume_name
from namisync.core.models import (
    CapabilityProfile,
    DirRecord,
    EntryKind,
    FileIdentity,
    FileRecord,
    FileStat,
    IgnoredChildren,
    IgnoreSet,
    MetadataSnapshot,
    Root,
    ScanResult,
    ScanScope,
    ScanScopeKind,
    ScanWarning,
    ScanWarningCode,
    UnsupportedReason,
    UnsupportedRecord,
    VolumeEvidence,
    VolumeId,
    owned_temp_run_id,
    validate_scan_scope,
)
from namisync.core.pathing import (
    PathValidationError,
    join_under_root,
    lexical_absolute_path,
    logical_error_text,
    normalize_relative_path,
    to_extended_length_path,
    validate_relative_path,
)
from namisync.core.file_identity import (
    file_identity_from_stat,
    file_identity_from_windows_handle,
    file_index_128_from_bytes,
    supports_stable_file_identity,
)
from namisync.core.root_authority import (
    FILE_ATTRIBUTE_DIRECTORY,
    FILE_ATTRIBUTE_OFFLINE,
    FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
    FILE_ATTRIBUTE_RECALL_ON_OPEN,
    FILE_ATTRIBUTE_REPARSE_POINT,
    NativeVolumeInfo,
    RootAuthority,
    RootAuthorityError,
    RootAuthorityIssue,
    admit_existing_relative_chain,
    admit_root,
    admit_root_chain,
    current_volume_anchor,
    is_directory_stat,
    is_drive_no_match,
    is_placeholder_stat,
    is_reparse_stat,
    observe_native_volume,
    scandir_native,
)
from namisync.core.review import ScanPopulationAdmission
from namisync.core.session import RunContext
from namisync.core.scalars import (
    MAX_SIGNED_64,
    ScalarDomainError,
    checked_add_signed_64,
    require_utf16_path,
)


FILE_NAMED_STREAMS = 0x00040000
FILE_SUPPORTS_HARD_LINKS = 0x00400000
_ZERO_FILETIME_NS = -11_644_473_600_000_000_000


class _ScanCollectors:
    """Share source-population row gates across one scanner result."""

    __slots__ = ("admission", "domain_count", "informational_count")

    def __init__(self, admission: ScanPopulationAdmission) -> None:
        self.admission = admission
        self.domain_count = 0
        self.informational_count = 0

    def admit_domain(self, value: object) -> None:
        if type(value) not in (FileRecord, DirRecord, UnsupportedRecord):
            raise TypeError("scan domain collector received an invalid value")
        next_count = self.domain_count + 1
        self.admission.require_source_rows(next_count)
        self.domain_count = next_count

    def admit_warning(self, value: object) -> None:
        if type(value) is not ScanWarning:
            raise TypeError("scan warning collector received an invalid value")
        next_count = self.informational_count + 1
        self.admission.require_informational_source_rows(next_count)
        self.informational_count = next_count


class _ScanList(list):
    """Append-only scanner list that gates its shared population."""

    __slots__ = ("_collectors", "_informational")

    def __init__(
        self,
        collectors: _ScanCollectors,
        *,
        informational: bool,
    ) -> None:
        super().__init__()
        self._collectors = collectors
        self._informational = informational

    def append(self, value: object) -> None:
        if self._informational:
            self._collectors.admit_warning(value)
        else:
            self._collectors.admit_domain(value)
        super().append(value)


@dataclass(frozen=True)
class VolumeSnapshot:
    volume_id: VolumeId
    evidence: VolumeEvidence
    profile: CapabilityProfile

    def __post_init__(self) -> None:
        validate_volume_snapshot(self)


def validate_volume_snapshot(value: object) -> VolumeSnapshot:
    """Re-admit exact native volume facts before policy consumes them."""

    if type(value) is not VolumeSnapshot:
        raise TypeError("volume backend must return VolumeSnapshot")
    if type(value.volume_id) is not VolumeId:
        raise TypeError("volume snapshot identity has the wrong type")
    if type(value.evidence) is not VolumeEvidence:
        raise TypeError("volume snapshot evidence has the wrong type")
    if type(value.profile) is not CapabilityProfile:
        raise TypeError("volume snapshot profile has the wrong type")
    VolumeId(value.volume_id.serial, value.volume_id.fs_type)
    VolumeEvidence(
        value.evidence.label,
        value.evidence.device_id,
        value.evidence.clone_ambiguous,
    )
    CapabilityProfile(
        value.profile.fs_type,
        value.profile.mtime_granularity_ns,
        value.profile.stable_file_identity,
        value.profile.incurs_seek_penalty,
        value.profile.max_path,
        value.profile.supports_ads,
        value.profile.supports_hardlinks,
    )
    return value


class DirectoryEntry(Protocol):
    name: str
    path: str

    def is_dir(self, *, follow_symlinks: bool = True) -> bool: ...

    def is_file(self, *, follow_symlinks: bool = True) -> bool: ...

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result: ...


class ScannerBackend(Protocol):
    def resolve_root(
        self, path: str, *, trusted_anchor: str | None = None
    ) -> str: ...

    def volume_snapshot(self, root: str) -> VolumeSnapshot: ...

    def lstat(self, path: str) -> os.stat_result: ...

    def stat(self, path: str) -> os.stat_result: ...

    def scandir(self, path: str) -> AbstractContextManager[Iterator[DirectoryEntry]]: ...


def _granularity_for(fs_type: str) -> int:
    normalized = fs_type.upper()
    if normalized in {"NTFS", "REFS"}:
        return 100
    if normalized == "EXFAT":
        return 10_000_000
    if normalized in {"FAT", "FAT32"}:
        return 2_000_000_000
    return 2_000_000_000


class NativeScannerBackend:
    """Native Windows metadata backend; it never opens ordinary file content."""

    def trusted_anchor(self, path: str) -> str:
        return current_volume_anchor(path)

    def resolve_root(
        self, path: str, *, trusted_anchor: str | None = None
    ) -> str:
        logical = lexical_absolute_path(path)
        try:
            authority = RootAuthority(logical, trusted_anchor)
            admit_root_chain(
                authority,
                lstat=self.lstat,
                anchor_probe=self.trusted_anchor,
            )
        except PathValidationError as error:
            raise OSError(
                "location volume anchor changed after binding review"
            ) from error
        except RootAuthorityError as error:
            raise _scanner_root_error(error) from error
        return logical

    def volume_snapshot(self, root: str) -> VolumeSnapshot:
        observed = observe_native_volume(root)
        fs_type = observed.volume_id.fs_type
        return VolumeSnapshot(
            observed.volume_id,
            observed.evidence,
            CapabilityProfile(
                fs_type=fs_type,
                mtime_granularity_ns=_granularity_for(fs_type),
                stable_file_identity=supports_stable_file_identity(fs_type),
                incurs_seek_penalty=None,
                max_path=32767,
                supports_ads=bool(
                    observed.filesystem_flags & FILE_NAMED_STREAMS
                ),
                supports_hardlinks=bool(
                    observed.filesystem_flags & FILE_SUPPORTS_HARD_LINKS
                ),
            ),
        )

    def lstat(self, path: str) -> os.stat_result:
        return os.stat(to_extended_length_path(path), follow_symlinks=False)

    def stat(self, path: str) -> os.stat_result:
        return os.stat(to_extended_length_path(path), follow_symlinks=True)

    def scandir(self, path: str) -> AbstractContextManager[Iterator[DirectoryEntry]]:
        return scandir_native(to_extended_length_path(path))  # type: ignore[return-value]

    def stored_name(self, path: str) -> str:
        """The final component's name as its directory stores it, case included."""

        return _find_stored_name(to_extended_length_path(path))


class _Win32FindData(ctypes.Structure):
    _fields_ = [
        ("dwFileAttributes", wintypes.DWORD),
        ("ftCreationTime", wintypes.FILETIME),
        ("ftLastAccessTime", wintypes.FILETIME),
        ("ftLastWriteTime", wintypes.FILETIME),
        ("nFileSizeHigh", wintypes.DWORD),
        ("nFileSizeLow", wintypes.DWORD),
        ("dwReserved0", wintypes.DWORD),
        ("dwReserved1", wintypes.DWORD),
        ("cFileName", wintypes.WCHAR * 260),
        ("cAlternateFileName", wintypes.WCHAR * 14),
    ]


_FIND_EX_INFO_BASIC = 1
_FIND_EX_SEARCH_NAME_MATCH = 0
_INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
_FIND_BINDINGS: tuple[object, object] | None = None


def _find_stored_name(path: str) -> str:
    """Ask the directory for one entry's stored name; it reads no content."""

    global _FIND_BINDINGS
    if os.name != "nt":
        raise OSError("stored names need Windows")
    if _FIND_BINDINGS is None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        find_first = kernel32.FindFirstFileExW
        find_first.argtypes = [
            wintypes.LPCWSTR, ctypes.c_int, wintypes.LPVOID,
            ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
        ]
        find_first.restype = wintypes.HANDLE
        find_close = kernel32.FindClose
        find_close.argtypes = [wintypes.HANDLE]
        find_close.restype = wintypes.BOOL
        _FIND_BINDINGS = (find_first, find_close)
    find_first, find_close = _FIND_BINDINGS
    data = _Win32FindData()
    handle = find_first(
        path, _FIND_EX_INFO_BASIC, ctypes.byref(data),
        _FIND_EX_SEARCH_NAME_MATCH, None, 0,
    )
    if handle is None or handle == _INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return data.cFileName
    finally:
        find_close(handle)


def _attributes(stat: os.stat_result) -> int:
    return int(getattr(stat, "st_file_attributes", 0))


def _unsupported_observation(
    rel_path: str,
    reason: UnsupportedReason,
    stat: os.stat_result,
    kind: EntryKind | None,
) -> UnsupportedRecord:
    size = getattr(stat, "st_size", None) if kind is EntryKind.FILE else None
    if type(size) is not int or not 0 <= size <= MAX_SIGNED_64:
        size = None
    return UnsupportedRecord(
        rel_path, normalize_relative_path(rel_path), reason, kind,
        getattr(stat, "st_file_attributes", None), size,
    )


def _created_ns(stat: os.stat_result) -> int | None:
    value = getattr(stat, "st_birthtime_ns", None)
    if value is None and os.name == "nt":
        value = getattr(stat, "st_ctime_ns", None)
    return int(value) if value is not None else None


def _file_identity(stat: os.stat_result, volume: VolumeSnapshot) -> FileIdentity | None:
    if not volume.profile.stable_file_identity:
        return None
    return file_identity_from_stat(
        volume.volume_id.serial,
        volume.profile.fs_type,
        getattr(stat, "st_ino", None),
    )


def _to_stat(stat: os.stat_result, kind: EntryKind, volume: VolumeSnapshot) -> FileStat:
    return FileStat(
        kind=kind,
        size=int(stat.st_size) if kind is EntryKind.FILE else 0,
        mtime_ns=int(stat.st_mtime_ns),
        file_identity=_file_identity(stat, volume),
        nlink=max(1, int(getattr(stat, "st_nlink", 1))),
        metadata=MetadataSnapshot(_attributes(stat), _created_ns(stat)),
    )


def _same_logical_path(left: str, right: str) -> bool:
    return os.path.normcase(os.path.normpath(left)) == os.path.normcase(
        os.path.normpath(right)
    )


def _scan_start_stat(backend: ScannerBackend, path: str, trusted_mount_root: str | None) -> os.stat_result:
    observed = backend.lstat(path)
    if (
        trusted_mount_root is not None
        and _same_logical_path(path, trusted_mount_root)
        and is_directory_stat(observed)
        and is_reparse_stat(observed)
        and not is_placeholder_stat(observed)
    ):
        # Record the mounted root, not the hosting reparse entry.
        return backend.stat(path)
    return observed


def _to_stat_or_warning(
    stat: os.stat_result,
    kind: EntryKind,
    volume: VolumeSnapshot,
    unsupported: list[UnsupportedRecord],
    warnings: list[ScanWarning],
    rel_path: str | None,
) -> FileStat | None:
    """Return representable metadata, or record the entry as unsupported.

    An entry whose size or time cannot enter the signed-64 domain is kept as an
    unsupported record of its observed kind, so consumers see that the path
    exists. The location root (``rel_path`` None) has no unsupported shape.
    """

    try:
        return _to_stat(stat, kind, volume)
    except ScalarDomainError as error:
        warnings.append(
            ScanWarning(
                ScanWarningCode.SCALAR_UNREPRESENTABLE,
                rel_path,
                str(error),
            )
        )
        if rel_path is not None:
            unsupported.append(
                _unsupported_observation(
                    rel_path, UnsupportedReason.UNKNOWN_TYPE, stat, kind
                )
            )
        return None


def _scanner_root_error(error: RootAuthorityError) -> OSError:
    if error.issue is RootAuthorityIssue.ANCHOR_CHANGED:
        return OSError("location volume anchor changed after binding review")
    if error.issue in {
        RootAuthorityIssue.PLACEHOLDER_COMPONENT,
        RootAuthorityIssue.REPARSE_COMPONENT,
        RootAuthorityIssue.NON_DIRECTORY_COMPONENT,
    }:
        return NotADirectoryError(
            "location root chain contains a nonordinary directory: "
            f"{error.logical_path}"
        )
    return OSError(logical_error_text(error))


def _escaped_path(value: str) -> str:
    """Return terminal- and UTF-8-safe diagnostic text for a raw path."""

    return ascii(value)[1:-1]


def _entry_sort_key(entry: DirectoryEntry) -> tuple[int, str, str]:
    try:
        return 0, normalize_relative_path(entry.name), entry.name
    except PathValidationError:
        return 1, _escaped_path(entry.name), ""


class WalkingScanner:
    def __init__(self, backend: ScannerBackend | None = None) -> None:
        self._backend = backend or NativeScannerBackend()

    def scan(
        self,
        root: Root,
        ignores: IgnoreSet,
        ctx: RunContext,
        scope: ScanScope | None = None,
        *,
        trusted_anchor: str | None = None,
        population_admission: ScanPopulationAdmission | None = None,
    ) -> ScanResult:
        if type(root) is not Root:
            raise TypeError("scanner root requires Root")
        root = Root(root.path, root.root_id)
        if type(ignores) is not IgnoreSet:
            raise TypeError("scanner ignores require IgnoreSet")
        requested_scope = (
            ScanScope.full()
            if scope is None
            else validate_scan_scope(scope)
        )
        if trusted_anchor is not None:
            require_utf16_path(trusted_anchor, "trusted scanner anchor")
            if not trusted_anchor:
                raise ValueError("trusted scanner anchor is required")
        try:
            if trusted_anchor is None:
                resolved = self._backend.resolve_root(root.path)
            else:
                resolved = self._backend.resolve_root(
                    root.path,
                    trusted_anchor=trusted_anchor,
                )
        except (OSError, PermissionError) as error:
            return self._offline_result(
                root,
                requested_scope,
                error,
                ScanWarningCode.ROOT_UNAVAILABLE,
                population_admission=population_admission,
            )

        resolved_root = Root(resolved, root.root_id)
        try:
            reviewed_anchor = self._reviewed_anchor(resolved, trusted_anchor)
        except (OSError, PathValidationError) as error:
            return self._offline_result(
                resolved_root,
                requested_scope,
                error,
                ScanWarningCode.ROOT_UNAVAILABLE,
                population_admission=population_admission,
            )
        root_error = self._root_error(resolved, reviewed_anchor)
        if root_error is not None:
            return self._offline_result(
                resolved_root,
                requested_scope,
                root_error,
                ScanWarningCode.ROOT_UNAVAILABLE,
                population_admission=population_admission,
            )
        try:
            volume = validate_volume_snapshot(
                self._backend.volume_snapshot(resolved)
            )
        except (OSError, PermissionError) as error:
            return self._offline_result(
                resolved_root,
                requested_scope,
                error,
                ScanWarningCode.VOLUME_UNAVAILABLE,
                population_admission=population_admission,
            )
        root_error = self._root_error(resolved, reviewed_anchor)
        if root_error is not None:
            return self._offline_result(
                resolved_root,
                requested_scope,
                root_error,
                ScanWarningCode.ROOT_UNAVAILABLE,
                population_admission=population_admission,
            )
        binding_error = self._binding_error(
            resolved,
            reviewed_anchor,
            volume.volume_id,
        )
        if binding_error is not None:
            return self._offline_result(
                resolved_root,
                requested_scope,
                binding_error,
                ScanWarningCode.VOLUME_UNAVAILABLE,
                population_admission=population_admission,
            )
        device_anchor = volume.evidence.device_id
        # The reviewed mount may itself be a folder-volume reparse point. A
        # caller-provided anchor alone is insufficient authority to follow it.
        trusted_mount_root = (
            resolved
            if (
                os.name == "nt"
                and device_anchor is not None
                and _same_logical_path(resolved, reviewed_anchor)
                and _same_logical_path(resolved, device_anchor)
            )
            else None
        )
        authority = (
            None
            if requested_scope.kind is ScanScopeKind.FULL
            else RootAuthority(
                resolved,
                reviewed_anchor,
                volume.volume_id,
            )
        )

        if population_admission is None:
            files: list[FileRecord] = []
            directories: list[DirRecord] = []
            unsupported: list[UnsupportedRecord] = []
            warnings: list[ScanWarning] = []
        else:
            collectors = _ScanCollectors(population_admission)
            files = _ScanList(collectors, informational=False)
            directories = _ScanList(collectors, informational=False)
            unsupported = _ScanList(collectors, informational=False)
            warnings = _ScanList(collectors, informational=True)
        if requested_scope.kind is ScanScopeKind.FULL:
            complete = self._scan_full(
                volume,
                ignores,
                ctx,
                files,
                directories,
                unsupported,
                warnings,
                starting_points=((resolved, ""),),
                trusted_mount_root=trusted_mount_root,
            )
        elif requested_scope.kind is ScanScopeKind.PATHS:
            assert authority is not None
            complete = self._scan_selected(
                authority,
                volume,
                ignores,
                requested_scope,
                ctx,
                files,
                directories,
                unsupported,
                warnings,
            )
        elif requested_scope.kind is ScanScopeKind.SUBTREES:
            assert authority is not None
            selected_complete = self._scan_selected(
                authority,
                volume,
                ignores,
                requested_scope,
                ctx,
                files,
                directories,
                unsupported,
                warnings,
            )
            scoped_complete = True
            starting_points: list[tuple[str, str]] = []
            for relative in requested_scope.subtree_roots:
                ctx.checkpoint()
                if ignores.classify(relative, is_directory=False) is IgnoredChildren.TRASH:
                    scoped_complete = False
                    continue
                touch_leaf, subject_complete = self._admit_scoped_ancestors(
                    authority,
                    relative,
                    unsupported,
                    warnings,
                )
                scoped_complete = scoped_complete and subject_complete
                if touch_leaf:
                    starting_points.append(
                        (join_under_root(resolved, relative), relative)
                    )
            recursive_complete = self._scan_full(
                volume,
                ignores,
                ctx,
                files,
                directories,
                unsupported,
                warnings,
                starting_points=tuple(starting_points),
            )
            complete = (
                selected_complete
                and scoped_complete
                and recursive_complete
            )
        else:
            raise ValueError(f"unsupported scan scope: {requested_scope.kind}")

        collision_complete = self._append_collision_warnings(files, directories, unsupported, warnings)
        self._append_identity_warnings(files, directories, warnings)
        complete = complete and collision_complete
        root_error = self._root_error(resolved, reviewed_anchor)
        if root_error is not None:
            return self._offline_result(
                resolved_root,
                requested_scope,
                root_error,
                ScanWarningCode.ROOT_UNAVAILABLE,
                population_admission=population_admission,
            )
        binding_error = self._binding_error(
            resolved,
            reviewed_anchor,
            volume.volume_id,
        )
        if binding_error is not None:
            return self._offline_result(
                resolved_root,
                requested_scope,
                binding_error,
                ScanWarningCode.VOLUME_UNAVAILABLE,
                population_admission=population_admission,
            )
        return ScanResult(
            root=resolved_root,
            volume_id=volume.volume_id,
            volume_evidence=volume.evidence,
            profile=volume.profile,
            files=tuple(sorted(files, key=lambda item: (item.rel_path_key, item.rel_path))),
            directories=tuple(sorted(directories, key=lambda item: (item.rel_path_key, item.rel_path))),
            unsupported=tuple(sorted(unsupported, key=lambda item: (item.rel_path_key, item.rel_path))),
            warnings=tuple(sorted(warnings, key=self._warning_sort_key)),
            scope=requested_scope,
            complete=complete,
        )

    def _scan_full(
        self,
        volume: VolumeSnapshot,
        ignores: IgnoreSet,
        ctx: RunContext,
        files: list[FileRecord],
        directories: list[DirRecord],
        unsupported: list[UnsupportedRecord],
        warnings: list[ScanWarning],
        *,
        starting_points: tuple[tuple[str, str], ...],
        trusted_mount_root: str | None = None,
    ) -> bool:
        visited: set[FileIdentity] = set()
        pending: list[tuple[str, str, int | None]] = []
        complete = True
        for absolute_start, relative_start in starting_points:
            ctx.checkpoint()
            try:
                root_stat = _scan_start_stat(
                    self._backend, absolute_start, None if relative_start else trusted_mount_root
                )
            except FileNotFoundError as error:
                if relative_start:
                    warnings.append(
                        ScanWarning(
                            ScanWarningCode.DISAPPEARED,
                            relative_start,
                            logical_error_text(error),
                        )
                    )
                else:
                    warnings.append(
                        ScanWarning(
                            ScanWarningCode.ROOT_UNAVAILABLE,
                            None,
                            logical_error_text(error),
                        )
                    )
                    complete = False
                continue
            except (OSError, PermissionError) as error:
                warnings.append(
                    ScanWarning(
                        ScanWarningCode.ROOT_UNAVAILABLE,
                        relative_start or None,
                        logical_error_text(error),
                    )
                )
                complete = False
                continue

            if not relative_start:
                if (
                    not is_directory_stat(root_stat)
                    or is_placeholder_stat(root_stat)
                    or is_reparse_stat(root_stat)
                ):
                    warnings.append(
                        ScanWarning(
                            ScanWarningCode.ROOT_UNAVAILABLE,
                            None,
                            "location root is not an ordinary directory",
                        )
                    )
                    complete = False
                    continue
                # A FAT volume root can have no timestamps. The root is
                # already admitted and has no stable file ID on these volumes.
                if (
                    trusted_mount_root is not None
                    and volume.volume_id.fs_type.upper() in {"FAT", "FAT32", "EXFAT"}
                    and root_stat.st_mtime_ns == _ZERO_FILETIME_NS
                    and _created_ns(root_stat) == _ZERO_FILETIME_NS
                ):
                    pending.append((absolute_start, "", None))
                    continue
                root_snapshot = _to_stat_or_warning(
                    root_stat,
                    EntryKind.DIRECTORY,
                    volume,
                    unsupported,
                    warnings,
                    None,
                )
                if root_snapshot is None:
                    complete = False
                    continue
                directories.append(
                    DirRecord(
                        "",
                        "",
                        root_snapshot.mtime_ns,
                        root_snapshot.metadata,
                        root_snapshot.file_identity,
                        root_snapshot.nlink,
                    )
                )
                if root_snapshot.file_identity is not None:
                    visited.add(root_snapshot.file_identity)
                pending.append((absolute_start, "", len(directories) - 1))
                continue

            is_directory = is_directory_stat(root_stat)
            if ignores.classify(relative_start, is_directory=is_directory) is IgnoredChildren.TRASH:
                complete = False
                continue
            if is_placeholder_stat(root_stat):
                kind = (
                    EntryKind.DIRECTORY if is_directory else EntryKind.FILE
                )
                unsupported.append(
                    _unsupported_observation(
                        relative_start,
                        UnsupportedReason.PLACEHOLDER,
                        root_stat,
                        kind,
                    )
                )
                warnings.append(
                    ScanWarning(ScanWarningCode.PLACEHOLDER, relative_start)
                )
                if is_directory:
                    complete = False
                continue
            if is_reparse_stat(root_stat):
                kind = (
                    EntryKind.DIRECTORY if is_directory else EntryKind.FILE
                )
                unsupported.append(
                    _unsupported_observation(
                        relative_start,
                        UnsupportedReason.REPARSE_POINT,
                        root_stat,
                        kind,
                    )
                )
                warnings.append(
                    ScanWarning(ScanWarningCode.REPARSE_POINT, relative_start)
                )
                if is_directory:
                    complete = False
                continue
            if is_directory:
                root_snapshot = _to_stat_or_warning(
                    root_stat,
                    EntryKind.DIRECTORY,
                    volume,
                    unsupported,
                    warnings,
                    relative_start,
                )
                if root_snapshot is None:
                    complete = False
                    continue
                directories.append(
                    DirRecord(
                        relative_start,
                        normalize_relative_path(
                            relative_start, allow_root=True
                        ),
                        root_snapshot.mtime_ns,
                        root_snapshot.metadata,
                        root_snapshot.file_identity,
                        root_snapshot.nlink,
                    )
                )
                if (
                    root_snapshot.file_identity is not None
                    and root_snapshot.file_identity in visited
                ):
                    warnings.append(
                        ScanWarning(
                            ScanWarningCode.DUPLICATE_IDENTITY,
                            relative_start,
                            "directory identity already visited",
                        )
                    )
                    complete = False
                    continue
                if root_snapshot.file_identity is not None:
                    visited.add(root_snapshot.file_identity)
                pending.append((absolute_start, relative_start, len(directories) - 1))
                continue
            if stat_module.S_ISREG(root_stat.st_mode):
                root_snapshot = _to_stat_or_warning(
                    root_stat,
                    EntryKind.FILE,
                    volume,
                    unsupported,
                    warnings,
                    relative_start,
                )
                if root_snapshot is None:
                    complete = False
                    continue
                files.append(
                    FileRecord(
                        relative_start,
                        normalize_relative_path(relative_start),
                        root_snapshot.size,
                        root_snapshot.mtime_ns,
                        root_snapshot.file_identity,
                        root_snapshot.nlink,
                        root_snapshot.metadata,
                    )
                )
                continue
            unsupported.append(
                _unsupported_observation(
                    relative_start,
                    UnsupportedReason.UNKNOWN_TYPE,
                    root_stat,
                    None,
                )
            )
            warnings.append(
                ScanWarning(ScanWarningCode.UNKNOWN_TYPE, relative_start)
            )
            complete = False

        while pending:
            absolute_directory, relative_directory, directory_index = pending.pop()
            ctx.checkpoint()
            ordered: list[DirectoryEntry] = []
            enumeration_error: OSError | None = None
            try:
                with self._backend.scandir(absolute_directory) as entries:
                    try:
                        for entry in entries:
                            ctx.checkpoint()
                            ordered.append(entry)
                    except (OSError, PermissionError) as error:
                        enumeration_error = error
            except (OSError, PermissionError) as error:
                enumeration_error = error
            if enumeration_error is not None:
                warnings.append(
                    ScanWarning(
                        ScanWarningCode.ENUMERATION_ERROR,
                        relative_directory,
                        logical_error_text(enumeration_error),
                    )
                )
                complete = False
            ordered.sort(key=_entry_sort_key)

            child_directories: list[tuple[str, str, int]] = []
            ignored = IgnoredChildren.NONE
            for entry in ordered:
                ctx.checkpoint()
                candidate = entry.name if not relative_directory else f"{relative_directory}\\{entry.name}"
                try:
                    rel_path = validate_relative_path(candidate)
                except PathValidationError as error:
                    warnings.append(
                        ScanWarning(
                            ScanWarningCode.PATH_UNREPRESENTABLE,
                            relative_directory or None,
                            f"{_escaped_path(candidate)}: {error}",
                        )
                    )
                    complete = False
                    continue
                try:
                    is_directory = entry.is_dir(follow_symlinks=False)
                except (OSError, PermissionError) as error:
                    warnings.append(
                        ScanWarning(
                            self._error_code(error),
                            rel_path,
                            logical_error_text(error),
                        )
                    )
                    unsupported.append(
                        UnsupportedRecord(rel_path, normalize_relative_path(rel_path), self._unsupported_error(error))
                    )
                    complete = False
                    continue
                child = ignores.classify(rel_path, is_directory=is_directory)
                if child is not IgnoredChildren.NONE and (
                    is_directory or ignores.excludes(rel_path, is_directory=True)
                ):
                    if ignored is not IgnoredChildren.TRASH:
                        ignored = child
                    continue

                stat = None
                try:
                    stat = entry.stat(follow_symlinks=False)
                    if (
                        volume.profile.stable_file_identity
                        and int(getattr(stat, "st_ino", 0) or 0) <= 0
                    ):
                        stat = self._backend.lstat(entry.path)
                except (OSError, PermissionError) as error:
                    warnings.append(
                        ScanWarning(
                            self._error_code(error),
                            rel_path,
                            logical_error_text(error),
                        )
                    )
                    if stat is None:
                        record = UnsupportedRecord(
                            rel_path,
                            normalize_relative_path(rel_path),
                            self._unsupported_error(error),
                            EntryKind.DIRECTORY if is_directory else None,
                        )
                    else:
                        kind = EntryKind.DIRECTORY if is_directory or is_directory_stat(stat) else (
                            EntryKind.FILE if stat_module.S_ISREG(stat.st_mode) else None
                        )
                        record = _unsupported_observation(
                            rel_path, self._unsupported_error(error), stat, kind,
                        )
                    unsupported.append(record)
                    complete = False
                    continue

                if not is_directory and is_directory_stat(stat):
                    is_directory = True
                    child = ignores.classify(rel_path, is_directory=True)
                if child is not IgnoredChildren.NONE:
                    if ignored is not IgnoredChildren.TRASH:
                        ignored = child
                    continue
                if is_placeholder_stat(stat):
                    kind = EntryKind.DIRECTORY if is_directory else EntryKind.FILE
                    unsupported.append(
                        _unsupported_observation(rel_path, UnsupportedReason.PLACEHOLDER, stat, kind)
                    )
                    warnings.append(ScanWarning(ScanWarningCode.PLACEHOLDER, rel_path))
                    if is_directory:
                        complete = False
                    continue
                if is_reparse_stat(stat):
                    kind = EntryKind.DIRECTORY if is_directory else EntryKind.FILE
                    unsupported.append(
                        _unsupported_observation(rel_path, UnsupportedReason.REPARSE_POINT, stat, kind)
                    )
                    warnings.append(ScanWarning(ScanWarningCode.REPARSE_POINT, rel_path))
                    if is_directory:
                        complete = False
                    continue

                if is_directory:
                    snapshot = _to_stat_or_warning(
                        stat,
                        EntryKind.DIRECTORY,
                        volume,
                        unsupported,
                        warnings,
                        rel_path,
                    )
                    if snapshot is None:
                        complete = False
                        continue
                    directories.append(
                        DirRecord(
                            rel_path,
                            normalize_relative_path(rel_path),
                            snapshot.mtime_ns,
                            snapshot.metadata,
                            snapshot.file_identity,
                            snapshot.nlink,
                        )
                    )
                    if snapshot.file_identity is not None and snapshot.file_identity in visited:
                        warnings.append(
                            ScanWarning(ScanWarningCode.DUPLICATE_IDENTITY, rel_path, "directory identity already visited")
                        )
                        complete = False
                    else:
                        if snapshot.file_identity is not None:
                            visited.add(snapshot.file_identity)
                        child_directories.append((entry.path, rel_path, len(directories) - 1))
                    continue

                try:
                    is_file = entry.is_file(follow_symlinks=False)
                except (OSError, PermissionError) as error:
                    warnings.append(
                        ScanWarning(
                            self._error_code(error),
                            rel_path,
                            logical_error_text(error),
                        )
                    )
                    is_file = False
                if is_file:
                    snapshot = _to_stat_or_warning(
                        stat,
                        EntryKind.FILE,
                        volume,
                        unsupported,
                        warnings,
                        rel_path,
                    )
                    if snapshot is None:
                        complete = False
                        continue
                    files.append(
                        FileRecord(
                            rel_path,
                            normalize_relative_path(rel_path),
                            snapshot.size,
                            snapshot.mtime_ns,
                            snapshot.file_identity,
                            snapshot.nlink,
                            snapshot.metadata,
                        )
                    )
                else:
                    unsupported.append(
                        _unsupported_observation(rel_path, UnsupportedReason.UNKNOWN_TYPE, stat, None)
                    )
                    warnings.append(ScanWarning(ScanWarningCode.UNKNOWN_TYPE, rel_path))
                    complete = False

            if ignored is not IgnoredChildren.NONE and directory_index is not None:
                directories[directory_index] = replace(directories[directory_index], ignored_children=ignored)
            pending.extend(reversed(child_directories))
        return complete

    def _scan_selected(
        self,
        authority: RootAuthority,
        volume: VolumeSnapshot,
        ignores: IgnoreSet,
        scope: ScanScope,
        ctx: RunContext,
        files: list[FileRecord],
        directories: list[DirRecord],
        unsupported: list[UnsupportedRecord],
        warnings: list[ScanWarning],
    ) -> bool:
        complete = True
        for rel_path in scope.selected_paths:
            ctx.checkpoint()
            if ignores.classify(rel_path, is_directory=False) is IgnoredChildren.TRASH:
                complete = False
                continue
            touch_leaf, subject_complete = self._admit_scoped_ancestors(
                authority,
                rel_path,
                unsupported,
                warnings,
            )
            complete = complete and subject_complete
            if not touch_leaf:
                continue
            ctx.checkpoint()
            absolute = join_under_root(authority.logical_root, rel_path)
            try:
                stat = self._backend.lstat(absolute)
            except FileNotFoundError as error:
                warnings.append(
                    ScanWarning(
                        ScanWarningCode.DISAPPEARED,
                        rel_path,
                        logical_error_text(error),
                    )
                )
                continue
            except (OSError, PermissionError) as error:
                warnings.append(
                    ScanWarning(
                        self._error_code(error),
                        rel_path,
                        logical_error_text(error),
                    )
                )
                unsupported.append(
                    UnsupportedRecord(rel_path, normalize_relative_path(rel_path), self._unsupported_error(error))
                )
                complete = False
                continue
            rel_path = self._stored_spelling(authority.logical_root, rel_path)
            is_directory = (
                stat_module.S_ISDIR(stat.st_mode)
                and not is_reparse_stat(stat)
            )
            if ignores.excludes(rel_path, is_directory=is_directory_stat(stat)):
                complete = False
                continue
            if is_placeholder_stat(stat):
                unsupported.append(
                    _unsupported_observation(
                        rel_path, UnsupportedReason.PLACEHOLDER, stat,
                        EntryKind.DIRECTORY if is_directory_stat(stat) else EntryKind.FILE,
                    )
                )
                warnings.append(ScanWarning(ScanWarningCode.PLACEHOLDER, rel_path))
            elif is_reparse_stat(stat):
                unsupported.append(
                    _unsupported_observation(
                        rel_path, UnsupportedReason.REPARSE_POINT, stat,
                        EntryKind.DIRECTORY if is_directory_stat(stat) else EntryKind.FILE,
                    )
                )
                warnings.append(ScanWarning(ScanWarningCode.REPARSE_POINT, rel_path))
            elif is_directory:
                snapshot = _to_stat_or_warning(
                    stat,
                    EntryKind.DIRECTORY,
                    volume,
                    unsupported,
                    warnings,
                    rel_path,
                )
                if snapshot is None:
                    complete = False
                    continue
                directories.append(
                    DirRecord(rel_path, normalize_relative_path(rel_path), snapshot.mtime_ns, snapshot.metadata, snapshot.file_identity, snapshot.nlink)
                )
            elif stat_module.S_ISREG(stat.st_mode):
                snapshot = _to_stat_or_warning(
                    stat,
                    EntryKind.FILE,
                    volume,
                    unsupported,
                    warnings,
                    rel_path,
                )
                if snapshot is None:
                    complete = False
                    continue
                files.append(
                    FileRecord(rel_path, normalize_relative_path(rel_path), snapshot.size, snapshot.mtime_ns, snapshot.file_identity, snapshot.nlink, snapshot.metadata)
                )
            else:
                unsupported.append(
                    _unsupported_observation(
                        rel_path,
                        UnsupportedReason.UNKNOWN_TYPE,
                        stat,
                        None,
                    )
                )
                warnings.append(ScanWarning(ScanWarningCode.UNKNOWN_TYPE, rel_path))
        return complete

    def _stored_spelling(self, root: str, rel_path: str) -> str:
        """``rel_path`` as the volume stores its names, as a full walk records them.

        A selected path is typed, so its case may differ from the names on
        disk. Each component's stored name replaces the typed one; the result
        is used only when it names the same path, so a short (8.3) name or a
        name that changed meanwhile keeps the typed spelling.
        """

        stored_name = getattr(self._backend, "stored_name", None)
        if not callable(stored_name):
            return rel_path
        try:
            parts = validate_relative_path(rel_path).split("\\")
            spelled = "\\".join(
                stored_name(join_under_root(root, "\\".join(parts[: index + 1])))
                for index in range(len(parts))
            )
            if normalize_relative_path(spelled) == normalize_relative_path(rel_path):
                return validate_relative_path(spelled)
        except (OSError, PathValidationError, TypeError):
            pass
        return rel_path

    def _admit_scoped_ancestors(
        self,
        authority: RootAuthority,
        rel_path: str,
        unsupported: list[UnsupportedRecord],
        warnings: list[ScanWarning],
    ) -> tuple[bool, bool]:
        """Admit ancestors while leaving final-subject policy to the scanner."""

        try:
            ancestors_present = admit_existing_relative_chain(
                authority,
                rel_path,
                lstat=self._backend.lstat,
                include_leaf=False,
            )
        except RootAuthorityError as error:
            if error.issue is RootAuthorityIssue.PLACEHOLDER_COMPONENT:
                code = ScanWarningCode.PLACEHOLDER
                reason = UnsupportedReason.PLACEHOLDER
            elif error.issue is RootAuthorityIssue.REPARSE_COMPONENT:
                code = ScanWarningCode.REPARSE_POINT
                reason = UnsupportedReason.REPARSE_POINT
            elif error.issue is RootAuthorityIssue.NON_DIRECTORY_COMPONENT:
                code = ScanWarningCode.UNKNOWN_TYPE
                reason = UnsupportedReason.UNKNOWN_TYPE
            elif error.issue is RootAuthorityIssue.COMPONENT_UNAVAILABLE:
                cause = error.__cause__
                observed_error = (
                    cause if isinstance(cause, OSError) else error
                )
                code = self._error_code(observed_error)
                reason = self._unsupported_error(observed_error)
            else:
                raise RuntimeError(
                    "relative admission returned a root-level authority issue"
                ) from error
            unsupported.append(
                UnsupportedRecord(
                    rel_path,
                    normalize_relative_path(rel_path),
                    reason,
                )
            )
            warnings.append(
                ScanWarning(code, rel_path, logical_error_text(error))
            )
            return False, False
        if not ancestors_present:
            warnings.append(
                ScanWarning(
                    ScanWarningCode.DISAPPEARED,
                    rel_path,
                    "an intermediate path component is absent",
                )
            )
            return False, True
        return True, True

    @staticmethod
    def _error_code(error: OSError) -> ScanWarningCode:
        if isinstance(error, PermissionError):
            return ScanWarningCode.ACCESS_DENIED
        if isinstance(error, FileNotFoundError):
            return ScanWarningCode.DISAPPEARED
        return ScanWarningCode.ENUMERATION_ERROR

    @staticmethod
    def _unsupported_error(error: OSError) -> UnsupportedReason:
        if isinstance(error, PermissionError):
            return UnsupportedReason.ACCESS_DENIED
        if isinstance(error, FileNotFoundError):
            return UnsupportedReason.DISAPPEARED
        return UnsupportedReason.UNKNOWN_TYPE

    def _root_error(
        self, path: str, trusted_anchor: str | None
    ) -> OSError | None:
        anchor_provider = getattr(self._backend, "trusted_anchor", None)
        find_anchor = (
            (lambda _path: trusted_anchor)
            if trusted_anchor is not None
            else (
                anchor_provider
                if callable(anchor_provider)
                else (lambda _path: Path(path).anchor)
            )
        )
        try:
            admit_root_chain(
                RootAuthority(path, trusted_anchor),
                lstat=self._backend.lstat,
                anchor_probe=find_anchor,
            )
        except RootAuthorityError as error:
            return _scanner_root_error(error)
        except (OSError, PathValidationError) as error:
            return error
        return None

    def _reviewed_anchor(
        self,
        path: str,
        trusted_anchor: str | None,
    ) -> str:
        if trusted_anchor is not None:
            return lexical_absolute_path(trusted_anchor)
        anchor_provider = getattr(self._backend, "trusted_anchor", None)
        if callable(anchor_provider):
            return lexical_absolute_path(anchor_provider(path))
        return lexical_absolute_path(Path(path).anchor)

    def _binding_error(
        self,
        path: str,
        reviewed_anchor: str,
        expected_volume: VolumeId,
    ) -> OSError | None:
        anchor_provider = getattr(self._backend, "trusted_anchor", None)
        if callable(anchor_provider):
            try:
                current_anchor = lexical_absolute_path(anchor_provider(path))
            except (OSError, PathValidationError) as error:
                return error
            if not _same_logical_path(current_anchor, reviewed_anchor):
                return OSError(
                    "location volume anchor changed after binding review"
                )
        try:
            current_volume = validate_volume_snapshot(
                self._backend.volume_snapshot(path)
            )
        except (OSError, PermissionError) as error:
            return error
        if current_volume.volume_id != expected_volume:
            return OSError(
                "location volume identity changed during inventory scan"
            )
        return None

    @staticmethod
    def _append_collision_warnings(
        files: list[FileRecord],
        directories: list[DirRecord],
        unsupported: list[UnsupportedRecord],
        warnings: list[ScanWarning],
    ) -> bool:
        grouped: dict[str, list[str]] = {}
        for record in chain(files, directories, unsupported):
            if record.rel_path == "":
                continue
            grouped.setdefault(record.rel_path_key, []).append(record.rel_path)
        complete = True
        for paths in grouped.values():
            distinct = sorted(set(paths))
            if len(distinct) > 1:
                warnings.append(
                    ScanWarning(
                        ScanWarningCode.CASE_COLLISION,
                        distinct[0],
                        " | ".join(distinct),
                    )
                )
                complete = False
        return complete

    @staticmethod
    def _append_identity_warnings(
        files: list[FileRecord], directories: list[DirRecord], warnings: list[ScanWarning]
    ) -> None:
        grouped: dict[FileIdentity, list[str]] = {}
        for record in chain(files, directories):
            if record.file_identity is not None:
                grouped.setdefault(record.file_identity, []).append(record.rel_path)
            if isinstance(record, FileRecord) and record.nlink > 1:
                warnings.append(ScanWarning(ScanWarningCode.MULTI_LINK, record.rel_path, str(record.nlink)))
        for paths in grouped.values():
            if len(paths) > 1:
                ordered = sorted(paths)
                warnings.append(
                    ScanWarning(
                        ScanWarningCode.DUPLICATE_IDENTITY,
                        ordered[0],
                        " | ".join(ordered),
                    )
                )

    @staticmethod
    def _warning_sort_key(warning: ScanWarning) -> tuple[str, str, str]:
        key = normalize_relative_path(warning.rel_path, allow_root=True) if warning.rel_path is not None else ""
        return warning.code.value, key, warning.detail

    @staticmethod
    def _offline_result(
        root: Root,
        scope: ScanScope,
        error: OSError,
        code: ScanWarningCode,
        *,
        population_admission: ScanPopulationAdmission | None = None,
    ) -> ScanResult:
        if population_admission is not None:
            population_admission.require_informational_source_rows(1)
        return ScanResult(
            root=root,
            volume_id=None,
            volume_evidence=None,
            profile=CapabilityProfile("UNKNOWN", 2_000_000_000, False, None, 32767, False, False),
            files=(),
            directories=(),
            unsupported=(),
            warnings=(ScanWarning(code, None, logical_error_text(error)),),
            scope=scope,
            complete=False,
        )


def scan(
    root: Root,
    ignores: IgnoreSet,
    ctx: RunContext,
    scope: ScanScope | None = None,
    *,
    trusted_anchor: str | None = None,
    population_admission: ScanPopulationAdmission | None = None,
) -> ScanResult:
    return WalkingScanner().scan(
        root,
        ignores,
        ctx,
        scope,
        trusted_anchor=trusted_anchor,
        population_admission=population_admission,
    )


# Disk usage consumes listing metadata only. It has no sync ignore policy,
# per-file identity fallback, sorted file population or persistent records.
STORAGE_DIRECTORY_LIMIT = 1_000_000
STORAGE_FILE_ID_LIMIT = 1_250_000
_STORAGE_TRASH = IgnoreSet(exact_names=frozenset(), exclude_owned_temps=False)
_CLOUD = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
_KEEP_ZERO_ALLOCATION = _CLOUD | stat_module.FILE_ATTRIBUTE_SPARSE_FILE | stat_module.FILE_ATTRIBUTE_COMPRESSED
_FILE_SUPPORTS_REPARSE_POINTS = 0x80
_FILE_ID_EXTD_DIRECTORY_INFO = 19
_FILE_FULL_DIRECTORY_INFO = 14


class StorageLimit(Exception):
    pass


class StorageEntryError(OSError):
    """A gap the census can skip but a focused listing must report."""

    def __init__(self, reason: Literal["unsupported-name", "incomplete", "timeout"]):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class StorageRoot:
    authority: RootAuthority
    identity: FileIdentity | None

    @property
    def volume(self) -> bool:
        path = self.authority.logical_root
        return path == Path(path).anchor


@dataclass(frozen=True, slots=True)
class StorageDirectory:
    parent: int | None
    name: str
    modified: int | None
    owned: bool
    cloud: bool
    file_index: int | None = None
    direct_files: int = 0
    direct_bytes: int = 0
    direct_allocated: int = 0
    listed: bool = False
    incomplete: bool = False
    skipped: bool = False
    size: int | None = None
    allocated: int | None = None
    files: int = 0
    folders: int = 0
    unread: bool = False


@dataclass(frozen=True, slots=True)
class StorageEntry:
    name: str
    directory: bool
    size: int | None
    allocated: int | None
    modified: int | None
    owned: bool
    cloud: bool


def _admit_storage_root(authority: RootAuthority) -> tuple[NativeVolumeInfo, FileIdentity | None]:
    path = authority.logical_root
    volume_name(Path(path).anchor)  # Reject remote and redirected letters before probing the path.
    volume = admit_root(authority)
    observed = _scan_start_stat(NativeScannerBackend(), path, volume.evidence.device_id)
    if not is_directory_stat(observed) or is_reparse_stat(observed) or _attributes(observed) & _CLOUD:
        raise OSError("Not an ordinary local folder")
    serial, fs = volume.volume_id.serial, volume.volume_id.fs_type
    identity = file_identity_from_stat(serial, fs, observed.st_ino)
    if supports_stable_file_identity(fs):
        if identity is None or not identity.file_index:
            raise OSError("Missing folder identity")
    elif volume.filesystem_flags & _FILE_SUPPORTS_REPARSE_POINTS:
        raise OSError("Cannot identify redirected folders")
    return volume, identity


def storage_root(path: str) -> StorageRoot:
    path = lexical_absolute_path(path)
    volume, identity = _admit_storage_root(RootAuthority(path))
    authority = RootAuthority(path, volume.evidence.device_id, volume.volume_id)
    return StorageRoot(authority, identity)


def storage_chain(directories: Sequence[StorageDirectory], index: int) -> list[StorageDirectory]:
    """Materialize just the current path, including its root."""
    if not 0 <= index < len(directories):
        raise IndexError(index)
    chain = []
    while index is not None:
        directory = directories[index]
        chain.append(directory)
        index = directory.parent
    chain.reverse()
    return chain


def _check_storage_root(root: StorageRoot, check: Callable[[], None]) -> NativeVolumeInfo:
    check()
    volume, current = _admit_storage_root(root.authority)
    if current != root.identity:
        raise OSError("Root folder changed")
    return volume


class _HandleInfo(ctypes.Structure):
    """BY_HANDLE_FILE_INFORMATION, including the serial even on non-ID volumes."""

    _fields_ = [
        ("attributes", wintypes.DWORD),
        ("times", wintypes.FILETIME * 3),
        ("serial", wintypes.DWORD),
        ("size", wintypes.DWORD * 2),
        ("links", wintypes.DWORD),
        ("index", wintypes.DWORD * 2),
    ]


# NextEntryOffset, LastWriteTime, EndOfFile, AllocationSize, FileAttributes, FileNameLength. Skip EaSize.
_DIRECTORY_PREFIX = struct.Struct("<I20xq8xqqII4x")


def _storage_page(buffer, stable: bool, file_ids: bool):
    """Decode one FILE_FULL_DIR_INFO or FILE_ID_EXTD_DIR_INFO chain."""
    offset = 0
    header = 88 if stable else _DIRECTORY_PREFIX.size
    while True:
        start = offset + header
        if start > len(buffer):
            raise StorageEntryError("incomplete")
        step, ticks, size, allocated, attributes, length = _DIRECTORY_PREFIX.unpack_from(buffer, offset)
        end = start + length
        if not length or length % 2 or end > len(buffer) or (step and (step % 8 or offset + step < end)):
            raise StorageEntryError("incomplete")
        name = buffer[start:end].decode("utf-16-le", "surrogatepass")
        if name not in (".", ".."):
            identifier = None
            if stable and (file_ids or attributes & FILE_ATTRIBUTE_DIRECTORY):
                identifier = file_index_128_from_bytes(buffer[start - 16:start])
            modified = (ticks - 116444736000000000) * 100
            yield name, attributes, size, allocated, modified if 0 <= modified <= MAX_SIGNED_64 else None, identifier
        if not step:
            return
        offset += step


class _StorageReader:
    """One format and scratch buffer for this walk or focused listing."""

    def __init__(self, root: StorageRoot, check: Callable[[], None], file_ids: bool = False):
        self.root = root
        self.check = check
        self.serial = root.authority.expected_volume_id.serial
        self.file_ids = file_ids
        self.info_class = _FILE_ID_EXTD_DIRECTORY_INFO if root.identity else _FILE_FULL_DIRECTORY_INFO
        self.buffer = ctypes.create_string_buffer(65536)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.create = kernel.CreateFileW
        self.create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        self.create.restype = wintypes.HANDLE
        self.info = kernel.GetFileInformationByHandle
        self.info.argtypes = [wintypes.HANDLE, ctypes.POINTER(_HandleInfo)]
        self.info.restype = wintypes.BOOL
        self.query = kernel.GetFileInformationByHandleEx
        self.query.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        self.query.restype = wintypes.BOOL
        self.close = kernel.CloseHandle
        self.close.argtypes = [wintypes.HANDLE]
        self.close.restype = wintypes.BOOL

    def _open(self, path: str) -> int:
        # Only an exact admitted folder mount may follow the final component.
        authority = self.root.authority
        mount = (path == authority.logical_root and path != Path(path).anchor
                 and _same_logical_path(path, authority.reviewed_anchor))
        flags = 0x02000000 if mount else 0x02200000  # BACKUP_SEMANTICS, OPEN_REPARSE_POINT
        # FILE_LIST_DIRECTORY | FILE_READ_ATTRIBUTES, share read/write/delete, OPEN_EXISTING.
        handle = self.create(to_extended_length_path(path), 0x81, 7, None, 3, flags, None)
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def _verify(self, handle: int, expected: int | None) -> None:
        info = _HandleInfo()
        if not self.info(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if (not info.attributes & FILE_ATTRIBUTE_DIRECTORY
                or info.attributes & (FILE_ATTRIBUTE_REPARSE_POINT | _CLOUD)
                or f"{info.serial:08X}" != self.serial):
            raise OSError("Not a local folder on the scanned volume")
        if self.root.identity is not None:
            current = file_identity_from_windows_handle(handle, self.query) if expected is not None else None
            if current is None or current.volume_serial != self.serial or current.file_index != expected:
                raise OSError("Folder changed")

    def entries(self, path: str, file_index: int | None):
        self.check()
        handle = self._open(path)
        try:
            self._verify(handle, file_index)
            first_page = True
            while True:
                self.check()
                # GetFileInformationByHandleEx reports success, not a byte count.
                ctypes.memset(self.buffer, 0, len(self.buffer))
                if not self.query(handle, self.info_class, self.buffer, len(self.buffer)):
                    error = ctypes.get_last_error()
                    if error == 18 or (first_page and is_drive_no_match(path, error)):
                        return
                    raise ctypes.WinError(error)
                first_page = False
                for name, attributes, size, allocated, modified, identifier in _storage_page(
                    self.buffer, self.info_class == _FILE_ID_EXTD_DIRECTORY_INFO, self.file_ids
                ):
                    self.check()
                    directory = bool(attributes & FILE_ATTRIBUTE_DIRECTORY)
                    try:
                        if "\\" in validate_relative_path(name):
                            raise PathValidationError("Invalid folder entry")
                        if directory:
                            require_utf16_path(os.path.join(path, name), "storage folder")
                    except PathValidationError:
                        yield StorageEntryError("unsupported-name")
                        continue
                    except ValueError:
                        yield StorageEntryError("incomplete")
                        continue
                    cloud = bool(attributes & _CLOUD)
                    redirected = bool(attributes & FILE_ATTRIBUTE_REPARSE_POINT)
                    if directory or (redirected and not cloud):
                        size = allocated = None
                    elif size < 0 or allocated < 0:
                        size = size if size >= 0 else None
                        allocated = allocated if allocated >= 0 else None
                    elif allocated == 0 and not attributes & _KEEP_ZERO_ALLOCATION:
                        allocated = size
                    yield name, directory, size, allocated, modified, cloud, redirected, identifier
        finally:
            self.close(handle)


def list_storage(root: StorageRoot, chain: list[StorageDirectory],
                 check: Callable[[], None]) -> Iterator[StorageEntry]:
    """Recheck the root on both sides of this independent focused read."""
    folder = chain[-1]
    if not folder.listed:
        raise OSError("Folder was unreadable")
    _check_storage_root(root, check)
    path = os.path.join(*(directory.name for directory in chain))
    reader = _StorageReader(root, check)
    with closing(reader.entries(path, folder.file_index)) as entries:
        for entry in entries:
            if isinstance(entry, StorageEntryError):
                raise entry
            name, directory, size, allocated, modified, cloud, _, _ = entry
            owned = (_STORAGE_TRASH.excludes(name, is_directory=True) if directory
                     else owned_temp_run_id(name) is not None)
            yield StorageEntry(name, directory, size, allocated, modified, owned, cloud)
    _check_storage_root(root, check)
    check()


StorageLinkError = Literal["missing-id", "id-limit"]


class _DriveLinks:
    """Sum by name less the largest allocation for each ID on this one volume."""

    def __init__(self):
        self.largest: dict[int, int] = {}
        self.repeated = 0

    def add(self, identifier: int | None, allocated: int) -> StorageLinkError | None:
        if not identifier:
            return "missing-id"
        previous = self.largest.get(identifier)
        if previous is None:
            if len(self.largest) >= STORAGE_FILE_ID_LIMIT:
                return "id-limit"
            self.largest[identifier] = allocated
        else:
            self.largest[identifier] = max(previous, allocated)
            self.repeated = checked_add_signed_64(self.repeated, min(previous, allocated), "repeated bytes")
        return None


def walk_storage(root: StorageRoot, check: Callable[[], None]) -> tuple[list[StorageDirectory], int | StorageLinkError | None]:
    """After the root, append contiguous sibling groups in ascending parent index order."""
    volume = _check_storage_root(root, check)
    hardlinks = bool(volume.filesystem_flags & FILE_SUPPORTS_HARD_LINKS)
    links = _DriveLinks() if root.volume and hardlinks else None
    correction: int | StorageLinkError | None = 0 if root.volume and not hardlinks else None
    reader = _StorageReader(root, check, links is not None)
    path = root.authority.logical_root
    root_index = root.identity.file_index if root.identity is not None else None
    directories = [StorageDirectory(None, path, None, False, False, root_index)]
    parents: deque[str] = deque()
    seen: set[int] = set()
    names: dict[str, str] = {}
    for index, directory in enumerate(directories):
        check()
        if directory.skipped:
            continue
        if index:
            path = os.path.join(parents.popleft(), directory.name)
        count = size = allocated = 0
        incomplete = False
        try:
            file_index = directory.file_index
            if file_index is not None:
                if file_index in seen:
                    raise OSError("Repeated directory")
                seen.add(file_index)
            with closing(reader.entries(path, file_index)) as entries:
                for entry in entries:
                    if isinstance(entry, StorageEntryError):
                        incomplete = True
                        continue
                    name, folder, length, allocation, modified, cloud, redirected, identifier = entry
                    if not folder:
                        count += 1
                        incomplete |= length is None or allocation is None
                        size = checked_add_signed_64(size, length or 0, "storage bytes")
                        if allocation is None:
                            continue
                        allocated = checked_add_signed_64(allocated, allocation, "storage allocation")
                        if links is not None:
                            error = links.add(identifier, allocation)
                            if error is not None:
                                correction = error
                                links = None
                                reader.file_ids = False
                        continue
                    if len(directories) >= STORAGE_DIRECTORY_LIMIT:
                        raise StorageLimit
                    skip = cloud or redirected
                    child_id = identifier if identifier and not skip else None
                    name = names.setdefault(name, name)
                    directories.append(StorageDirectory(
                        index, name, modified, _STORAGE_TRASH.excludes(name, is_directory=True),
                        cloud, child_id, incomplete=skip, skipped=skip, unread=skip,
                    ))
                    if not skip:
                        parents.append(path)
        except ScalarDomainError:
            raise
        except (OSError, ValueError):
            if not index:
                raise
            incomplete = True
            listed = False
        else:
            listed = True
        directories[index] = replace(
            directory, listed=listed, incomplete=incomplete, unread=incomplete,
            direct_files=count, direct_bytes=size, direct_allocated=allocated,
            files=count, size=size, allocated=allocated,
        )
    _check_storage_root(root, check)
    return directories, links.repeated if links is not None else correction
