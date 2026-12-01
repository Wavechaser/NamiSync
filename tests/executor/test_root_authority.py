from __future__ import annotations

from contextlib import nullcontext
import ctypes
from dataclasses import replace
import os
from pathlib import Path
import stat as stat_module
from types import SimpleNamespace
from typing import Callable

import pytest
from xxhash import xxh3_128

import namisync.modules.executor.native as executor_module
import namisync.modules.executor.runtime as executor_runtime
import namisync.core.root_authority as root_authority_module
from namisync.core.pathing import PathValidationError
from namisync.core.root_authority import RootAuthority, RootHold
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.execution import CopyDigest, ItemRecordingReason
from namisync.core.models import FileStat, IgnoreSet, Root, VolumeId
from namisync.core.planning import OperationKind, Plan, PlanOperation
from namisync.core.session import Canceled, PauseRequested, RunContext, SessionState
from namisync.modules.executor import (
    BoundedFailurePolicy,
    NativeCopyBackend,
    NativeFileSystem,
    UnsafeExecutionPath,
    execute,
)
from namisync.modules.scanner import scan

from _executor_fixtures import (
    RUN_ID,
    FakeRecorder,
    _create_directory_reparse,
    _item_outcome,
    _operation,
    _plan,
    _policies,
    _profile,
    _nonbyte_mutation_operation,
    _require_directory_reparse,
    _roots,
    _run,
    _sharing_violation,
    _xset,
)


