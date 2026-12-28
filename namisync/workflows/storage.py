"""One ephemeral directory census and bounded live reads of its focused folder."""

from __future__ import annotations

import heapq
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Literal

from namisync.core.disk_topology import drive_info
from namisync.core.models import Root
from namisync.core.pathing import fold_path_text, lexical_absolute_path
from namisync.core.scalars import MAX_SIGNED_64, ScalarDomainError, checked_add_signed_64
from namisync.core.session import Disposition, FailureDetail, OperationResult, RunContext, SessionState
from namisync.modules.scanner import (
    STORAGE_DIRECTORY_LIMIT, StorageDirectory, StorageEntryError, StorageLimit, StorageRoot, list_storage,
    storage_chain, walk_storage,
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
class StorageFolder(StorageDirectory):
    size: int | None = None
    files: int = 0
    folders: int = 0
    unread: bool = False


@dataclass(frozen=True, slots=True)
class StorageFile:
    name: str
    size: int | None
    modified: int | None
    owned: bool
    cloud: bool

    def __lt__(self, other: StorageFile) -> bool:
        """The least desirable survivor leads the heap, breaking ties by name."""
        if self.size != other.size:
            return self.size is None or (other.size is not None and self.size < other.size)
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


@dataclass(frozen=True, slots=True)
class StorageSnapshot:
    root: StorageRoot
    folders: tuple[StorageFolder, ...]
    used: int | None
    capacity: int | None = None

    @property
    def unread(self) -> bool:
        return self.folders[0].unread

    @property
    def volume(self) -> bool:
        return self.root.volume

    @property
    def remainder(self) -> int | None:
        scanned = self.folders[0].size
        if self.used is None or scanned is None or self.used < scanned:
            return None
        return self.used - scanned

    def path(self, index: int) -> str:
        return os.path.join(*(folder.name for folder in storage_chain(self.folders, index)))

    def _children(self, index: int) -> tuple[int, ...]:
        return tuple(i for i, folder in enumerate(self.folders) if folder.parent == index)

    def failed_listing(self, index: int, error: _ListingError) -> StorageListing:
        return StorageListing(self._children(index), error=error)

    def listing(self, index: int) -> StorageListing:
        deadline = monotonic() + _LISTING_SECONDS

        def check() -> None:
            if monotonic() >= deadline:
                raise TimeoutError

        chain = storage_chain(self.folders, index)
        folder = chain[-1]
        children = self._children(index)
        missing = {self.folders[i].name for i in children}
        files: list[StorageFile] = []
        count = size = unknown = 0
        changed = limited = False
        try:
            for position, entry in enumerate(list_storage(self.root, chain, check), 1):
                if entry.directory:
                    changed |= entry.name not in missing
                    missing.discard(entry.name)
                else:
                    count += 1
                    size = checked_add_signed_64(size, entry.size or 0, "live file bytes")
                    unknown += entry.size is None
                if not limited and max(position, count + len(children)) > _FULL_LISTING:
                    limited = True
                    files.sort(reverse=True)
                    del files[_LARGEST_FILES:]
                    heapq.heapify(files)
                if entry.directory:
                    continue
                file = StorageFile(entry.name, entry.size, entry.modified, entry.owned, entry.cloud)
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
        changed |= bool(missing) or (count, size) != (folder.direct_files, folder.direct_bytes)
        omitted = size - sum(file.size or 0 for file in files)
        if unknown > sum(file.size is None for file in files):
            omitted = None
        return StorageListing(children, tuple(files), None, changed, limited, count - len(files), omitted)


def _snapshot(root: StorageRoot, check: Callable[[], None]) -> StorageSnapshot:
    used = capacity = None
    if root.volume:
        info = drive_info(root.authority.logical_root)
        if info.total is not None and info.free is not None and 0 <= info.total - info.free <= MAX_SIGNED_64:
            used = info.total - info.free
            capacity = info.total
    directories = walk_storage(root, check)
    # Parents precede their children in the scanner queue. Fold once backwards.
    sizes = [d.direct_bytes for d in directories]
    files = [d.direct_files for d in directories]
    folders = [0] * len(directories)
    unread = [d.incomplete for d in directories]
    result = []
    for i in reversed(range(len(directories))):
        check()
        d = directories[i]
        parent = d.parent
        if parent is not None:
            sizes[parent] = checked_add_signed_64(sizes[parent], sizes[i], "folder bytes")
            files[parent] += files[i]
            folders[parent] += 1 + folders[i]
            unread[parent] |= unread[i]
        result.append(StorageFolder(
            parent, d.name, d.modified, d.owned, d.cloud, d.identity, d.direct_files, d.direct_bytes,
            d.listed, d.incomplete, d.skipped, sizes[i] if d.listed else None, files[i], folders[i], unread[i],
        ))
    return StorageSnapshot(root, tuple(reversed(result)), used, capacity)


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
