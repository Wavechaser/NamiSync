from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

import pytest
from xxhash import xxh3_128

import namisync.modules.executor.runtime as executor_runtime
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.events import ItemOutcome
from namisync.core.execution import (
    ExecutionReason,
    ItemRecordingReason,
    RecordedCopyIdentity,
)
from namisync.core.models import FileStat
from namisync.core.planning import OperationKind
from namisync.core.session import Canceled, PauseRequested, RunContext, SessionState
from namisync.modules.executor import NativeCopyBackend, NativeFileSystem, execute

from _executor_fixtures import (
    RUN_ID,
    FakeRecorder,
    _ControlLatch,
    _create_directory_reparse,
    _item_outcome,
    _operation,
    _plan,
    _policies,
    _recorder_names,
    _require_directory_reparse,
    _reviewed_byte_operation,
    _roots,
    _run,
    _sharing_violation,
    _xset,
)
from tests.executor._settlement_fixtures import (
    RefusingFlushRecorder,
    ReplaceSharingAlwaysFileSystem,
    _replace_published_target,
)


class ReplaceSharingOnceFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0

    def replace(self, temp: Path, target: Path) -> None:
        self.attempts += 1
        if self.attempts == 1:
            raise _sharing_violation("sharing violation during replace")
        super().replace(temp, target)


@pytest.mark.parametrize("hardlinks", [True, False])
def test_update_retries_replace_without_restarting_after_backup(
    tmp_path: Path, hardlinks: bool
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = ReplaceSharingOnceFileSystem()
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

    result, _, recorder = _run(
        _xset(_plan(source, target, (operation,), hardlinks=hardlinks)), fs=fs
    )

    assert result.status is SessionState.COMPLETED
    assert fs.attempts == 2
    assert (target / "file.bin").read_bytes() == b"new-version"
    assert (target / ".synctrash" / str(RUN_ID) / "file.bin").read_bytes() == b"old-version"
    assert _recorder_names(recorder) == ["updated"]


class ReplaceSharingAfterCommitFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0

    def replace(self, temp: Path, target: Path) -> None:
        self.attempts += 1
        super().replace(temp, target)
        raise _sharing_violation("sharing report after committed replace")


class ReplaceCapacityAfterCommitFileSystem(NativeFileSystem):
    def replace(self, temp: Path, target: Path) -> None:
        super().replace(temp, target)
        error = OSError("disk full after committed replace")
        error.winerror = 112  # type: ignore[attr-defined]
        raise error


def test_update_retry_recognizes_replace_that_committed_before_error(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = ReplaceSharingAfterCommitFileSystem()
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

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.COMPLETED
    assert fs.attempts == 1
    assert (target / "file.bin").read_bytes() == b"new-version"
    assert (target / ".synctrash" / str(RUN_ID) / "file.bin").read_bytes() == b"old-version"
    assert _recorder_names(recorder) == ["updated"]


def test_capacity_after_committed_replace_settles_effect_then_stops_later_work(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "current.bin").write_bytes(b"new-version")
    (target / "current.bin").write_bytes(b"old-version")
    (source / "later.bin").write_bytes(b"later")
    fs = ReplaceCapacityAfterCommitFileSystem()
    current_source = fs.stat(source, "current.bin")
    current_target = fs.stat(target, "current.bin")
    later_source = fs.stat(source, "later.bin")
    assert current_source is not None and current_target is not None
    assert later_source is not None
    current = _operation(
        1,
        OperationKind.UPDATE,
        source_rel_path="current.bin",
        target_rel_path="current.bin",
        source_expected=current_source,
        target_expected=current_target,
        intended=current_source,
    )
    later = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="later.bin",
        target_rel_path="later.bin",
        source_expected=later_source,
        target_expected=None,
        intended=later_source,
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (current, later))),
        fs=fs,
    )

    items = [event for event in events if isinstance(event, ItemOutcome)]
    assert result.status is SessionState.FAILED
    assert [item.outcome for item in items] == [Outcome.FAILED, Outcome.CANCELED]
    assert items[0].reason == "disk-capacity"
    assert items[0].recording is RecordingStatus.DEGRADED
    assert items[0].recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert items[0].detail["publish_state"] == "published"
    assert items[1].reason == "policy-stop"
    assert (target / "current.bin").read_bytes() == b"new-version"
    assert not (target / "later.bin").exists()
    assert recorder.calls == []


