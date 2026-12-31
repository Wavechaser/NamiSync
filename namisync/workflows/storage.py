"""One ephemeral directory census and bounded live reads of its focused folder."""

from __future__ import annotations

import heapq
import os
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from dataclasses import dataclass, replace
from operator import attrgetter
from pathlib import Path
from time import monotonic
from typing import Literal

from namisync.core.disk_topology import drive_info
from namisync.core.models import Root
from namisync.core.pathing import fold_path_text, lexical_absolute_path
from namisync.core.scalars import MAX_SIGNED_64, ScalarDomainError, checked_add_signed_64
from namisync.core.session import Disposition, FailureDetail, OperationResult, RunContext, SessionState
from namisync.modules.scanner import (
    STORAGE_DIRECTORY_LIMIT, StorageDirectory as StorageFolder, StorageEntryError, StorageLimit, StorageRoot,
    StorageLinkError, list_storage, storage_chain, walk_storage,
)


STORAGE_KIND = "storage"
_FULL_LISTING = 32_768
_LARGEST_FILES = 4_096
_LISTING_SECONDS = 3
_ListingError = Literal["unavailable", "unsupported-name", "incomplete", "timeout", "busy"]


class StorageLocationUnavailable(ValueError):
    """The requested path cannot be admitted as a local folder."""


@dataclass(frozen=True, slots=True)
class StorageRequest:
    request_id: str
    path: str

    def __post_init__(self) -> None:
        Root(self.path, STORAGE_KIND)
        if not Path(self.path).is_absolute():
            raise ValueError("Choose an absolute path to a local folder or drive.")
        object.__setattr__(self, "path", lexical_absolute_path(self.path))


@dataclass(frozen=True, slots=True)
class StorageCheckpoint:
    request: StorageRequest
    root: StorageRoot


@dataclass(frozen=True, slots=True)
class StorageFile:
    name: str
    size: int | None
    allocated: int | None
    modified: int | None
    owned: bool
    cloud: bool

    def __lt__(self, other: StorageFile) -> bool:
        """The least desirable survivor leads the heap, breaking ties by name."""
        if self.allocated != other.allocated:
            return self.allocated is None or (other.allocated is not None and self.allocated < other.allocated)
        return (fold_path_text(self.name), self.name) > (fold_path_text(other.name), other.name)


@dataclass(frozen=True, slots=True)
class StorageListing:
    children: tuple[int, ...]
    files: tuple[StorageFile, ...] = ()
    error: _ListingError | None = None
    changed: bool = False
    limited: bool = False
    omitted_files: int = 0
    omitted_bytes: int | None = 0
    omitted_logical: int | None = 0


