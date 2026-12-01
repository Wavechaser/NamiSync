from __future__ import annotations

import os
from pathlib import Path

from namisync.core.execution import Retry, Stop
from namisync.modules.executor import NativeFileSystem

from _executor_fixtures import FakeRecorder, _sharing_violation


class SharingViolationWriter:
    def __init__(self, stream) -> None:
        self.stream = stream
        self.writes = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()

    def write(self, data) -> int:
        self.writes += 1
        if self.writes == 2:
            raise _sharing_violation("sharing violation during streamed write")
        return self.stream.write(data)

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


class MidCopySharingOnceFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.create_attempts = 0
        self.cleaned: list[Path] = []

    def create_temp(self, path: Path, *, allocation_size: int | None):
        self.create_attempts += 1
        stream = super().create_temp(
            path, allocation_size=allocation_size
        )
        if self.create_attempts == 1:
            return SharingViolationWriter(stream)
        return stream

    def remove_owned_temp(self, path: Path) -> None:
        if path.exists():
            self.cleaned.append(path)
        super().remove_owned_temp(path)


class RefusingFlushRecorder(FakeRecorder):
    def __init__(self, *refusals: int) -> None:
        super().__init__()
        self.refusals = refusals

    def flush(self) -> None:
        self.flushes += 1
        if self.flushes in self.refusals:
            raise RuntimeError(f"flush {self.flushes} refused")


def _replace_published_target(path: Path, fs: NativeFileSystem) -> None:
    published = fs.stat_path(path)
    assert published is not None
    replacement = path.with_name(f".{path.name}.foreign")
    replacement.write_bytes(b"bad-version")
    os.utime(
        replacement,
        ns=(replacement.stat().st_atime_ns, published.mtime_ns),
    )
    replacement_stat = fs.stat_path(replacement)
    assert replacement_stat is not None
    assert replacement_stat.size == published.size
    assert replacement_stat.mtime_ns == published.mtime_ns
    assert replacement_stat.file_identity != published.file_identity
    os.replace(replacement, path)


class PrepareSharingFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.failed = False
        self.attempts = 0

    def open_source(self, path: Path):
        self.attempts += 1
        self.failed = True
        raise _sharing_violation("sharing violation before durable ownership")


class ReplaceSharingAlwaysFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0

    def replace(self, temp: Path, target: Path) -> None:
        self.attempts += 1
        raise _sharing_violation("persistent replace sharing violation")


class RetryThenStopPolicy:
    def on_item_failed(self, operation, error, attempt):
        del operation, error
        return Retry(0) if attempt == 1 else Stop()