@pytest.mark.parametrize("published", [False, True])
def test_retained_update_retry_preserves_recording_cause(
    tmp_path: Path, published: bool
) -> None:
    source, target = _roots(tmp_path)
    fs = (
        ReplaceSharingAfterCommitFileSystem()
        if published else ReplaceSharingOnceFileSystem()
    )
    operation, live = _reviewed_byte_operation(
        OperationKind.UPDATE, source, target, fs
    )
    xset = _xset(_plan(source, target, (operation,)))
    recorder = RefusingFlushRecorder(2)

    result, events, _ = _run(xset, fs=fs, recorder=recorder)

    item = _item_outcome(events)
    expected_reason = (
        ItemRecordingReason.UNRECORDED_MUTATION
        if published else ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
    )
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert item.reason == ExecutionReason.RECORDER_FAILED.value
    assert item.detail["publish_state"] == (
        "published" if published else "not-published"
    )
    assert item.detail["durable_state"] == (
        "target-published-with-backup" if published else "backup-retained"
    )
    assert result.recording is item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is expected_reason
    assert item.recording_detail == (
        "published filesystem mutation failed before ledger settlement"
        if published else "RuntimeError: flush 2 refused"
    )
    assert xset.recording_reasons == {operation.op_id: expected_reason}
    assert xset.recording_issues == ()
    assert xset.published_evidence == {}
    assert recorder.flushes == 3
    assert recorder.calls == []
    assert fs.attempts == 1
    backup = target / ".synctrash" / str(RUN_ID) / "file.bin"
    assert backup.read_bytes() == b"old-version"
    assert live.read_bytes() == (b"new-version" if published else b"old-version")
    if not published:
        assert item.detail["backup_state"] == "retained"
        assert os.path.samefile(live, backup)
    assert not list(target.glob("*.synctmp-*"))


class BackupSharingAfterCommitFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0

    def copy_backup(
        self,
        source,
        temp,
        target,
        source_expected,
        checkpoint,
        validate_destination,
    ) -> None:
        self.attempts += 1
        super().copy_backup(
            source,
            temp,
            target,
            source_expected,
            checkpoint,
            validate_destination,
        )
        raise _sharing_violation("sharing report after committed backup")