@pytest.fixture
def fallback_root_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep actual root swaps covered on the original unholdable path.

    The held counterpart independently proves blocked rename and unswapped
    success; these tests still require the swap and the original refusal.
    """
    monkeypatch.setattr(
        executor_module, "hold_root",
        lambda authority: nullcontext(RootHold(authority, None, "acquisition_failed")),
    )


def _with_reviewed_target_binding(plan: Plan, target: Path) -> Plan:
    target_snapshot = scan(
        Root(str(target), "target"),
        IgnoreSet(),
        RunContext(lambda _event: None, lambda: None),
    )
    assert target_snapshot.volume_id is not None
    assert target_snapshot.volume_evidence is not None
    return replace(
        plan,
        target_volume_id=target_snapshot.volume_id,
        target_volume_evidence=target_snapshot.volume_evidence,
    )


def _with_reviewed_source_binding(plan: Plan, source: Path) -> Plan:
    source_snapshot = scan(
        Root(str(source), "source"),
        IgnoreSet(),
        RunContext(lambda _event: None, lambda: None),
    )
    assert source_snapshot.volume_id is not None
    assert source_snapshot.volume_evidence is not None
    return replace(
        plan,
        source_volume_id=source_snapshot.volume_id,
        source_volume_evidence=source_snapshot.volume_evidence,
    )


class TargetRootReadGuardFileSystem(NativeFileSystem):
    def __init__(self, target_root: Path) -> None:
        self.target_root = target_root
        self.swapped = False
        self.decoy_stats: dict[str, FileStat] = {}
        self.decoy_reads: list[Path] = []
        self.replace_calls = 0

    def stat_path(self, path: Path) -> FileStat | None:
        if self.swapped and (
            path == self.target_root or self.target_root in path.parents
        ):
            self.decoy_reads.append(path)
            relative = str(path.relative_to(self.target_root)).replace(os.sep, "\\")
            return self.decoy_stats.get(relative)
        return super().stat_path(path)

    def replace(self, temp: Path, target: Path) -> None:
        self.replace_calls += 1
        super().replace(temp, target)


class PrepareBoundaryRootSwapFileSystem(TargetRootReadGuardFileSystem):
    def __init__(
        self,
        target_root: Path,
        redirected_root: Path,
        *,
        temp_name: str,
        swap_on_source_enter: bool,
    ) -> None:
        super().__init__(target_root)
        self.redirected_root = redirected_root
        self.temp_name = temp_name
        self.swap_on_source_enter = swap_on_source_enter
        self.detached_root = target_root.with_name(
            f"{target_root.name}-detached-{RUN_ID}"
        )
        self.create_calls = 0
        self.finalize_calls = 0

    def swap_root(self) -> None:
        if self.swapped:
            return
        temp = self.target_root / self.temp_name
        temp_stat = NativeFileSystem.stat_path(self, temp)
        temp_payload = None if temp_stat is None else temp.read_bytes()
        if temp_stat is not None:
            self.decoy_stats[self.temp_name] = temp_stat
        self.target_root.rename(self.detached_root)
        if temp_payload is not None:
            (self.redirected_root / self.temp_name).write_bytes(temp_payload)
        _create_directory_reparse(self.target_root, self.redirected_root)
        self.swapped = True

    def open_source(self, path: Path):
        stream = super().open_source(path)
        if not self.swap_on_source_enter:
            return stream
        owner = self

        class _SwapOnEnter:
            def __enter__(self):
                opened = stream.__enter__()
                owner.swap_root()
                return opened

            def __exit__(self, *args):
                return stream.__exit__(*args)

        return _SwapOnEnter()

    def create_temp(self, path: Path, *, allocation_size: int | None):
        self.create_calls += 1
        return super().create_temp(path, allocation_size=allocation_size)

    def finalize_temp(self, path: Path, *args, **kwargs) -> FileStat:
        self.finalize_calls += 1
        return super().finalize_temp(path, *args, **kwargs)


class RootSwapAfterCopyBackend(NativeCopyBackend):
    def __init__(self, swap_root: Callable[[], None]) -> None:
        super().__init__(hasher_factory=xxh3_128)
        self._swap_root = swap_root

    def copy(self, source, target, **kwargs) -> CopyDigest:
        digest = super().copy(source, target, **kwargs)
        target.flush()
        target.close()
        self._swap_root()
        return digest


@pytest.mark.parametrize(
    "swap_boundary",
    ("source-open", "after-copy"),
)
@pytest.mark.usefixtures("fallback_root_holds")
def test_copy_prepare_revalidates_root_after_blocking_boundaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    swap_boundary: str,
) -> None:
    source, target = _roots(tmp_path)
    redirected = tmp_path / "redirected-target"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)
    source_name = "file.bin"
    (source / source_name).write_bytes(b"new-version")
    setup_fs = NativeFileSystem()
    source_stat = setup_fs.stat(source, source_name)
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path=source_name,
        target_rel_path=source_name,
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    temp_name = f"{source_name}.synctmp-{RUN_ID}-{operation.op_id}"
    fs = PrepareBoundaryRootSwapFileSystem(
        target,
        redirected,
        temp_name=temp_name,
        swap_on_source_enter=swap_boundary == "source-open",
    )
    if swap_boundary == "after-copy":
        # The decoy setup reads the temp by pathname before swapping the root.
        monkeypatch.setattr(fs, "_copied_files", lambda: None)
    policies = (
        _policies()
        if swap_boundary == "source-open"
        else _policies(copy_backend=RootSwapAfterCopyBackend(fs.swap_root))
    )
    plan = _with_reviewed_target_binding(
        _plan(source, target, (operation,)),
        target,
    )

    result, events, recorder = _run(
        _xset(plan),
        fs=fs,
        policies=policies,
    )

    item = _item_outcome(events)
    assert fs.swapped
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert fs.create_calls == (0 if swap_boundary == "source-open" else 1)
    assert fs.finalize_calls == 0
    assert fs.decoy_reads == []
    assert recorder.calls == []
    assert not (fs.detached_root / source_name).exists()
    if swap_boundary == "source-open":
        assert not (fs.detached_root / temp_name).exists()
        assert not list(redirected.iterdir())
    else:
        assert (fs.detached_root / temp_name).read_bytes() == b"new-version"
        assert (redirected / temp_name).read_bytes() == b"new-version"


class TargetRootSwappingRecorder(FakeRecorder):
    def __init__(
        self,
        target_root: Path,
        redirected_root: Path,
        fs: TargetRootReadGuardFileSystem,
        *,
        live_name: str,
        temp_name: str,
    ) -> None:
        super().__init__()
        self.target_root = target_root
        self.redirected_root = redirected_root
        self.fs = fs
        self.live_name = live_name
        self.temp_name = temp_name
        self.detached_root = target_root.with_name(
            f"{target_root.name}-detached-{RUN_ID}"
        )
        self.swapped = False

    def flush(self) -> None:
        super().flush()
        if self.swapped:
            return
        live = self.target_root / self.live_name
        temp = self.target_root / self.temp_name
        live_stat = self.fs.stat_path(live)
        temp_stat = self.fs.stat_path(temp)
        assert live_stat is not None and temp_stat is not None
        self.fs.decoy_stats = {
            self.live_name: live_stat,
            self.temp_name: temp_stat,
        }
        live_payload = live.read_bytes()
        temp_payload = temp.read_bytes()
        self.target_root.rename(self.detached_root)
        (self.redirected_root / self.live_name).write_bytes(live_payload)
        (self.redirected_root / self.temp_name).write_bytes(temp_payload)
        _create_directory_reparse(self.target_root, self.redirected_root)
        self.fs.swapped = True
        self.swapped = True


@pytest.mark.usefixtures("fallback_root_holds")
def test_update_rejects_target_root_swap_after_recorder_barrier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    redirected = tmp_path / "redirected-target"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)
    source_name = "file.bin"
    (source / source_name).write_bytes(b"new-version")
    (target / source_name).write_bytes(b"old-version")
    fs = TargetRootReadGuardFileSystem(target)
    # Keep the real root swap on the path-finishing fallback.
    monkeypatch.setattr(fs, "_copied_files", lambda: None)
    source_stat = fs.stat(source, source_name)
    target_stat = fs.stat(target, source_name)
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.UPDATE,
        source_rel_path=source_name,
        target_rel_path=source_name,
        source_expected=source_stat,
        target_expected=target_stat,
        intended=source_stat,
    )
    temp_name = f"{source_name}.synctmp-{RUN_ID}-{operation.op_id}"
    plan = _with_reviewed_target_binding(
        _plan(
            source,
            target,
            (operation,),
            trash_on_update=False,
        ),
        target,
    )
    recorder = TargetRootSwappingRecorder(
        target,
        redirected,
        fs,
        live_name=source_name,
        temp_name=temp_name,
    )

    result, events, _ = _run(_xset(plan), fs=fs, recorder=recorder)

    item = _item_outcome(events)
    assert recorder.swapped
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert item.detail["publish_state"] == "unverified"
    assert "reparse" in item.detail["state_error"].lower()
    assert fs.replace_calls == 0
    assert fs.decoy_reads == []
    assert recorder.calls == []
    assert (recorder.detached_root / source_name).read_bytes() == b"old-version"
    assert (recorder.detached_root / temp_name).read_bytes() == b"new-version"
    assert (redirected / source_name).read_bytes() == b"old-version"
    assert (redirected / temp_name).read_bytes() == b"new-version"


class PublishedBackoffRootSwapFileSystem(TargetRootReadGuardFileSystem):
    def __init__(self, target_root: Path, failure_point: str) -> None:
        super().__init__(target_root)
        self.failure_point = failure_point
        self.injected = False

    @staticmethod
    def _sharing_error() -> OSError:
        return _sharing_violation("sharing report after publish")

    def publish_new(self, temp: Path, target: Path) -> None:
        super().publish_new(temp, target)
        if self.failure_point == "committed-publish" and not self.injected:
            self.injected = True
            raise self._sharing_error()

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        if self.failure_point == "published-metadata" and not self.injected:
            self.injected = True
            raise self._sharing_error()
        return super().ensure_published_metadata(path, *args, **kwargs)


@pytest.mark.parametrize(
    "failure_point",
    ("published-metadata", "committed-publish"),
)
@pytest.mark.usefixtures("fallback_root_holds")
def test_published_retry_rejects_matching_decoy_after_target_root_swap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_point: str,
) -> None:
    source, target = _roots(tmp_path)
    redirected = tmp_path / "redirected-target"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)
    source_name = "file.bin"
    (source / source_name).write_bytes(b"new-version")
    fs = PublishedBackoffRootSwapFileSystem(target, failure_point)
    # Both injections precede the successful observation that releases the file.
    monkeypatch.setattr(fs, "_copied_files", lambda: None)
    source_stat = fs.stat(source, source_name)
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path=source_name,
        target_rel_path=source_name,
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    plan = _with_reviewed_target_binding(
        _plan(source, target, (operation,)),
        target,
    )
    detached = target.with_name(f"{target.name}-detached-{RUN_ID}")

    def swap_during_backoff(_delay: float) -> None:
        if fs.swapped:
            return
        published = target / source_name
        published_stat = NativeFileSystem.stat_path(fs, published)
        assert published_stat is not None
        payload = published.read_bytes()
        fs.decoy_stats[source_name] = published_stat
        target.rename(detached)
        (redirected / source_name).write_bytes(payload)
        _create_directory_reparse(target, redirected)
        fs.swapped = True

    result, events, recorder = _run(
        _xset(plan),
        fs=fs,
        policies=_policies(sleep=swap_during_backoff),
    )

    item = _item_outcome(events)
    assert fs.injected and fs.swapped
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert fs.decoy_reads == []
    assert recorder.calls == []
    assert (detached / source_name).read_bytes() == b"new-version"
    assert (redirected / source_name).read_bytes() == b"new-version"
    if failure_point == "published-metadata":
        assert item.detail["publish_state"] == "published"
        assert item.detail["target_state"] == "unverified-after-publish"
        assert "reparse" in item.detail["target_state_error"].lower()
    else:
        assert item.detail["publish_state"] == "unverified"
        assert item.detail["durable_state"] == "publication-unverified"
        assert "reparse" in item.detail["state_error"].lower()


class TrashParentSwappingRecorder(FakeRecorder):
    def __init__(self, target_root: Path, redirected_root: Path) -> None:
        super().__init__()
        self.target_root = target_root
        self.redirected_root = redirected_root
        self.detached_root = target_root / f".detached-trash-{RUN_ID}"
        self.swapped = False

    def flush(self) -> None:
        super().flush()
        if self.swapped:
            return
        run_root = self.target_root / ".synctrash" / str(RUN_ID)
        run_root.rename(self.detached_root)
        _create_directory_reparse(run_root, self.redirected_root)
        self.swapped = True


class TrashCommitThenParentSwapFileSystem(NativeFileSystem):
    def __init__(self, target_root: Path, redirected_root: Path) -> None:
        self.target_root = target_root
        self.redirected_root = redirected_root
        self.detached_root = target_root / f".detached-trash-{RUN_ID}"
        self.destination: Path | None = None
        self.decoy_stat: FileStat | None = None
        self.decoy_reads = 0

    def rename_new(self, source: Path, target: Path) -> None:
        if ".synctrash" not in target.parts:
            super().rename_new(source, target)
            return
        super().rename_new(source, target)
        self.destination = target
        self.decoy_stat = super().stat_path(target)
        assert self.decoy_stat is not None
        run_root = self.target_root / ".synctrash" / str(RUN_ID)
        run_root.rename(self.detached_root)
        _create_directory_reparse(run_root, self.redirected_root)
        (self.redirected_root / target.name).write_bytes(b"old-version")
        raise _sharing_violation("sharing report after committed trash rename")

    def stat_path(self, path: Path) -> FileStat | None:
        if self.destination is not None and path == self.destination:
            self.decoy_reads += 1
            assert self.decoy_stat is not None
            return self.decoy_stat
        return super().stat_path(path)


@pytest.mark.parametrize(
    ("kind", "hardlinks"),
    (
        pytest.param(OperationKind.TRASH, True, id="trash"),
        pytest.param(OperationKind.UPDATE, True, id="update-hardlink"),
        pytest.param(OperationKind.UPDATE, False, id="update-copy"),
        pytest.param(OperationKind.MOVE_UPDATE, True, id="move-update"),
    ),
)
def test_owned_trash_parent_reparse_swap_during_recorder_flush_is_refused(
    tmp_path: Path,
    kind: OperationKind,
    hardlinks: bool,
) -> None:
    source, target = _roots(tmp_path)
    redirected = tmp_path / "redirected-trash"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)

    old_name = "old.bin" if kind is OperationKind.MOVE_UPDATE else "file.bin"
    new_name = "new.bin" if kind is OperationKind.MOVE_UPDATE else "file.bin"
    old_path = target / old_name
    old_path.write_bytes(b"old-version")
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
        source_path = source / new_name
        source_path.write_bytes(b"new-version")
        source_stat = fs.stat(source, new_name)
        assert source_stat is not None
        operation = _operation(
            1,
            kind,
            source_rel_path=new_name,
            target_rel_path=new_name,
            source_expected=source_stat,
            target_expected=(old_stat if kind is OperationKind.UPDATE else None),
            intended=source_stat,
            prior_target_rel_path=(
                old_name if kind is OperationKind.MOVE_UPDATE else None
            ),
            prior_target_expected=(
                old_stat if kind is OperationKind.MOVE_UPDATE else None
            ),
        )

    recorder = TrashParentSwappingRecorder(target, redirected)
    result, events, _ = _run(
        _xset(_plan(source, target, (operation,), hardlinks=hardlinks)),
        fs=fs,
        recorder=recorder,
    )

    item = _item_outcome(events)
    assert recorder.swapped
    assert recorder.flushes >= 1
    assert recorder.calls == []
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert item.reason == "unsafe-path"
    swapped_root = target / ".synctrash" / str(RUN_ID)
    assert (
        swapped_root.is_junction()
        if os.name == "nt"
        else swapped_root.is_symlink()
    )
    assert old_path.read_bytes() == b"old-version"
    assert not list(redirected.iterdir())

    detached_backup = recorder.detached_root / old_name
    if kind is OperationKind.UPDATE:
        assert detached_backup.read_bytes() == b"old-version"
        assert not list(target.glob("*.synctmp-*"))
    else:
        assert not detached_backup.exists()
    if kind is OperationKind.MOVE_UPDATE:
        assert (target / new_name).read_bytes() == b"new-version"
        assert result.recording is RecordingStatus.DEGRADED
        assert item.detail["publish_state"] == "published"
    else:
        assert result.recording is RecordingStatus.OK
        assert "publish_state" not in item.detail
        if kind is OperationKind.UPDATE:
            assert (target / new_name).read_bytes() == b"old-version"


def test_failed_trash_settlement_rejects_matching_destination_decoy(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    live = target / "file.bin"
    live.write_bytes(b"old-version")
    redirected = tmp_path / "redirected-trash"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)
    fs = TrashCommitThenParentSwapFileSystem(target, redirected)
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

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(failure=BoundedFailurePolicy(retries=0)),
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.outcome is Outcome.FAILED
    assert item.reason == "sharing-violation"
    assert item.detail["mutation_state"] == "unverified"
    assert item.detail["durable_state"] == "trash-state-unverified"
    assert "reparse points" in item.detail["mutation_state_error"]
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert fs.decoy_reads == 0
    assert not live.exists()
    assert (fs.detached_root / "file.bin").read_bytes() == b"old-version"
    assert (redirected / "file.bin").read_bytes() == b"old-version"
    assert recorder.calls == []


class RootBindingCallSpyFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.revalidate_calls: list[Path] = []
        self.resolve_calls: list[tuple[Path, str, bool]] = []

    def revalidate_root(
        self,
        root: Path,
        *args,
        **kwargs,
    ) -> None:
        del args, kwargs
        self.revalidate_calls.append(root)

    def resolve(
        self,
        root: Path,
        relative_path: str,
        *,
        must_exist: bool,
    ) -> Path:
        self.resolve_calls.append((root, relative_path, must_exist))
        return root / relative_path


def test_runtime_root_exact_reviewed_spelling_skips_only_pure_normalization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    authority = RootAuthority(str(tmp_path))
    monkeypatch.setattr(
        executor_runtime, "lexical_absolute_path",
        lambda _path: pytest.fail("exact reviewed root was renormalized"),
    )
    executor_runtime._require_reviewed_runtime_root(tmp_path, authority, role="target")


@pytest.mark.skipif(os.name != "nt", reason="Windows reviewed root variants")
@pytest.mark.parametrize("variant", ["case", "extended", "relative"])
def test_runtime_root_variants_keep_existing_normalization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    variant: str,
) -> None:
    authority = RootAuthority(str(tmp_path))
    root = (
        Path(str(tmp_path).upper()) if variant == "case" else
        Path(executor_module.to_extended_length_path(str(tmp_path))) if variant == "extended"
        else Path(tmp_path.name)
    )
    monkeypatch.chdir(tmp_path.parent)
    calls = []
    original = executor_runtime.lexical_absolute_path
    monkeypatch.setattr(
        executor_runtime, "lexical_absolute_path",
        lambda path: calls.append(path) or original(path),
    )
    executor_runtime._require_reviewed_runtime_root(root, authority, role="source")
    assert calls == [root]


def test_target_root_guard_refuses_mismatched_runtime_root_before_touch(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    xset = _xset(_plan(source, target, ()))
    fs = RootBindingCallSpyFileSystem()

    with pytest.raises(
        UnsafeExecutionPath,
        match="target root does not match reviewed authority",
    ):
        executor_runtime._resolve_target_path(
            fs,
            xset,
            source,
            source / "file.bin",
            must_exist=False,
        )

    assert fs.revalidate_calls == []
    assert fs.resolve_calls == []


@pytest.fixture
def held_target_resolution(tmp_path: Path):
    source, target = _roots(tmp_path)
    volume = root_authority_module.observe_native_volume(target)
    plan = replace(
        _plan(source, target, ()),
        target_volume_id=volume.volume_id,
        target_volume_evidence=volume.evidence,
    )
    xset = _xset(plan)
    scoped = executor_module._InvocationRoot(
        "target", executor_runtime._target_root_authority(xset)
    )
    fs = NativeFileSystem()
    with executor_module._root_invocation_scope(fs, xset, (scoped,), None):
        executor_runtime._revalidate_target_root(fs, xset, target)
        yield fs, xset, source, target, scoped


@pytest.mark.skipif(os.name != "nt", reason="native Windows held target resolution")
@pytest.mark.parametrize("surface", ["resolve-existing", "resolve-optional", "stat"])
def test_runtime_target_resolution_delegates_only_duplicate_held_admission(
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
    surface: str,
) -> None:
    fs, xset, _, target, scoped = held_target_resolution
    assert scoped.held
    parent = target / "nested"
    parent.mkdir()
    leaf = parent / "file.bin"
    leaf.write_bytes(b"retained target")
    assert root_authority_module._WINDOWS is not None
    original_query = root_authority_module._WINDOWS.get_file_information_ex
    queries = []

    def query(handle, kind, output, size):
        queries.append(kind)
        return original_query(handle, kind, output, size)

    monkeypatch.setattr(root_authority_module._WINDOWS, "get_file_information_ex", query)
    if surface != "stat":
        assert executor_runtime._resolve_target_path(
            fs, xset, target, leaf, must_exist=surface == "resolve-existing"
        ) == leaf
        assert queries == [0]
    else:
        observed = executor_runtime._stat_target_path(fs, xset, target, leaf)
        assert observed is not None and observed.size == len(b"retained target")
        assert queries == [0, 0]  # resolution, then independent leaf-volume reuse


@pytest.mark.skipif(os.name != "nt", reason="native Windows held target resolution")
def test_runtime_target_resolution_held_root_skips_duplicate_volume_probe(
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, xset, _, target, scoped = held_target_resolution
    assert scoped.held
    leaf = target / "file.bin"
    leaf.write_bytes(b"native resolver")
    assert root_authority_module._WINDOWS is not None
    assert executor_module._WINDOWS is not None
    walked: list[Path] = []
    original_guard = fs._get_attributes

    def guard(path):
        walked.append(path)
        return original_guard(path)

    monkeypatch.setattr(fs, "_get_attributes", guard)
    monkeypatch.setattr(
        executor_module,
        "_resolved_logical_path",
        lambda *_args, **_kwargs: pytest.fail("held target used physical resolution"),
    )
    original_query = root_authority_module._WINDOWS.get_file_information_ex
    queries = []

    def query(handle, kind, output, size):
        queries.append(kind)
        return original_query(handle, kind, output, size)

    monkeypatch.setattr(root_authority_module._WINDOWS, "get_file_information_ex", query)
    monkeypatch.setattr(
        executor_module._WINDOWS,
        "get_volume_path",
        lambda *_args: pytest.fail("held target repeated volume admission"),
    )
    assert executor_runtime._resolve_target_path(
        fs, xset, target, leaf, must_exist=True
    ) == leaf
    assert queries == [0]
    assert walked == [leaf]
    original_attributes = executor_module._WINDOWS.get_attributes
    native_leaf = executor_module.to_extended_length_path(str(leaf))

    def attributes(path):
        if str(path) == native_leaf:
            return 0x400
        return original_attributes(path)

    monkeypatch.setattr(executor_module._WINDOWS, "get_attributes", attributes)
    with pytest.raises(UnsafeExecutionPath, match="reparse points"):
        executor_runtime._resolve_target_path(
            fs, xset, target, leaf, must_exist=True
        )
    assert queries == [0, 0]
    assert walked == [leaf, leaf]


def test_runtime_target_resolution_unheld_keeps_reviewed_then_chain_admission(
    fallback_root_holds,
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, xset, _, target, scoped = held_target_resolution
    assert not scoped.held
    admissions = []
    original_reviewed = executor_module.admit_root
    original_chain = executor_module.admit_root_chain

    def reviewed(authority, **kwargs):
        admissions.append(("reviewed", authority))
        return original_reviewed(authority, **kwargs)

    def chain(authority, **kwargs):
        admissions.append(("chain", authority))
        return original_chain(authority, **kwargs)

    monkeypatch.setattr(executor_module, "admit_root", reviewed)
    monkeypatch.setattr(executor_module, "admit_root_chain", chain)
    leaf = target / "missing.bin"
    assert executor_runtime._resolve_target_path(
        fs, xset, target, leaf, must_exist=False
    ) == leaf
    assert admissions == [
        ("reviewed", scoped.authority), ("chain", scoped.chain_authority)
    ]


def test_runtime_target_resolution_unheld_keeps_physical_containment(
    fallback_root_holds,
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs, xset, _, target, scoped = held_target_resolution
    assert not scoped.held
    resolutions: list[Path] = []
    original_resolve = executor_module._resolved_logical_path

    def resolve(path, *, strict):
        resolutions.append(Path(path))
        return original_resolve(path, strict=strict)

    monkeypatch.setattr(executor_module, "_resolved_logical_path", resolve)
    leaf = target / "missing.bin"
    assert executor_runtime._resolve_target_path(
        fs, xset, target, leaf, must_exist=False
    ) == leaf
    assert resolutions == [target, leaf]


@pytest.mark.skipif(os.name != "nt", reason="native Windows held target resolution")
def test_runtime_target_resolution_subclass_keeps_reviewed_admission(
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, xset, _, target, _ = held_target_resolution
    resolved = []

    class LexicalFileSystem(NativeFileSystem):
        def resolve(self, root, relative_path, *, must_exist):
            resolved.append(relative_path)
            return root / relative_path

    fs = LexicalFileSystem()
    scoped = executor_module._InvocationRoot(
        "target", executor_runtime._target_root_authority(xset)
    )
    with executor_module._root_invocation_scope(fs, xset, (scoped,), None):
        executor_runtime._revalidate_target_root(fs, xset, target)
        assert scoped.held
        assert root_authority_module._WINDOWS is not None

        def query(handle, kind, output, size):
            info = ctypes.cast(
                output, ctypes.POINTER(root_authority_module._FileBasicInfo)
            ).contents
            info.FileAttributes = 0x10 | 0x400
            return True

        monkeypatch.setattr(root_authority_module._WINDOWS, "get_file_information_ex", query)
        with pytest.raises(UnsafeExecutionPath, match="reparse points"):
            executor_runtime._resolve_target_path(
                fs, xset, target, target / "missing.bin", must_exist=False
            )
        assert resolved == []


@pytest.mark.skipif(os.name != "nt", reason="native Windows held target resolution")
@pytest.mark.parametrize("state", ["reparse", "placeholder", "query-failure"])
def test_runtime_target_resolution_refuses_unsafe_held_root_before_descent(
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
    state: str,
) -> None:
    fs, xset, _, target, scoped = held_target_resolution
    assert scoped.held
    assert root_authority_module._WINDOWS is not None
    queries = []

    def query(handle, kind, output, size):
        queries.append(kind)
        if state == "query-failure":
            ctypes.set_last_error(5)
            return False
        info = ctypes.cast(output, ctypes.POINTER(root_authority_module._FileBasicInfo)).contents
        info.FileAttributes = 0x10 | 0x400 | (0x1000 if state == "placeholder" else 0)
        return True

    monkeypatch.setattr(root_authority_module._WINDOWS, "get_file_information_ex", query)
    monkeypatch.setattr(Path, "lstat", lambda *args, **kwargs: pytest.fail("unsafe root reached descent"))
    expected = PermissionError if state == "query-failure" else UnsafeExecutionPath
    with pytest.raises(expected) as refused:
        executor_runtime._resolve_target_path(
            fs, xset, target, target / "untouched.bin", must_exist=False
        )
    if state == "query-failure":
        assert refused.value.winerror == 5
    else:
        assert "reparse points are not executable" in str(refused.value)
    assert queries == [0]


@pytest.mark.skipif(os.name != "nt", reason="native Windows held target resolution")
@pytest.mark.parametrize("malformed", ["outside", "device", "parent", "root"])
def test_runtime_target_resolution_malformed_refuses_before_filesystem_access(
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
    malformed: str,
) -> None:
    fs, xset, source, target, scoped = held_target_resolution
    assert scoped.held
    path = (
        source / "file.bin" if malformed == "outside" else
        target / "NUL" if malformed == "device" else
        target / ".." / "file.bin" if malformed == "parent" else target
    )
    assert root_authority_module._WINDOWS is not None

    def query(handle, kind, output, size):
        pytest.fail("malformed path reached held-root attribute observation")

    monkeypatch.setattr(root_authority_module._WINDOWS, "get_file_information_ex", query)
    expected = ValueError if malformed == "outside" else PathValidationError
    with pytest.raises(expected):
        executor_runtime._resolve_target_path(fs, xset, target, path, must_exist=False)


@pytest.mark.skipif(os.name != "nt", reason="native Windows held target resolution")
@pytest.mark.parametrize("difference", ["root", "anchor", "volume", "inactive", "owner"])
def test_runtime_target_resolution_requires_exact_active_reviewed_authority(
    held_target_resolution,
    monkeypatch: pytest.MonkeyPatch,
    difference: str,
) -> None:
    fs, xset, source, target, scoped = held_target_resolution
    assert scoped.held
    authority = scoped.require_authority()
    root = target
    if difference == "root":
        root = source
    elif difference == "anchor":
        authority = replace(authority, reviewed_anchor=str(target.parent))
    elif difference == "volume":
        authority = replace(authority, expected_volume_id=VolumeId("OTHER", "NTFS"))
    else:
        invocation = executor_module._ROOT_INVOCATION.get()
        assert invocation is not None
        monkeypatch.setattr(invocation, "active" if difference == "inactive" else "native_owner",
                            False if difference == "inactive" else object())
    assert not executor_module._can_delegate_held_resolution(fs, root, authority)


def test_source_root_guard_refuses_mismatched_runtime_root_before_touch(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    xset = _xset(_plan(source, target, ()))
    fs = RootBindingCallSpyFileSystem()

    with pytest.raises(
        UnsafeExecutionPath,
        match="source root does not match reviewed authority",
    ):
        executor_runtime._revalidate_source_root(fs, xset, target)

    assert fs.revalidate_calls == []
    assert fs.resolve_calls == []


class ReviewedBindingSwapFileSystem(NativeFileSystem):
    def __init__(self, target_root: Path, *, swap_during_resolve: bool) -> None:
        self.target_root = target_root
        self.swap_during_resolve = swap_during_resolve
        self.swapped = False
        self.root_refusals = 0
        self.rename_calls = 0
        self.remove_calls = 0
        self.mkdir_calls = 0

    def resolve(
        self,
        root: Path,
        relative_path: str,
        *,
        must_exist: bool,
    ) -> Path:
        resolved = super().resolve(
            root,
            relative_path,
            must_exist=must_exist,
        )
        if self.swap_during_resolve and root == self.target_root:
            self.swapped = True
        return resolved

    def rename_new(self, source: Path, target: Path) -> None:
        self.rename_calls += 1
        super().rename_new(source, target)

    def remove_file(self, path: Path) -> None:
        self.remove_calls += 1
        super().remove_file(path)

    def remove_directory(self, path: Path) -> None:
        self.remove_calls += 1
        super().remove_directory(path)

    def mkdir_new(self, path: Path) -> None:
        self.mkdir_calls += 1
        super().mkdir_new(path)


class ReviewedBindingSwapRecorder(FakeRecorder):
    def __init__(self, fs: ReviewedBindingSwapFileSystem) -> None:
        super().__init__()
        self.fs = fs

    def flush(self) -> None:
        super().flush()
        self.fs.swapped = True


class ReviewedSourceSwapFileSystem(NativeFileSystem):
    def __init__(
        self,
        source_root: Path,
        *,
        swap_after_source_resolve: bool = False,
    ) -> None:
        self.source_root = source_root
        self.swap_after_source_resolve = swap_after_source_resolve
        self.swapped = False
        self.matching_source_stat: FileStat | None = None
        self.reviewed_refusals = 0
        self.foreign_stat_reads = 0
        self.foreign_source_opens = 0
        self.source_opens = 0
        self.target_mutations = 0

    def revalidate_root(
        self,
        root: Path,
        *,
        trusted_anchor: Path | None = None,
        expected_volume=None,
    ) -> None:
        if (
            self.swapped
            and root == self.source_root
            and trusted_anchor is not None
            and expected_volume is not None
        ):
            self.reviewed_refusals += 1
            raise UnsafeExecutionPath(
                "reviewed source anchor or volume changed"
            )
        super().revalidate_root(
            root,
            trusted_anchor=trusted_anchor,
            expected_volume=expected_volume,
        )

    def stat(self, root: Path, relative_path: str) -> FileStat | None:
        if self.swapped and root == self.source_root:
            self.foreign_stat_reads += 1
            return self.matching_source_stat
        return super().stat(root, relative_path)

    def resolve(
        self,
        root: Path,
        relative_path: str,
        *,
        must_exist: bool,
    ) -> Path:
        resolved = super().resolve(
            root,
            relative_path,
            must_exist=must_exist,
        )
        if self.swap_after_source_resolve and root == self.source_root:
            self.swapped = True
        return resolved

    def open_source(self, path: Path):
        self.source_opens += 1
        if self.swapped:
            self.foreign_source_opens += 1
        return super().open_source(path)

    def publish_new(self, temp: Path, target: Path) -> None:
        self.target_mutations += 1
        super().publish_new(temp, target)

    def replace(self, temp: Path, target: Path) -> None:
        self.target_mutations += 1
        super().replace(temp, target)

    def rename_new(self, source: Path, target: Path) -> None:
        self.target_mutations += 1
        super().rename_new(source, target)


class ReviewedSourceSwapRecorder(FakeRecorder):
    def __init__(self, fs: ReviewedSourceSwapFileSystem) -> None:
        super().__init__()
        self.fs = fs

    def flush(self) -> None:
        super().flush()
        self.fs.swapped = True


def _identity_weak_operation(operation: PlanOperation) -> PlanOperation:
    assert operation.source_expected is not None
    intended = operation.intended
    return replace(
        operation,
        source_expected=replace(
            operation.source_expected,
            file_identity=None,
        ),
        intended=(
            None
            if intended is None
            else replace(intended, file_identity=None)
        ),
    )


def test_copy_refuses_reviewed_source_swap_before_open(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"matching-foreign-bytes")
    fs = ReviewedSourceSwapFileSystem(
        source,
        swap_after_source_resolve=True,
    )
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _identity_weak_operation(
        _operation(
            1,
            OperationKind.COPY,
            source_rel_path="file.bin",
            target_rel_path="file.bin",
            source_expected=source_stat,
            target_expected=None,
            intended=source_stat,
        )
    )
    fs.matching_source_stat = operation.source_expected
    plan = _with_reviewed_source_binding(
        replace(
            _plan(source, target, (operation,)),
            source_profile=replace(
                _profile(),
                stable_file_identity=False,
            ),
        ),
        source,
    )

    result, events, recorder = _run(_xset(plan), fs=fs)

    item = _item_outcome(events)
    assert fs.swapped and fs.reviewed_refusals >= 1
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert fs.source_opens == 0
    assert fs.foreign_source_opens == 0
    assert fs.foreign_stat_reads == 0
    assert fs.target_mutations == 0
    assert recorder.calls == []
    assert not (target / "file.bin").exists()


@pytest.mark.parametrize(
    "kind",
    (OperationKind.UPDATE, OperationKind.MOVE),
    ids=("update", "move"),
)
def test_source_swap_during_recorder_barrier_cannot_authorize_mutation(
    tmp_path: Path,
    kind: OperationKind,
) -> None:
    source, target = _roots(tmp_path)
    fs = ReviewedSourceSwapFileSystem(source)
    if kind is OperationKind.UPDATE:
        (source / "file.bin").write_bytes(b"new-version")
        (target / "file.bin").write_bytes(b"old-version")
        source_stat = fs.stat(source, "file.bin")
        target_stat = fs.stat(target, "file.bin")
        assert source_stat is not None and target_stat is not None
        operation = _operation(
            1,
            kind,
            source_rel_path="file.bin",
            target_rel_path="file.bin",
            source_expected=source_stat,
            target_expected=target_stat,
            intended=source_stat,
        )
    else:
        operation = _nonbyte_mutation_operation(source, target, fs, kind)
    operation = _identity_weak_operation(operation)
    fs.matching_source_stat = operation.source_expected
    plan = _with_reviewed_source_binding(
        replace(
            _plan(
                source,
                target,
                (operation,),
                trash_on_update=False,
            ),
            source_profile=replace(
                _profile(),
                stable_file_identity=False,
            ),
        ),
        source,
    )
    recorder = ReviewedSourceSwapRecorder(fs)

    result, events, _ = _run(
        _xset(plan),
        fs=fs,
        recorder=recorder,
    )

    item = _item_outcome(events)
    assert fs.swapped and fs.reviewed_refusals >= 1
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert fs.foreign_source_opens == 0
    assert fs.foreign_stat_reads == 0
    assert fs.target_mutations == 0
    assert recorder.calls == []
    if kind is OperationKind.UPDATE:
        assert fs.source_opens == 1
        assert (target / "file.bin").read_bytes() == b"old-version"
    else:
        assert fs.source_opens == 0
        assert (target / "old.bin").read_bytes() == b"reviewed"
        assert not (target / "new.bin").exists()


@pytest.mark.parametrize(
    "kind",
    (
        OperationKind.MOVE,
        OperationKind.RECASE,
        OperationKind.DELETE,
        OperationKind.MKDIR,
    ),
    ids=("move", "recase", "delete", "mkdir"),
)
@pytest.mark.skipif(os.name != "nt", reason="native Windows held target mutation")
def test_nonbyte_mutations_refuse_target_held_attribute_swap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: OperationKind,
) -> None:
    source, target = _roots(tmp_path)
    fs = ReviewedBindingSwapFileSystem(
        target,
        swap_during_resolve=kind is OperationKind.MKDIR,
    )
    operation = _nonbyte_mutation_operation(source, target, fs, kind)
    plan = _with_reviewed_target_binding(
        _plan(source, target, (operation,)),
        target,
    )
    recorder = ReviewedBindingSwapRecorder(fs)
    assert root_authority_module._WINDOWS is not None
    original_query = root_authority_module._WINDOWS.get_file_information_ex

    def query(handle, info_class, output, size):
        invocation = executor_module._ROOT_INVOCATION.get()
        target_state = None if invocation is None else next(
            state for state in invocation.roots if state.role == "target"
        )
        if (
            fs.swapped and target_state is not None
            and target_state.hold is not None
            and target_state.hold._handle == handle
        ):
            fs.root_refusals += 1
            info = ctypes.cast(
                output, ctypes.POINTER(root_authority_module._FileBasicInfo)
            ).contents
            info.FileAttributes = 0x10 | 0x400
            return True
        return original_query(handle, info_class, output, size)

    monkeypatch.setattr(root_authority_module._WINDOWS, "get_file_information_ex", query)
    native_target = executor_module.to_extended_length_path(str(target))
    original_lstat = Path.lstat

    def lstat(path, *args, **kwargs):
        if fs.swapped and str(path) == native_target:
            fs.root_refusals += 1
            return SimpleNamespace(
                st_mode=stat_module.S_IFLNK, st_file_attributes=0
            )
        return original_lstat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "lstat", lstat)

    result, events, _ = _run(
        _xset(plan),
        fs=fs,
        recorder=recorder,
    )

    item = _item_outcome(events)
    assert fs.swapped
    assert fs.root_refusals >= 1
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert fs.rename_calls == 0
    assert fs.remove_calls == 0
    assert fs.mkdir_calls == 0
    assert recorder.calls == []
    assert "mutation_state" not in item.detail
    assert "durable_state" not in item.detail
    assert result.recording is RecordingStatus.OK
    if kind is OperationKind.MOVE:
        assert (target / "old.bin").read_bytes() == b"reviewed"
        assert not (target / "new.bin").exists()
    elif kind is OperationKind.RECASE:
        assert [path.name for path in target.iterdir()] == ["keep.txt"]
    elif kind is OperationKind.DELETE:
        assert (target / "old.bin").read_bytes() == b"reviewed"
    else:
        assert not (target / "folder").exists()


class ExternalSwapAfterBackupFileSystem(NativeFileSystem):
    def hardlink(self, source: Path, target: Path) -> None:
        super().hardlink(source, target)
        source.unlink()
        source.write_bytes(b"external-swap")


def test_update_external_swap_after_backup_is_rejected_without_overwrite(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"planned-new")
    (target / "file.bin").write_bytes(b"planned-old")
    fs = ExternalSwapAfterBackupFileSystem()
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

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "target-drift"
    assert (target / "file.bin").read_bytes() == b"external-swap"
    assert (target / ".synctrash" / str(RUN_ID) / "file.bin").read_bytes() == b"planned-old"
    assert recorder.calls == []


@pytest.mark.skipif(os.name != "nt", reason="native Windows root hold")
def test_execute_held_root_blocks_swap_and_completes_original_copy(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    source_file = source / "file.bin"
    source_file.write_bytes(b"reviewed")
    fs = NativeFileSystem()
    intended = fs.stat(source, source_file.name)
    assert intended is not None
    operation = _operation(
        1, OperationKind.COPY, source_rel_path=source_file.name,
        target_rel_path=source_file.name, source_expected=intended,
        target_expected=None, intended=intended,
    )
    attempted = []
    invocations = []

    def swap_after_copy() -> None:
        invocations.append(executor_module._ROOT_INVOCATION.get())
        for root in (source, target):
            with pytest.raises(OSError) as refused:
                root.rename(root.with_name(root.name + "-detached"))
            assert refused.value.winerror == 32
            attempted.append(root)

    events = []
    diagnostics = []
    source_volume = fs._observe_root_volume(str(source))
    target_volume = fs._observe_root_volume(str(target))
    plan = replace(
        _plan(source, target, (operation,)),
        source_volume_id=source_volume.volume_id,
        target_volume_id=target_volume.volume_id,
        source_volume_evidence=source_volume.evidence,
        target_volume_evidence=target_volume.evidence,
    )
    result = execute(
        _xset(plan),
        RunContext(events.append, lambda: None), FakeRecorder(),
        _policies(copy_backend=RootSwapAfterCopyBackend(swap_after_copy)), fs,
        root_diagnostics=diagnostics,
    )
    assert result.status is SessionState.COMPLETED
    assert _item_outcome(events).outcome is Outcome.SUCCEEDED
    assert attempted == [source, target]
    assert (target / source_file.name).read_bytes() == b"reviewed"
    assert {item.role for item in diagnostics} == {"source", "target"}
    assert all(item.held and item.fallback_reason is None for item in diagnostics)
    assert len(invocations) == 1 and not invocations[0].active
    assert all(root.native_prefix is None for root in invocations[0].roots)
    for root in (source, target):
        root.rename(root.with_name(root.name + "-released"))


@pytest.mark.skipif(os.name != "nt", reason="native Windows root hold")
@pytest.mark.parametrize("boundary", ("checkpoint", "initial-emit"))
@pytest.mark.parametrize("exception", (PauseRequested, Canceled, RuntimeError))
def test_execute_releases_entry_holds_on_pause_cancel_and_exception(
    tmp_path: Path,
    boundary: str,
    exception: type[Exception],
) -> None:
    source, target = _roots(tmp_path)
    operation = _operation(
        1, OperationKind.NOOP, source_rel_path=None, target_rel_path="unused.bin",
        source_expected=None, target_expected=None, intended=None,
    )
    xset = _xset(_plan(source, target, (operation,)))
    attempts = []
    invocations = []

    def fail_at_boundary() -> None:
        invocation = executor_module._ROOT_INVOCATION.get()
        invocations.append(invocation)
        executor_module._win32_path(source)
        executor_module._win32_path(source / "unused.bin")
        assert invocation.active
        assert all(root.native_prefix is None for root in invocation.roots)
        for root in (source, target):
            with pytest.raises(OSError) as refused:
                root.rename(root.with_name(root.name + "-blocked"))
            assert refused.value.winerror == 32
            attempts.append(root)
        raise exception()

    def emit(_event) -> None:
        if boundary == "initial-emit":
            fail_at_boundary()

    def checkpoint() -> None:
        if boundary == "checkpoint":
            fail_at_boundary()

    fs = NativeFileSystem()
    with pytest.raises(exception):
        execute(xset, RunContext(emit, checkpoint), FakeRecorder(), _policies(), fs)
    assert attempts == [source, target]
    assert executor_module._ROOT_INVOCATION.get() is None
    assert len(invocations) == 1 and not invocations[0].active
    assert all(root.native_prefix is None for root in invocations[0].roots)
    for root in (source, target):
        renamed = root.rename(root.with_name(root.name + "-released"))
        renamed.rename(root)
    # Resume/new call on the same adapter reacquires fresh entry holds.
    _run(xset, fs=fs)
    for root in (source, target):
        root.rename(root.with_name(root.name + "-after-resume"))