@dataclass(frozen=True, slots=True)
class StorageSnapshot:
    root: StorageRoot
    folders: tuple[StorageFolder, ...]
    used: int | None
    capacity: int | None = None
    repeated_bytes: int | None = None
    link_error: StorageLinkError | None = None

    @property
    def unread(self) -> bool:
        return self.folders[0].unread

    @property
    def volume(self) -> bool:
        return self.root.volume

    @property
    def scanned(self) -> int | None:
        total = self.folders[0].allocated
        if total is None or self.repeated_bytes is None or total < self.repeated_bytes:
            return None
        return total - self.repeated_bytes

    def path(self, index: int) -> str:
        return os.path.join(*(folder.name for folder in storage_chain(self.folders, index)))

    def child_range(self, index: int) -> range:
        """walk_storage orders siblings by parent index. Only the root has no parent."""
        parent = attrgetter("parent")
        start = bisect_left(self.folders, index, lo=1, key=parent)
        return range(start, bisect_right(self.folders, index, lo=start, key=parent))

    def failed_listing(self, index: int, error: _ListingError) -> StorageListing:
        return StorageListing(tuple(self.child_range(index)), error=error)

    def listing(self, index: int) -> StorageListing:
        deadline = monotonic() + _LISTING_SECONDS

        def check() -> None:
            if monotonic() >= deadline:
                raise TimeoutError

        chain = storage_chain(self.folders, index)
        folder = chain[-1]
        children = tuple(self.child_range(index))
        missing = {self.folders[i].name for i in children}
        files: list[StorageFile] = []
        count = size = allocated = unknown_size = unknown_allocation = 0
        changed = limited = False
        try:
            for position, entry in enumerate(list_storage(self.root, chain, check), 1):
                if entry.directory:
                    changed |= entry.name not in missing
                    missing.discard(entry.name)
                else:
                    count += 1
                    size = checked_add_signed_64(size, entry.size or 0, "live file bytes")
                    allocated = checked_add_signed_64(allocated, entry.allocated or 0, "live file allocation")
                    unknown_size += entry.size is None
                    unknown_allocation += entry.allocated is None
                if not limited and max(position, count + len(children)) > _FULL_LISTING:
                    limited = True
                    files.sort(reverse=True)
                    del files[_LARGEST_FILES:]
                    heapq.heapify(files)
                if entry.directory:
                    continue
                file = StorageFile(entry.name, entry.size, entry.allocated, entry.modified, entry.owned, entry.cloud)
                if not limited:
                    files.append(file)
                elif len(files) < _LARGEST_FILES:
                    heapq.heappush(files, file)
                else:
                    heapq.heappushpop(files, file)
            check()
        except StorageEntryError as error:
            return StorageListing(children, error=error.reason)
        except TimeoutError:
            return StorageListing(children, error="timeout")
        except ScalarDomainError:
            return StorageListing(children, error="incomplete")
        except (OSError, ValueError):
            return StorageListing(children, error="unavailable")
        changed |= bool(missing) or (count, size, allocated) != (
            folder.direct_files, folder.direct_bytes, folder.direct_allocated,
        )
        omitted = allocated - sum(file.allocated or 0 for file in files)
        logical = size - sum(file.size or 0 for file in files)
        if unknown_allocation > sum(file.allocated is None for file in files):
            omitted = None
        if unknown_size > sum(file.size is None for file in files):
            logical = None
        return StorageListing(children, tuple(files), None, changed, limited, count - len(files), omitted, logical)


def _fold(directories: list[StorageFolder], check: Callable[[], None]) -> tuple[StorageFolder, ...]:
    """Parents precede their children. Replace each parent in the private scanner queue."""
    for i in reversed(range(len(directories))):
        check()
        folder = directories[i]
        if folder.parent is not None:
            parent = directories[folder.parent]
            directories[folder.parent] = replace(
                parent,
                size=checked_add_signed_64(parent.size or 0, folder.size or 0, "folder bytes"),
                allocated=checked_add_signed_64(parent.allocated or 0, folder.allocated or 0, "folder allocation"),
                files=parent.files + folder.files,
                folders=parent.folders + 1 + folder.folders,
                unread=parent.unread or folder.unread,
            )
        # Even a failed listing may have contributed files and queued children.
        if not folder.listed and folder.size is not None:
            directories[i] = replace(folder, size=None, allocated=None)
    return tuple(directories)


def _snapshot(root: StorageRoot, check: Callable[[], None]) -> StorageSnapshot:
    used = capacity = None
    if root.volume:
        info = drive_info(root.authority.logical_root)
        if info.total is not None and info.free is not None and 0 <= info.total - info.free <= MAX_SIGNED_64:
            used = info.total - info.free
            capacity = info.total
    directories, correction = walk_storage(root, check)
    return StorageSnapshot(
        root, _fold(directories, check), used, capacity,
        repeated_bytes=correction if isinstance(correction, int) else None,
        link_error=correction if isinstance(correction, str) else None,
    )


class StorageInvocation:
    def __init__(self, checkpoint: StorageCheckpoint, publish: Callable[[str, StorageSnapshot], None]):
        self.checkpoint = checkpoint
        self.publish = publish

    def snapshot(self) -> StorageCheckpoint:
        return self.checkpoint

    def run(self, context: RunContext) -> OperationResult:
        context.checkpoint()
        try:
            result = _snapshot(self.checkpoint.root, context.checkpoint)
        except StorageLimit:
            failure = FailureDetail("StorageLimit",
                                    f"More than {STORAGE_DIRECTORY_LIMIT:,} folders. Choose a smaller folder.")
        except ScalarDomainError:
            failure = FailureDetail("StorageSize", "The total size is too large. Choose a smaller folder.")
        except (OSError, ValueError):
            failure = FailureDetail("FolderUnavailable", "The folder is unavailable or changed.")
        else:
            context.checkpoint()
            self.publish(self.checkpoint.request.request_id, result)
            return OperationResult(SessionState.COMPLETED)
        return OperationResult(SessionState.REFUSED, disposition=Disposition.UNRUN, error=failure)