def test_update_retry_recognizes_committed_copy_backup(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = BackupSharingAfterCommitFileSystem()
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

    result, _, recorder = _run(
        _xset(_plan(source, target, (operation,), hardlinks=False)), fs=fs
    )

    assert result.status is SessionState.COMPLETED
    assert fs.attempts == 1
    assert (target / "file.bin").read_bytes() == b"new-version"
    assert (target / ".synctrash" / str(RUN_ID) / "file.bin").read_bytes() == b"old-version"
    assert _recorder_names(recorder) == ["updated"]


class CopyBackupMetadataSharingOnceFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.backup_metadata_attempts = 0
        self.replace_metadata_attempts: list[int] = []

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        if ".synctrash" in path.parts:
            self.backup_metadata_attempts += 1
            if self.backup_metadata_attempts == 1:
                observed = self.stat_path(path)
                assert observed is not None
                damaged_mtime = observed.mtime_ns + 10_000_000_000
                os.utime(path, ns=(damaged_mtime, damaged_mtime))
                raise _sharing_violation(
                    "sharing violation before backup metadata repair"
                )
        return super().ensure_published_metadata(path, *args, **kwargs)

    def replace(self, temp: Path, target: Path) -> None:
        self.replace_metadata_attempts.append(self.backup_metadata_attempts)
        super().replace(temp, target)


def test_copied_backup_metadata_repair_resumes_before_update_replace(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = CopyBackupMetadataSharingOnceFileSystem()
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

    result, _, recorder = _run(
        _xset(_plan(source, target, (operation,), hardlinks=False)),
        fs=fs,
    )

    trash = target / ".synctrash" / str(RUN_ID) / "file.bin"
    repaired = fs.stat_path(trash)
    assert result.status is SessionState.COMPLETED
    assert fs.backup_metadata_attempts == 2
    assert fs.replace_metadata_attempts == [2]
    assert repaired is not None
    assert repaired.mtime_ns == target_stat.mtime_ns
    assert trash.read_bytes() == b"old-version"
    assert (target / "file.bin").read_bytes() == b"new-version"
    assert _recorder_names(recorder) == ["updated"]


class CopyBackupMetadataSharingAlwaysFileSystem(
    CopyBackupMetadataSharingOnceFileSystem
):
    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        if ".synctrash" in path.parts:
            self.backup_metadata_attempts += 1
            raise _sharing_violation(
                "persistent backup metadata sharing violation"
            )
        return NativeFileSystem.ensure_published_metadata(
            self,
            path,
            *args,
            **kwargs,
        )


def test_persistent_copied_backup_metadata_failure_prevents_update_replace(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = CopyBackupMetadataSharingAlwaysFileSystem()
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

    result, _, recorder = _run(
        _xset(_plan(source, target, (operation,), hardlinks=False)),
        fs=fs,
    )

    assert result.status is SessionState.FAILED
    assert fs.backup_metadata_attempts == 3
    assert fs.replace_metadata_attempts == []
    assert (target / "file.bin").read_bytes() == b"old-version"
    assert recorder.calls == []


def test_resumed_update_rejects_target_drift_before_backup_metadata_repair(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = CopyBackupMetadataSharingOnceFileSystem()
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
    published_target = target / "file.bin"

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,), hardlinks=False)),
        fs=fs,
        policies=_policies(
            sleep=lambda _delay: _replace_published_target(
                published_target,
                fs,
            )
        ),
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "target-drift"
    assert fs.backup_metadata_attempts == 1
    assert recorder.calls == []
    assert published_target.read_bytes() == b"bad-version"


class CopyBackupStatSharingOnceFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.backup_created = False
        self.backup_stat_failed = False
        self.backup_copy_attempts = 0

    def copy_backup(
        self,
        source,
        temp,
        target,
        source_expected,
        checkpoint,
        validate_destination,
    ) -> None:
        self.backup_copy_attempts += 1
        super().copy_backup(
            source,
            temp,
            target,
            source_expected,
            checkpoint,
            validate_destination,
        )
        self.backup_created = True

    def stat_path(self, path: Path) -> FileStat | None:
        if (
            self.backup_created
            and not self.backup_stat_failed
            and ".synctrash" in path.parts
        ):
            self.backup_stat_failed = True
            raise _sharing_violation(
                "sharing violation observing published backup"
            )
        return super().stat_path(path)


def test_update_retry_retains_continuation_when_backup_stat_temporarily_fails(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = CopyBackupStatSharingOnceFileSystem()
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

    result, _, recorder = _run(
        _xset(_plan(source, target, (operation,), hardlinks=False)),
        fs=fs,
    )

    trash = target / ".synctrash" / str(RUN_ID) / "file.bin"
    assert result.status is SessionState.COMPLETED
    assert fs.backup_copy_attempts == 1
    assert fs.backup_stat_failed
    assert trash.read_bytes() == b"old-version"
    assert (target / "file.bin").read_bytes() == b"new-version"
    assert _recorder_names(recorder) == ["updated"]


def test_persistent_update_sharing_exhausts_policy_without_false_drift(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = ReplaceSharingAlwaysFileSystem()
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
        _xset(_plan(source, target, (operation,))), fs=fs
    )

    outcome = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert fs.attempts == 3
    assert outcome.reason == "sharing-violation"
    assert (target / "file.bin").read_bytes() == b"old-version"
    assert recorder.calls == []


def test_pause_during_update_retry_settles_then_resumes_without_trash_collision(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = ReplaceSharingOnceFileSystem()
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
    xset = _xset(_plan(source, target, (operation,)))
    control = _ControlLatch(PauseRequested)

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(lambda _: None, control.checkpoint),
            FakeRecorder(),
            _policies(sleep=control.arm),
            fs,
        )

    trash = target / ".synctrash" / str(RUN_ID) / "file.bin"
    assert fs.attempts == 2
    assert xset.status == {operation.op_id: Outcome.SUCCEEDED}
    assert set(xset.published_evidence) == {operation.op_id}
    assert (target / "file.bin").read_bytes() == b"new-version"
    assert trash.read_bytes() == b"old-version"

    resumed, _, _ = _run(xset, fs=fs)
    assert resumed.status is SessionState.COMPLETED


@pytest.mark.parametrize(
    ("fs_factory", "expected_outcome", "expected_state"),
    [
        pytest.param(
            ReplaceSharingAlwaysFileSystem,
            Outcome.CANCELED,
            "backup-retained",
            id="before-publish",
        ),
        pytest.param(
            ReplaceSharingAfterCommitFileSystem,
            Outcome.FAILED,
            "target-published-with-backup",
            id="after-publish",
        ),
    ],
)
def test_cancel_during_update_retry_reports_owned_durable_state(
    tmp_path: Path,
    fs_factory: Callable[[], NativeFileSystem],
    expected_outcome: Outcome,
    expected_state: str,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = fs_factory()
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
    xset = _xset(_plan(source, target, (operation,)))
    control = _ControlLatch(Canceled)
    events: list[object] = []

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, control.checkpoint),
            FakeRecorder(),
            _policies(sleep=control.arm),
            fs,
        )

    item = _item_outcome(events)
    trash = target / ".synctrash" / str(RUN_ID) / "file.bin"
    assert item.outcome is expected_outcome
    assert item.detail["durable_state"] == expected_state
    assert item.detail["backup_state"] == "retained"
    assert item.detail["backup_path"] == (
        f".synctrash\\{RUN_ID}\\file.bin"
    )
    assert trash.read_bytes() == b"old-version"
    assert not list(target.glob("*.synctmp-*"))
    assert xset.published_evidence == {}
    if expected_outcome is Outcome.CANCELED:
        assert item.reason == "canceled"
        assert xset.recording is RecordingStatus.OK
        assert (target / "file.bin").read_bytes() == b"old-version"
    else:
        assert item.reason == "canceled-after-publish"
        assert xset.recording is RecordingStatus.DEGRADED
        assert item.recording is RecordingStatus.DEGRADED
        assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
        assert (target / "file.bin").read_bytes() == b"new-version"


def test_cancel_during_update_retry_does_not_claim_replaced_backup(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = ReplaceSharingAlwaysFileSystem()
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
    xset = _xset(_plan(source, target, (operation,), hardlinks=False))
    trash = target / ".synctrash" / str(RUN_ID) / "file.bin"
    cancel_requested = False
    events: list[object] = []

    def sleep(_delay: float) -> None:
        nonlocal cancel_requested
        retained = fs.stat_path(trash)
        assert retained is not None
        replacement = trash.with_name("replacement.bin")
        replacement.write_bytes(b"bad-version")
        os.utime(
            replacement,
            ns=(retained.mtime_ns, retained.mtime_ns),
        )
        os.replace(replacement, trash)
        cancel_requested = True

    def checkpoint() -> None:
        if cancel_requested:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            FakeRecorder(),
            _policies(sleep=sleep),
            fs,
        )

    item = _item_outcome(events)
    assert item.outcome is Outcome.CANCELED
    assert item.reason == "canceled"
    assert item.detail["backup_state"] == "changed"
    assert item.detail["backup_path"] == (
        f".synctrash\\{RUN_ID}\\file.bin"
    )
    assert item.detail["durable_state"] == "target-not-published"
    assert trash.read_bytes() == b"bad-version"
    assert (target / "file.bin").read_bytes() == b"old-version"


def test_cancel_after_failed_update_replace_does_not_claim_foreign_write(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = ReplaceSharingOnceFileSystem()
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
    xset = _xset(_plan(source, target, (operation,), hardlinks=False))
    cancel_requested = False
    events: list[object] = []

    def sleep(_delay: float) -> None:
        nonlocal cancel_requested
        (target / "file.bin").write_bytes(b"foreign-write")
        cancel_requested = True

    def checkpoint() -> None:
        if cancel_requested:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            FakeRecorder(),
            _policies(sleep=sleep),
            fs,
        )

    item = _item_outcome(events)
    trash = target / ".synctrash" / str(RUN_ID) / "file.bin"
    assert item.outcome is Outcome.CANCELED
    assert item.reason == "canceled"
    assert item.detail["publish_state"] == "not-published"
    assert item.detail["target_state"] == "changed-before-publish"
    assert item.detail["durable_state"] == "backup-retained"
    assert xset.recording is RecordingStatus.OK
    assert xset.published_evidence == {}
    assert fs.attempts == 1
    assert (target / "file.bin").read_bytes() == b"foreign-write"
    assert trash.read_bytes() == b"old-version"
    assert not list(target.glob("*.synctmp-*"))


def test_cancel_update_settlement_rejects_matching_backup_decoy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    source_path = source / "file.bin"
    live = target / "file.bin"
    source_path.write_bytes(b"new-version")
    live.write_bytes(b"old-version")
    redirected = tmp_path / "redirected-trash"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)
    fs = ReplaceSharingAlwaysFileSystem()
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
    xset = _xset(_plan(source, target, (operation,)))
    trash = target / ".synctrash" / str(RUN_ID) / "file.bin"
    run_root = trash.parent
    detached = target / f".detached-trash-{RUN_ID}"
    real_stat_path = fs.stat_path
    decoy_stat: FileStat | None = None
    decoy_reads = 0
    swapped = False
    cancel_requested = False
    events: list[object] = []

    def matching_decoy_stat(path: Path) -> FileStat | None:
        nonlocal decoy_reads
        if swapped and path == trash:
            decoy_reads += 1
            assert decoy_stat is not None
            return decoy_stat
        return real_stat_path(path)

    monkeypatch.setattr(fs, "stat_path", matching_decoy_stat)

    def swap_before_cancel(_delay: float) -> None:
        nonlocal cancel_requested, decoy_stat, swapped
        decoy_stat = real_stat_path(trash)
        assert decoy_stat is not None
        run_root.rename(detached)
        _create_directory_reparse(run_root, redirected)
        (redirected / "file.bin").write_bytes(b"old-version")
        swapped = True
        cancel_requested = True

    def checkpoint() -> None:
        if cancel_requested:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            FakeRecorder(),
            _policies(sleep=swap_before_cancel),
            fs,
        )

    item = _item_outcome(events)
    assert swapped
    assert decoy_reads == 0
    assert item.outcome is Outcome.CANCELED
    assert item.reason == "canceled"
    assert item.detail["backup_state"] == "unverified"
    assert "reparse points" in item.detail["backup_state_error"]
    assert item.detail["durable_state"] == "target-not-published"
    assert live.read_bytes() == b"old-version"
    assert (detached / "file.bin").read_bytes() == b"old-version"
    assert (redirected / "file.bin").read_bytes() == b"old-version"
    assert xset.recording is RecordingStatus.OK
    assert xset.published_evidence == {}


class MoveUpdateStageFaultStream:
    def __init__(
        self,
        stream,
        stage: str,
        fault: Callable[[str], None],
    ) -> None:
        self.stream = stream
        self.stage = stage
        self.fault = fault
        self.reads = 0
        self.writes = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()

    def read(self, size: int) -> bytes:
        self.reads += 1
        if self.stage == "read" and self.reads == 2:
            self.fault("read")
        return self.stream.read(size)

    def write(self, data) -> int:
        self.writes += 1
        if self.stage == "write" and self.writes == 2:
            self.fault("write")
        return self.stream.write(data)

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


class MoveUpdateStageFaultHasher:
    def __init__(self, fault: Callable[[str], None]) -> None:
        self.inner = xxh3_128()
        self.fault = fault
        self.updates = 0

    def update(self, data: bytes) -> None:
        self.updates += 1
        if self.updates == 2:
            self.fault("hash")
        self.inner.update(data)

    def digest(self) -> bytes:
        return self.inner.digest()


class MoveUpdateStageFaultFileSystem(NativeFileSystem):
    def __init__(
        self,
        stage: str,
        fault: Callable[[str], None],
    ) -> None:
        self.stage = stage
        self.fault = fault
        self.temp_paths: list[Path] = []

    def open_source(self, path: Path):
        stream = super().open_source(path)
        if self.stage == "read":
            return MoveUpdateStageFaultStream(stream, self.stage, self.fault)
        return stream

    def create_temp(self, path: Path, *, allocation_size: int | None):
        stream = super().create_temp(path, allocation_size=allocation_size)
        self.temp_paths.append(path)
        if self.stage == "prepare":
            stream.close()
            self.fault("prepare")
        if self.stage == "write":
            return MoveUpdateStageFaultStream(stream, self.stage, self.fault)
        return stream

    def finalize_temp(self, path: Path, *args, **kwargs) -> FileStat:
        result = super().finalize_temp(path, *args, **kwargs)
        if self.stage == "finalize":
            self.fault("finalize")
        return result

    def publish_new(self, temp: Path, target: Path) -> None:
        super().publish_new(temp, target)
        if self.stage == "publish":
            self.fault("publish")

    def ensure_published_metadata(
        self, path: Path, *args, **kwargs
    ) -> FileStat:
        result = super().ensure_published_metadata(path, *args, **kwargs)
        if self.stage == "post-metadata":
            self.fault("post-metadata")
        return result

    def rename_new(self, source: Path, target: Path) -> None:
        super().rename_new(source, target)
        if self.stage == "trash" and ".synctrash" in target.parts:
            self.fault("trash")

    def flush_directory(self, path: Path) -> bool:
        if self.stage == "directory-flush":
            self.fault("directory-flush")
        return super().flush_directory(path)


class MoveUpdateStageFaultRecorder(FakeRecorder):
    def __init__(
        self,
        stage: str,
        fault: Callable[[str], None],
    ) -> None:
        super().__init__()
        self.stage = stage
        self.fault = fault
        self.move_update_attempts = 0

    def record_move_updated(self, op, attestation) -> RecordedCopyIdentity:
        self.move_update_attempts += 1
        if self.stage == "record":
            self.fault("record")
        return super().record_move_updated(op, attestation)


@pytest.mark.parametrize(
    ("stage", "expected_paths"),
    [
        pytest.param("prepare", "old-only", id="prepare"),
        pytest.param("read", "old-only", id="read"),
        pytest.param("hash", "old-only", id="hash"),
        pytest.param("write", "old-only", id="write"),
        pytest.param("finalize", "old-only", id="finalize"),
        pytest.param("publish", "both-live", id="publish"),
        pytest.param("post-metadata", "both-live", id="post-metadata"),
        pytest.param("attestation", "both-live", id="attestation"),
        pytest.param("trash", "new-and-trash", id="trash"),
        pytest.param("directory-flush", "new-and-trash", id="directory-flush"),
        pytest.param("record", "new-and-trash", id="record"),
    ],
)
def test_a15_move_update_stage_faults_never_lose_both_versions_or_false_record(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stage: str,
    expected_paths: str,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"changed-content"
    old_payload = b"old-content"
    source_path = source / "new.bin"
    old_path = target / "old.bin"
    new_path = target / "new.bin"
    source_path.write_bytes(payload)
    old_path.write_bytes(old_payload)
    observed_faults: list[str] = []
    failure = RuntimeError(f"injected move-update {stage} failure")

    def fault(point: str) -> None:
        observed_faults.append(point)
        raise failure

    fs = MoveUpdateStageFaultFileSystem(stage, fault)
    source_stat = fs.stat(source, "new.bin")
    old_stat = fs.stat(target, "old.bin")
    assert source_stat is not None and old_stat is not None
    operation = _operation(
        1,
        OperationKind.MOVE_UPDATE,
        source_rel_path="new.bin",
        target_rel_path="new.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
        prior_target_rel_path="old.bin",
        prior_target_expected=old_stat,
    )
    if stage == "attestation":
        monkeypatch.setattr(
            executor_runtime,
            "_attestation",
            lambda *_args, **_kwargs: fault("attestation"),
        )
    hasher_factory = (
        (lambda: MoveUpdateStageFaultHasher(fault))
        if stage == "hash"
        else xxh3_128
    )
    recorder = MoveUpdateStageFaultRecorder(stage, fault)

    result, events, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        recorder=recorder,
        policies=_policies(
            copy_backend=NativeCopyBackend(
                hasher_factory=hasher_factory,
            ),
            max_chunk_size=4,
        ),
    )

    trash_path = target / ".synctrash" / str(RUN_ID) / "old.bin"
    expected_temp = target / (
        f"new.bin.synctmp-{RUN_ID}-{operation.op_id}"
    )
    item = _item_outcome(events)
    assert observed_faults == [stage]
    assert old_path.exists() or new_path.exists()
    assert not expected_temp.exists()
    assert not list(target.rglob("*.synctmp-*"))
    assert recorder.calls == []

    if expected_paths == "old-only":
        assert old_path.read_bytes() == old_payload
        assert not new_path.exists()
        assert not trash_path.exists()
        assert fs.temp_paths == [expected_temp]
    elif expected_paths == "both-live":
        assert old_path.read_bytes() == old_payload
        assert new_path.read_bytes() == payload
        assert not trash_path.exists()
        assert fs.temp_paths == [expected_temp]
    else:
        assert not old_path.exists()
        assert new_path.read_bytes() == payload
        assert trash_path.read_bytes() == old_payload
        assert fs.temp_paths == [expected_temp]

    if stage == "record":
        assert result.status is SessionState.COMPLETED
        assert result.recording is RecordingStatus.DEGRADED
        assert item.outcome is Outcome.SUCCEEDED
        assert item.reason is None
        assert item.recording is RecordingStatus.DEGRADED
        assert item.recording_reason is ItemRecordingReason.RECORD_WRITE_FAILED
        assert recorder.move_update_attempts == 1
    else:
        assert result.status is SessionState.FAILED
        assert item.outcome is Outcome.FAILED
        assert item.reason == "io-error"
        assert recorder.move_update_attempts == 0
        if stage in {
            "publish",
            "post-metadata",
            "attestation",
            "trash",
            "directory-flush",
        }:
            assert result.recording is RecordingStatus.DEGRADED
            assert item.detail["publish_state"] == "published"
            assert item.recording is RecordingStatus.DEGRADED
            assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
        else:
            assert result.recording is RecordingStatus.OK
            assert item.recording is RecordingStatus.OK
            assert item.recording_reason is None


class MoveUpdateTrashSharingOnceFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0

    def rename_new(self, source: Path, target: Path) -> None:
        if ".synctrash" in target.parts:
            self.attempts += 1
            if self.attempts == 1:
                raise _sharing_violation("sharing violation while trashing old path")
        super().rename_new(source, target)


def test_move_update_retries_old_to_trash_without_republishing(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "renamed.bin").write_bytes(b"changed")
    (target / "old.bin").write_bytes(b"old")
    fs = MoveUpdateTrashSharingOnceFileSystem()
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

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.COMPLETED
    assert fs.attempts == 2
    assert (target / "renamed.bin").read_bytes() == b"changed"
    assert not (target / "old.bin").exists()
    assert (target / ".synctrash" / str(RUN_ID) / "old.bin").read_bytes() == b"old"
    assert _recorder_names(recorder) == ["move_updated"]
    assert recorder.flushes == 3


class MoveUpdateTrashSharingAfterCommitFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0

    def rename_new(self, source: Path, target: Path) -> None:
        if ".synctrash" in target.parts:
            self.attempts += 1
            super().rename_new(source, target)
            raise _sharing_violation(
                "sharing report after committed trash rename"
            )
        super().rename_new(source, target)


def test_move_update_retry_recognizes_committed_old_to_trash_rename(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "renamed.bin").write_bytes(b"changed")
    (target / "old.bin").write_bytes(b"old")
    fs = MoveUpdateTrashSharingAfterCommitFileSystem()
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

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.COMPLETED
    assert fs.attempts == 1
    assert (target / "renamed.bin").read_bytes() == b"changed"
    assert not (target / "old.bin").exists()
    assert (target / ".synctrash" / str(RUN_ID) / "old.bin").read_bytes() == b"old"
    assert _recorder_names(recorder) == ["move_updated"]
    assert recorder.flushes == 2


def test_move_update_retry_revalidates_committed_trash_parent(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    source_path = source / "renamed.bin"
    old_path = target / "old.bin"
    new_path = target / "renamed.bin"
    source_path.write_bytes(b"changed")
    old_path.write_bytes(b"old")
    redirected = tmp_path / "redirected-trash"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)
    fs = MoveUpdateTrashSharingAfterCommitFileSystem()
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
    run_root = target / ".synctrash" / str(RUN_ID)
    detached = target / f".detached-trash-{RUN_ID}"
    swapped = False

    def swap_before_retry(_delay: float) -> None:
        nonlocal swapped
        run_root.rename(detached)
        _create_directory_reparse(run_root, redirected)
        swapped = True

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(sleep=swap_before_retry),
    )

    item = _item_outcome(events)
    assert swapped
    assert fs.attempts == 1
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.reason == "unsafe-path"
    assert item.detail["publish_state"] == "published"
    assert not old_path.exists()
    assert new_path.read_bytes() == b"changed"
    assert (detached / "old.bin").read_bytes() == b"old"
    assert not list(redirected.iterdir())
    assert recorder.calls == []


def test_pause_during_move_update_retry_settles_then_resumes_without_collision(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "renamed.bin").write_bytes(b"changed")
    (target / "old.bin").write_bytes(b"old")
    fs = MoveUpdateTrashSharingOnceFileSystem()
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
    control = _ControlLatch(PauseRequested)

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(lambda _: None, control.checkpoint),
            FakeRecorder(),
            _policies(sleep=control.arm),
            fs,
        )

    trash = target / ".synctrash" / str(RUN_ID) / "old.bin"
    assert fs.attempts == 2
    assert xset.status == {operation.op_id: Outcome.SUCCEEDED}
    assert set(xset.published_evidence) == {operation.op_id}
    assert (target / "renamed.bin").read_bytes() == b"changed"
    assert not (target / "old.bin").exists()
    assert trash.read_bytes() == b"old"

    resumed, _, _ = _run(xset, fs=fs)
    assert resumed.status is SessionState.COMPLETED


@pytest.mark.parametrize(
    ("fs_factory", "expected_state"),
    [
        pytest.param(
            MoveUpdateTrashSharingOnceFileSystem,
            "new-and-old",
            id="old-still-live",
        ),
        pytest.param(
            MoveUpdateTrashSharingAfterCommitFileSystem,
            "new-and-trash",
            id="old-already-trashed",
        ),
    ],
)
def test_cancel_during_move_update_retry_reports_partial_publish(
    tmp_path: Path,
    fs_factory: Callable[[], NativeFileSystem],
    expected_state: str,
) -> None:
    source, target = _roots(tmp_path)
    (source / "renamed.bin").write_bytes(b"changed")
    (target / "old.bin").write_bytes(b"old")
    fs = fs_factory()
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
    control = _ControlLatch(Canceled)
    events: list[object] = []

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, control.checkpoint),
            FakeRecorder(),
            _policies(sleep=control.arm),
            fs,
        )

    item = _item_outcome(events)
    trash = target / ".synctrash" / str(RUN_ID) / "old.bin"
    assert item.outcome is Outcome.FAILED
    assert item.reason == "canceled-after-publish"
    assert item.detail["durable_state"] == expected_state
    assert item.detail["trash_path"] == (
        f".synctrash\\{RUN_ID}\\old.bin"
    )
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.published_evidence == {}
    assert (target / "renamed.bin").read_bytes() == b"changed"
    if expected_state == "new-and-old":
        assert (target / "old.bin").read_bytes() == b"old"
        assert not trash.exists()
    else:
        assert not (target / "old.bin").exists()
        assert trash.read_bytes() == b"old"


def test_cancel_move_update_settlement_rejects_matching_trash_decoy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    source_path = source / "renamed.bin"
    old_path = target / "old.bin"
    new_path = target / "renamed.bin"
    source_path.write_bytes(b"changed")
    old_path.write_bytes(b"old")
    redirected = tmp_path / "redirected-trash"
    redirected.mkdir()
    _require_directory_reparse(tmp_path, redirected)
    fs = MoveUpdateTrashSharingAfterCommitFileSystem()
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
    trash = target / ".synctrash" / str(RUN_ID) / "old.bin"
    run_root = trash.parent
    detached = target / f".detached-trash-{RUN_ID}"
    real_stat_path = fs.stat_path
    decoy_stat: FileStat | None = None
    decoy_reads = 0
    swapped = False
    cancel_requested = False
    events: list[object] = []

    def matching_decoy_stat(path: Path) -> FileStat | None:
        nonlocal decoy_reads
        if swapped and path == trash:
            decoy_reads += 1
            assert decoy_stat is not None
            return decoy_stat
        return real_stat_path(path)

    monkeypatch.setattr(fs, "stat_path", matching_decoy_stat)

    def swap_before_cancel(_delay: float) -> None:
        nonlocal cancel_requested, decoy_stat, swapped
        decoy_stat = real_stat_path(trash)
        assert decoy_stat is not None
        run_root.rename(detached)
        _create_directory_reparse(run_root, redirected)
        (redirected / "old.bin").write_bytes(b"old")
        swapped = True
        cancel_requested = True

    def checkpoint() -> None:
        if cancel_requested:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            FakeRecorder(),
            _policies(sleep=swap_before_cancel),
            fs,
        )

    item = _item_outcome(events)
    assert swapped
    assert decoy_reads == 0
    assert item.outcome is Outcome.FAILED
    assert item.reason == "canceled-after-publish"
    assert item.detail["durable_state"] == "new-and-old-unverified"
    assert "reparse points" in item.detail["trash_state_error"]
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert not old_path.exists()
    assert new_path.read_bytes() == b"changed"
    assert (detached / "old.bin").read_bytes() == b"old"
    assert (redirected / "old.bin").read_bytes() == b"old"
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.published_evidence == {}


class CompositeTrashFaultFileSystem(NativeFileSystem):
    def rename_new(self, source: Path, target: Path) -> None:
        raise OSError("injected old-path trash failure")


def test_composite_fault_after_publish_leaves_both_versions_and_no_record(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "renamed.bin").write_bytes(b"changed")
    (target / "old.bin").write_bytes(b"old")
    fs = CompositeTrashFaultFileSystem()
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

    result, _, recorder = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.FAILED
    assert (target / "renamed.bin").read_bytes() == b"changed"
    assert (target / "old.bin").read_bytes() == b"old"
    assert recorder.calls == []
