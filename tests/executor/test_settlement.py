from __future__ import annotations

import os
from pathlib import Path
from threading import Event

import pytest
from xxhash import xxh3_128

import namisync.modules.executor.runtime as executor_runtime
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.events import ItemOutcome, Terminal, result_item_to_dict
from namisync.core.execution import (
    ExecutionReason,
    ExecutionSet,
    ItemRecordingReason,
    RecordedCopyIdentity,
    Retry,
    TaskRecordingIssueReason,
)
from namisync.core.models import FileStat
from namisync.core.pathing import to_extended_length_path
from namisync.core.planning import OpId, OperationKind, OperationReason, PlanOperation
from namisync.core.session import Canceled, PauseRequested, RunContext, SessionState
from namisync.modules.executor import (
    BoundedFailurePolicy,
    NativeCopyBackend,
    NativeFileSystem,
    execute,
)

from _executor_fixtures import (
    RUN_ID,
    FakeRecorder,
    _ControlLatch,
    _item_outcome,
    _operation,
    _plan,
    _policies,
    _recorder_names,
    _nonbyte_mutation_operation,
    _reviewed_byte_operation,
    _roots,
    _run,
    _sharing_violation,
    _xset,
)
from tests.executor._settlement_fixtures import (
    MidCopySharingOnceFileSystem,
    PrepareSharingFileSystem,
    RefusingFlushRecorder,
    RetryThenStopPolicy,
    _replace_published_target,
)


class FailingDirectoryFlushFileSystem(NativeFileSystem):
    def flush_directory(self, path: Path) -> bool:
        raise OSError("injected parent-directory flush failure")


def test_parent_directory_flush_error_records_nothing_after_publish(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"durable-content")
    fs = FailingDirectoryFlushFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    xset = _xset(_plan(source, target, (operation,)))
    result, events, recorder = _run(xset, fs=fs)

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "io-error"
    assert (target / "file.bin").read_bytes() == b"durable-content"
    assert recorder.calls == []
    assert xset.recording_reasons == {
        operation.op_id: ItemRecordingReason.UNRECORDED_MUTATION
    }


class ReplaceFaultFileSystem(NativeFileSystem):
    def __init__(self, *, after: bool) -> None:
        self.after = after

    def replace(self, temp: Path, target: Path) -> None:
        if self.after:
            super().replace(temp, target)
        raise OSError("injected replace fault")


class UnverifiableReplaceFaultFileSystem(NativeFileSystem):
    def __init__(self, target: Path) -> None:
        self.target = target
        self.published = False

    def replace(self, temp: Path, target: Path) -> None:
        super().replace(temp, target)
        self.published = True
        raise OSError("injected replace fault")

    def stat_path(self, path: Path) -> FileStat | None:
        if self.published and path == self.target:
            raise PermissionError("injected publication state probe failure")
        return super().stat_path(path)


@pytest.mark.parametrize("after", [False, True])
def test_update_fault_never_leaves_live_target_absent(tmp_path: Path, after: bool) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    (target / "file.bin").write_bytes(b"old-version")
    fs = ReplaceFaultFileSystem(after=after)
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

    assert result.status is SessionState.FAILED
    assert (target / "file.bin").read_bytes() == (
        b"new-version" if after else b"old-version"
    )
    assert (target / ".synctrash" / str(RUN_ID) / "file.bin").read_bytes() == b"old-version"
    assert recorder.calls == []
    assert result.recording is (
        RecordingStatus.DEGRADED if after else RecordingStatus.OK
    )
    if after:
        item = _item_outcome(events)
        assert item.detail["publish_state"] == "published"
        assert item.detail["target_state"] == "published"
        assert item.detail["durable_state"] == "target-published-with-backup"


def test_unverifiable_publish_failure_degrades_recording(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"new-version")
    published_target = target / "file.bin"
    published_target.write_bytes(b"old-version")
    fs = UnverifiableReplaceFaultFileSystem(published_target)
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

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert published_target.read_bytes() == b"new-version"
    assert recorder.calls == []
    assert item.detail["publish_state"] == "unverified"
    assert item.detail["durable_state"] == "publication-unverified"
    assert item.detail["state_error_type"] == "PermissionError"
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION


class ReadObservedStream:
    def __init__(self, stream, observed: Event) -> None:
        self.stream = stream
        self.observed = observed
        self.read_calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stream.close()

    def read(self, size: int) -> bytes:
        self.read_calls += 1
        chunk = self.stream.read(size)
        if chunk:
            self.observed.set()
        return chunk

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


class ReadObservedFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.read_observed = Event()
        self.reader: ReadObservedStream | None = None

    def open_source(self, path: Path):
        self.reader = ReadObservedStream(
            super().open_source(path), self.read_observed
        )
        return self.reader


@pytest.mark.parametrize("control", [Canceled, PauseRequested])
def test_copy_control_unwinds_within_one_chunk_and_cleans_temp(
    tmp_path: Path, control: type[Exception]
) -> None:
    source, target = _roots(tmp_path)
    (source / "large.bin").write_bytes(b"x" * 32)
    fs = ReadObservedFileSystem()
    source_stat = fs.stat(source, "large.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="large.bin",
        target_rel_path="large.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    events: list[object] = []

    def checkpoint() -> None:
        if fs.read_observed.is_set():
            raise control()

    with pytest.raises(control):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            FakeRecorder(),
            _policies(max_chunk_size=4),
            fs,
        )

    assert not (target / "large.bin").exists()
    assert not list(target.glob("*.synctmp-*"))
    assert fs.reader is not None
    assert fs.reader.read_calls == 1
    assert not any(isinstance(event, Terminal) for event in events)
    if control is Canceled:
        assert xset.status[operation.op_id] is Outcome.CANCELED
    else:
        assert operation.op_id not in xset.status


def test_pause_retains_settled_copy_evidence_for_in_memory_resume(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations = []
    for number, name in enumerate(("first.bin", "second.bin"), start=1):
        (source / name).write_bytes(name.encode("ascii"))
        source_stat = fs.stat(source, name)
        assert source_stat is not None
        operations.append(
            _operation(
                number,
                OperationKind.COPY,
                source_rel_path=name,
                target_rel_path=name,
                source_expected=source_stat,
                target_expected=None,
                intended=source_stat,
            )
        )
    first, second = operations
    xset = _xset(_plan(source, target, tuple(operations)))
    first_settled = Event()
    events: list[object] = []

    def emit(event: object) -> None:
        events.append(event)
        if (
            isinstance(event, ItemOutcome)
            and event.item_id == str(first.op_id)
            and event.outcome is Outcome.SUCCEEDED
        ):
            first_settled.set()

    def checkpoint() -> None:
        if first_settled.is_set():
            raise PauseRequested()

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(emit, checkpoint),
            FakeRecorder(),
            _policies(),
            fs,
        )

    assert xset.status == {first.op_id: Outcome.SUCCEEDED}
    assert set(xset.published_evidence) == {first.op_id}
    first_evidence = xset.published_evidence[first.op_id]
    assert (first_evidence.recorded_identity is not None)

    result, _, _ = _run(xset, fs=fs)

    assert result.status is SessionState.COMPLETED
    assert xset.status == {
        first.op_id: Outcome.SUCCEEDED,
        second.op_id: Outcome.SUCCEEDED,
    }
    assert set(xset.published_evidence) == {first.op_id, second.op_id}
    assert xset.published_evidence[first.op_id] is first_evidence
    assert (xset.published_evidence[second.op_id].recorded_identity is not None)


def test_noncopy_recording_degradation_survives_pause_and_resume(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    (source / "same.bin").write_bytes(b"same")
    (target / "same.bin").write_bytes(b"same")
    (source / "copy.bin").write_bytes(b"copy")
    source_same = fs.stat(source, "same.bin")
    target_same = fs.stat(target, "same.bin")
    copy_stat = fs.stat(source, "copy.bin")
    assert source_same is not None
    assert target_same is not None
    assert copy_stat is not None
    noop = _operation(
        1,
        OperationKind.NOOP,
        source_rel_path="same.bin",
        target_rel_path="same.bin",
        source_expected=source_same,
        target_expected=target_same,
        intended=source_same,
        reason=OperationReason.METADATA_MATCH,
    )
    copied = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="copy.bin",
        target_rel_path="copy.bin",
        source_expected=copy_stat,
        target_expected=None,
        intended=copy_stat,
    )
    xset = _xset(_plan(source, target, (noop, copied)))
    noop_settled = Event()

    def emit(event: object) -> None:
        if isinstance(event, ItemOutcome) and event.item_id == str(noop.op_id):
            noop_settled.set()

    def checkpoint() -> None:
        if noop_settled.is_set():
            raise PauseRequested()

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(emit, checkpoint),
            FakeRecorder(fail="noop"),
            _policies(),
            fs,
        )

    assert xset.status == {noop.op_id: Outcome.SKIPPED}
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.published_evidence == {}

    result, _, _ = _run(xset, fs=fs)

    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    assert xset.recording is RecordingStatus.DEGRADED
    assert (xset.published_evidence[copied.op_id].recorded_identity is not None)


def test_pause_flush_degradation_is_retained_for_resume(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"content")
    fs = ReadObservedFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))

    def checkpoint() -> None:
        if fs.read_observed.is_set():
            raise PauseRequested()

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(lambda _event: None, checkpoint),
            FakeRecorder(fail="flush"),
            _policies(),
            fs,
        )

    assert xset.status == {}
    assert xset.published_evidence == {}
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.recording_reasons == {}
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        TaskRecordingIssueReason.FINAL_FLUSH_FAILED,
    )

    result, _, _ = _run(xset, fs=fs)

    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    assert xset.recording is RecordingStatus.DEGRADED
    assert tuple(issue.reason for issue in xset.recording_issues) == (
        TaskRecordingIssueReason.FINAL_FLUSH_FAILED,
    )
    assert (xset.published_evidence[operation.op_id].recorded_identity is not None)


class InterruptingBackend(NativeCopyBackend):
    def copy(self, _source, target, **_kwargs):
        target.write(b"partial")
        raise KeyboardInterrupt()


def test_unexpected_base_exception_cleans_owned_temp_before_propagating(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"complete")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    recorder = FakeRecorder()

    with pytest.raises(KeyboardInterrupt):
        execute(
            xset,
            RunContext(lambda _: None, lambda: None),
            recorder,
            _policies(
                copy_backend=InterruptingBackend(hasher_factory=xxh3_128)
            ),
            fs,
        )

    assert not (target / "file.bin").exists()
    assert not list(target.glob("*.synctmp-*"))
    assert operation.op_id not in xset.status
    assert recorder.calls == []
    assert recorder.flushes == 1


class SharingOnceFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0
        self.copied_descriptor: int | None = None

    def create_temp(self, path: Path, *, allocation_size: int | None):
        stream = super().create_temp(path, allocation_size=allocation_size)
        self.copied_descriptor = stream.fileno()
        return stream

    def publish_new(self, temp: Path, target: Path) -> None:
        if os.name == "nt":
            assert self.copied_descriptor is not None
            assert os.fstat(self.copied_descriptor).st_size > 0
        self.attempts += 1
        if self.attempts == 1:
            raise _sharing_violation("sharing violation")
        super().publish_new(temp, target)


class RetryCleanupFailureFileSystem(MidCopySharingOnceFileSystem):
    def __init__(self) -> None:
        super().__init__()
        self.cleanup_attempts = 0

    def remove_owned_temp(self, path: Path) -> None:
        if self.create_attempts > 0 and path.exists():
            self.cleanup_attempts += 1
            raise PermissionError("injected retry cleanup failure")
        super().remove_owned_temp(path)


class CleanupDiagnosticFileSystem(NativeFileSystem):
    def __init__(self, *, fail_finalize: bool) -> None:
        self.fail_finalize = fail_finalize
        self.temp_created = False
        self.fail_cleanup = False

    def create_temp(self, path: Path, *, allocation_size: int | None):
        stream = super().create_temp(path, allocation_size=allocation_size)
        self.temp_created = True
        if not self.fail_finalize:
            self.fail_cleanup = True
        return stream

    def finalize_temp(
        self,
        path: Path,
        intended: FileStat,
        *,
        preserve_created: bool,
        acl_source: Path | None,
    ) -> FileStat:
        if self.fail_finalize:
            self.fail_cleanup = True
            raise OSError("injected finalization failure")
        return super().finalize_temp(
            path,
            intended,
            preserve_created=preserve_created,
            acl_source=acl_source,
        )

    def remove_owned_temp(self, path: Path) -> None:
        if self.fail_cleanup:
            native = to_extended_length_path(str(path))
            raise PermissionError(13, "cleanup denied", native)
        super().remove_owned_temp(path)


def test_prerequisite_refusal_survives_cleanup_substitution(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    fs = CleanupDiagnosticFileSystem(fail_finalize=False)
    operation, live = _reviewed_byte_operation(
        OperationKind.UPDATE, source, target, fs
    )
    xset = _xset(_plan(source, target, (operation,), trash_on_update=False))
    recorder = RefusingFlushRecorder(1)

    result, events, _ = _run(xset, fs=fs, recorder=recorder)

    item = _item_outcome(events)
    assert item.outcome is Outcome.FAILED
    assert item.reason == ExecutionReason.CLEANUP_FAILED.value
    assert item.recording_reason is (
        ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
    )
    assert item.recording_detail == "RuntimeError: flush 1 refused"
    assert result.status is SessionState.FAILED
    assert result.recording is item.recording is RecordingStatus.DEGRADED
    assert xset.recording_reasons == {
        operation.op_id: ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
    }
    assert xset.recording_issues == ()
    assert xset.published_evidence == {}
    assert recorder.flushes == 2
    assert recorder.calls == []
    assert live.read_bytes() == b"old-version"
    assert (target / f"file.bin.synctmp-{RUN_ID}-{operation.op_id}").exists()


@pytest.mark.parametrize("second_refuses", [False, True])
def test_prerequisite_retry_barrier_clears_or_replaces_cause(
    tmp_path: Path, second_refuses: bool
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _nonbyte_mutation_operation(
        source, target, fs, OperationKind.DELETE
    )
    xset = _xset(_plan(source, target, (operation,)))
    recorder = RefusingFlushRecorder(*((1, 2) if second_refuses else (1,)))

    result, events, _ = _run(
        xset,
        fs=fs,
        recorder=recorder,
        policies=_policies(
            failure=RetryThenStopPolicy(),
            sleep=lambda _: (target / "old.bin").unlink(),
        ),
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert item.reason == (
        ExecutionReason.RECORDER_FAILED
        if second_refuses else ExecutionReason.TARGET_MISSING
    ).value
    assert item.recording_reason is (
        ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
        if second_refuses else None
    )
    assert item.recording_detail == (
        "RuntimeError: flush 2 refused" if second_refuses else None
    )
    assert result.recording is item.recording is (
        RecordingStatus.DEGRADED if second_refuses else RecordingStatus.OK
    )
    assert xset.recording_issues == ()
    assert recorder.flushes == 3
    assert recorder.calls == []


@pytest.mark.parametrize("control", [PauseRequested, Canceled])
def test_prerequisite_only_retry_does_not_latch_control(
    tmp_path: Path, control: type[Exception]
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _nonbyte_mutation_operation(
        source, target, fs, OperationKind.DELETE
    )
    xset = _xset(_plan(source, target, (operation,)))
    recorder = RefusingFlushRecorder(1)
    events: list[object] = []
    sleeps: list[float] = []

    def checkpoint() -> None:
        if recorder.flushes == 1:
            raise control()

    with pytest.raises(control):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            recorder,
            _policies(failure=RetryThenStopPolicy(), sleep=sleeps.append),
            fs,
        )

    assert sleeps == []
    assert xset.recording is RecordingStatus.OK
    assert xset.recording_reasons == {}
    assert xset.recording_issues == ()
    assert recorder.flushes == 2
    assert recorder.calls == []
    assert (target / "old.bin").read_bytes() == b"reviewed"
    if control is PauseRequested:
        assert xset.status == {}
        assert not any(isinstance(event, ItemOutcome) for event in events)
    else:
        assert xset.status == {operation.op_id: Outcome.CANCELED}
        assert _item_outcome(events).recording is RecordingStatus.OK


class PublishCancelCleanupDiagnosticFileSystem(CleanupDiagnosticFileSystem):
    def __init__(self) -> None:
        super().__init__(fail_finalize=False)

    def publish_new(self, temp: Path, target: Path) -> None:
        del temp, target
        raise Canceled()


class UnverifiedPublishCleanupFailureFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.publish_attempted = False
        self.settlement_probe_calls = 0

    def publish_new(self, temp: Path, target: Path) -> None:
        del temp, target
        self.publish_attempted = True
        raise PermissionError("injected publish failure")

    def stat_path(self, path: Path) -> FileStat | None:
        if self.publish_attempted:
            self.settlement_probe_calls += 1
            if self.settlement_probe_calls == 1:
                raise PermissionError(
                    "injected one-shot publication probe failure"
                )
        return super().stat_path(path)

    def remove_owned_temp(self, path: Path) -> None:
        if self.publish_attempted:
            raise PermissionError("injected cleanup failure")
        super().remove_owned_temp(path)


def test_failed_cleanup_detail_sanitizes_native_temp_filename(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"payload")
    fs = CleanupDiagnosticFileSystem(fail_finalize=True)
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    result, events, _ = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    outcome = _item_outcome(events)
    assert result.items == (outcome,)
    assert outcome.reason == "cleanup-failed"
    assert r"file.bin.synctmp-" in outcome.detail["message"]
    assert "\\\\?\\" not in outcome.detail["message"]
    assert "\\\\?\\" not in str(result_item_to_dict(outcome))


def test_canceled_cleanup_detail_sanitizes_native_temp_filename(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"payload")
    fs = CleanupDiagnosticFileSystem(fail_finalize=False)
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    events: list[object] = []

    def checkpoint() -> None:
        if fs.temp_created:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            _xset(_plan(source, target, (operation,))),
            RunContext(events.append, checkpoint),
            FakeRecorder(),
            _policies(),
            fs,
        )

    outcome = _item_outcome(events)
    assert outcome.outcome is Outcome.CANCELED
    assert r"file.bin.synctmp-" in outcome.detail["cleanup_error"]
    assert "\\\\?\\" not in outcome.detail["cleanup_error"]
    assert "\\\\?\\" not in str(result_item_to_dict(outcome))


def test_canceled_durable_settlement_sanitizes_cleanup_filename(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"payload")
    fs = PublishCancelCleanupDiagnosticFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    events: list[object] = []

    with pytest.raises(Canceled):
        execute(
            _xset(_plan(source, target, (operation,))),
            RunContext(events.append, lambda: None),
            FakeRecorder(),
            _policies(),
            fs,
        )

    outcome = _item_outcome(events)
    assert outcome.outcome is Outcome.CANCELED
    assert outcome.detail["publish_state"] == "not-published"
    assert r"file.bin.synctmp-" in outcome.detail["cleanup_error"]
    assert "\\\\?\\" not in outcome.detail["cleanup_error"]
    assert "\\\\?\\" not in str(result_item_to_dict(outcome))


def test_failed_durable_settlement_observes_once_before_cleanup(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"payload")
    fs = UnverifiedPublishCleanupFailureFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(failure=BoundedFailurePolicy(retries=0)),
    )

    outcome = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert outcome.outcome is Outcome.FAILED
    assert outcome.reason == "io-error"
    assert dict(outcome.detail) == {
        "error_type": "PermissionError",
        "message": "injected publish failure",
        "publish_state": "unverified",
        "published_path": "file.bin",
        "durable_state": "publication-unverified",
        "state_error_type": "PermissionError",
        "state_error": "injected one-shot publication probe failure",
        "cleanup_error": "injected cleanup failure",
    }
    assert outcome.recording is RecordingStatus.DEGRADED
    assert outcome.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert outcome.recording_detail == (
        "filesystem mutation may have published but durable state "
        "could not be verified"
    )
    assert fs.settlement_probe_calls == 1
    assert recorder.calls == []
    owned_temp = target / (
        f"file.bin.synctmp-{RUN_ID}-{operation.op_id}"
    )
    assert owned_temp.exists()


def test_midcopy_sharing_retry_recreates_owned_temp_and_converges(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"abcdefghijkl"
    (source / "file.bin").write_bytes(payload)
    fs = MidCopySharingOnceFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    result, _, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(max_chunk_size=4),
    )

    expected_temp = target / (
        f"file.bin.synctmp-{RUN_ID}-{operation.op_id}"
    )
    assert result.status is SessionState.COMPLETED
    assert fs.create_attempts == 2
    assert fs.cleaned == [expected_temp]
    assert (target / "file.bin").read_bytes() == payload
    assert not expected_temp.exists()
    assert _recorder_names(recorder) == ["copied"]


def test_failed_pre_retry_cleanup_settles_before_control_checkpoint(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"abcdefghijkl")
    fs = RetryCleanupFailureFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    sleeps: list[float] = []
    decisions: list[tuple[OpId, int, type[Exception]]] = []

    class RetryPolicy:
        def on_item_failed(
            self,
            failed_operation: PlanOperation,
            error: Exception,
            attempt: int,
        ) -> Retry:
            decisions.append((failed_operation.op_id, attempt, type(error)))
            return Retry(0)

    def checkpoint() -> None:
        if fs.cleanup_attempts:
            raise Canceled()

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(
            failure=RetryPolicy(),
            max_chunk_size=4,
            sleep=sleeps.append,
        ),
        checkpoint=checkpoint,
    )

    outcome = _item_outcome(events)
    owned_temp = target / (
        f"file.bin.synctmp-{RUN_ID}-{operation.op_id}"
    )
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.OK
    assert outcome.outcome is Outcome.FAILED
    assert outcome.reason == "cleanup-failed"
    assert outcome.detail["error_type"] == "OperationFailure"
    assert "injected retry cleanup failure" in outcome.detail["message"]
    assert fs.create_attempts == 1
    assert fs.cleanup_attempts == 1
    assert decisions == [(operation.op_id, 1, OSError)]
    assert sleeps == []
    assert owned_temp.exists()
    assert not (target / "file.bin").exists()
    assert recorder.calls == []
    assert recorder.flushes == 1


def test_transient_sharing_violation_retries_within_bound(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"retry")
    fs = SharingOnceFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    result, _, _ = _run(_xset(_plan(source, target, (operation,))), fs=fs)

    assert result.status is SessionState.COMPLETED
    assert fs.attempts == 2
    assert (target / "file.bin").read_bytes() == b"retry"
    assert fs.copied_descriptor is not None
    with pytest.raises(OSError):
        os.fstat(fs.copied_descriptor)


class CopyMetadataSharingOnceFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.metadata_attempts = 0
        self.source_opens = 0

    def open_source(self, path: Path):
        self.source_opens += 1
        return super().open_source(path)

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        self.metadata_attempts += 1
        if self.metadata_attempts == 1:
            raise _sharing_violation("sharing violation after copy publish")
        return super().ensure_published_metadata(path, *args, **kwargs)


class PublishedRetrySharingOnceFileSystem(NativeFileSystem):
    def __init__(self, published_target: Path, *, before_stat_cache: bool) -> None:
        self.published_target = published_target
        self.before_stat_cache = before_stat_cache
        self.published_metadata_observed = False
        self.metadata_attempts = 0
        self.flush_attempts = 0
        self.source_opens = 0

    def open_source(self, path: Path):
        self.source_opens += 1
        return super().open_source(path)

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        if path == self.published_target:
            self.metadata_attempts += 1
            if self.before_stat_cache and self.metadata_attempts == 1:
                native = path.stat(follow_symlinks=False)
                os.utime(
                    path,
                    ns=(native.st_atime_ns, native.st_mtime_ns + 2_000_000_000),
                )
                raise _sharing_violation("sharing violation before published stat")
        observed = super().ensure_published_metadata(path, *args, **kwargs)
        if path == self.published_target:
            self.published_metadata_observed = True
        return observed

    def flush_directory(self, path: Path) -> bool:
        if not self.before_stat_cache and self.published_metadata_observed:
            self.flush_attempts += 1
            if self.flush_attempts == 1:
                raise _sharing_violation("sharing violation after published stat")
        return super().flush_directory(path)


@pytest.mark.parametrize(
    "kind",
    (OperationKind.COPY, OperationKind.UPDATE, OperationKind.MOVE_UPDATE),
)
@pytest.mark.parametrize(
    "before_stat_cache",
    (
        pytest.param(True, id="before-stat-cache"),
        pytest.param(False, id="after-stat-cache"),
    ),
)
def test_retry_rejects_replaced_published_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: OperationKind,
    before_stat_cache: bool,
) -> None:
    source, target = _roots(tmp_path)
    published_target = target / (
        "renamed.bin" if kind is OperationKind.MOVE_UPDATE else "file.bin"
    )
    fs = PublishedRetrySharingOnceFileSystem(
        published_target,
        before_stat_cache=before_stat_cache,
    )
    if before_stat_cache:
        # The native descriptor is still retained at this injection point.
        monkeypatch.setattr(fs, "_copied_files", lambda: None)
    operation, published_target = _reviewed_byte_operation(
        kind, source, target, fs
    )

    xset = _xset(_plan(source, target, (operation,), hardlinks=False))
    result, events, recorder = _run(
        xset,
        fs=fs,
        policies=_policies(
            sleep=lambda _delay: _replace_published_target(published_target, fs)
        ),
    )

    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.outcome is Outcome.FAILED
    assert item.reason == "target-drift"
    assert result.recording is RecordingStatus.DEGRADED
    assert item.detail["publish_state"] == "published"
    assert item.detail["target_state"] == "changed-after-publish"
    assert item.detail["durable_state"] == "target-changed-after-publish"
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert fs.metadata_attempts == 1
    assert fs.flush_attempts == (0 if before_stat_cache else 1)
    assert recorder.calls == []
    assert xset.published_evidence == {}
    assert published_target.read_bytes() == b"bad-version"


@pytest.mark.parametrize(
    "kind",
    (OperationKind.COPY, OperationKind.UPDATE, OperationKind.MOVE_UPDATE),
)
def test_cancel_after_published_target_changes_reports_changed_durable_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: OperationKind,
) -> None:
    source, target = _roots(tmp_path)
    published_target = target / (
        "renamed.bin" if kind is OperationKind.MOVE_UPDATE else "file.bin"
    )
    fs = PublishedRetrySharingOnceFileSystem(
        published_target,
        before_stat_cache=True,
    )
    # The control must replace the file before requesting cancellation.
    monkeypatch.setattr(fs, "_copied_files", lambda: None)
    operation, published_target = _reviewed_byte_operation(
        kind, source, target, fs
    )
    xset = _xset(_plan(source, target, (operation,), hardlinks=False))
    cancel_requested = False
    events: list[object] = []

    def sleep_for_retry(_delay: float) -> None:
        nonlocal cancel_requested
        _replace_published_target(published_target, fs)
        cancel_requested = True

    def checkpoint() -> None:
        if cancel_requested:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(events.append, checkpoint),
            FakeRecorder(),
            _policies(sleep=sleep_for_retry),
            fs,
        )

    item = _item_outcome(events)
    assert item.outcome is Outcome.FAILED
    assert item.reason == "canceled-after-publish"
    assert item.detail["publish_state"] == "published"
    assert item.detail["target_state"] == "changed-after-publish"
    assert item.detail["durable_state"] == "target-changed-after-publish"
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.published_evidence == {}


def test_metadata_retry_repairs_published_mtime_without_recopy(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    published_target = target / "file.bin"
    fs = PublishedRetrySharingOnceFileSystem(
        published_target,
        before_stat_cache=True,
    )
    operation, _ = _reviewed_byte_operation(
        OperationKind.COPY, source, target, fs
    )

    result, _, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
    )

    published = fs.stat_path(published_target)
    assert published is not None
    assert operation.source_expected is not None
    assert result.status is SessionState.COMPLETED
    assert published.mtime_ns == operation.source_expected.mtime_ns
    assert fs.metadata_attempts == 2
    assert fs.source_opens == 1
    assert _recorder_names(recorder) == ["copied"]


class PermanentPublishedMetadataFailureFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.metadata_attempts = 0
        self.published_target: Path | None = None

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        if path != self.published_target:
            return super().ensure_published_metadata(path, *args, **kwargs)
        self.metadata_attempts += 1
        raise _sharing_violation("persistent sharing violation after publish")


class TerminalPublishAfterCommitFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.published_target: Path | None = None

    def replace(self, temp: Path, target: Path) -> None:
        super().replace(temp, target)
        if target == self.published_target:
            raise _sharing_violation("sharing report after committed publish")

    def publish_new(self, temp: Path, target: Path) -> None:
        super().publish_new(temp, target)
        if target == self.published_target:
            raise _sharing_violation("sharing report after committed publish")


_TERMINAL_PUBLICATION_CASES = (
    pytest.param(
        OperationKind.COPY,
        "target-published",
        id="copy-target-published",
    ),
    pytest.param(
        OperationKind.UPDATE,
        "target-published-with-backup",
        id="update-target-published-with-backup",
    ),
    pytest.param(
        OperationKind.MOVE_UPDATE,
        "new-and-old",
        id="move_update-new-and-old",
    ),
)


def _assert_terminal_publication_failure(
    result,
    item: ItemOutcome,
    recorder: FakeRecorder,
    xset: ExecutionSet,
    published_target: Path,
    durable_state: str,
) -> None:
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.DEGRADED
    assert item.outcome is Outcome.FAILED
    assert item.reason == "sharing-violation"
    assert item.detail["publish_state"] == "published"
    assert item.detail["target_state"] == "published"
    assert item.detail["durable_state"] == durable_state
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.UNRECORDED_MUTATION
    assert published_target.read_bytes() == b"new-version"
    assert recorder.calls == []
    assert xset.published_evidence == {}


@pytest.mark.parametrize(
    ("kind", "durable_state"),
    _TERMINAL_PUBLICATION_CASES,
)
def test_terminal_post_publish_failure_degrades_recording_and_reports_durable_state(
    tmp_path: Path,
    kind: OperationKind,
    durable_state: str,
) -> None:
    source, target = _roots(tmp_path)
    fs = PermanentPublishedMetadataFailureFileSystem()
    operation, published_target = _reviewed_byte_operation(
        kind,
        source,
        target,
        fs,
    )
    fs.published_target = published_target
    recorder = FakeRecorder()
    xset = _xset(_plan(source, target, (operation,), hardlinks=False))

    result, events, _ = _run(xset, fs=fs, recorder=recorder)

    item = _item_outcome(events)
    _assert_terminal_publication_failure(
        result,
        item,
        recorder,
        xset,
        published_target,
        durable_state,
    )
    assert item.detail["published_path"] == operation.target_rel_path
    assert item.recording_detail == (
        "published filesystem mutation failed before ledger settlement"
    )
    assert fs.metadata_attempts == 3

    if kind is OperationKind.UPDATE:
        backup = target / ".synctrash" / str(RUN_ID) / "file.bin"
        assert item.detail["backup_state"] == "retained"
        assert backup.read_bytes() == b"old-version"
    elif kind is OperationKind.MOVE_UPDATE:
        assert item.detail["prior_path"] == "old.bin"
        assert (target / "old.bin").read_bytes() == b"old-version"


@pytest.mark.parametrize(
    ("kind", "durable_state"),
    _TERMINAL_PUBLICATION_CASES,
)
def test_terminal_publish_that_commits_before_error_degrades_recording(
    tmp_path: Path,
    kind: OperationKind,
    durable_state: str,
) -> None:
    source, target = _roots(tmp_path)
    fs = TerminalPublishAfterCommitFileSystem()
    operation, published_target = _reviewed_byte_operation(
        kind,
        source,
        target,
        fs,
    )
    fs.published_target = published_target
    recorder = FakeRecorder()
    xset = _xset(_plan(source, target, (operation,), hardlinks=False))

    result, events, _ = _run(
        xset,
        fs=fs,
        recorder=recorder,
        policies=_policies(failure=BoundedFailurePolicy(retries=0)),
    )

    _assert_terminal_publication_failure(
        result,
        _item_outcome(events),
        recorder,
        xset,
        published_target,
        durable_state,
    )


def test_pause_during_published_copy_retry_settles_without_recopy(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"published-copy")
    fs = CopyMetadataSharingOnceFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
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

    assert fs.metadata_attempts == 2
    assert fs.source_opens == 1
    assert xset.status == {operation.op_id: Outcome.SUCCEEDED}
    assert set(xset.published_evidence) == {operation.op_id}
    assert (target / "file.bin").read_bytes() == b"published-copy"

    resumed, _, _ = _run(xset, fs=fs)
    assert resumed.status is SessionState.COMPLETED


def test_cancel_during_published_copy_retry_fails_without_false_evidence(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"published-copy")
    fs = CopyMetadataSharingOnceFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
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
    assert item.outcome is Outcome.FAILED
    assert item.reason == "canceled-after-publish"
    assert item.detail["durable_state"] == "target-published"
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.published_evidence == {}
    assert fs.source_opens == 1
    assert (target / "file.bin").read_bytes() == b"published-copy"


def test_cancel_after_failed_copy_publish_does_not_claim_foreign_target(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"prepared-copy")
    fs = SharingOnceFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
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
    assert item.outcome is Outcome.CANCELED
    assert item.reason == "canceled"
    assert item.detail["publish_state"] == "not-published"
    assert item.detail["target_state"] == "unexpectedly-present-before-publish"
    assert xset.recording is RecordingStatus.OK
    assert xset.published_evidence == {}
    assert fs.attempts == 1
    assert (target / "file.bin").read_bytes() == b"foreign-write"
    assert not list(target.glob("*.synctmp-*"))


class VanishingTempSharingFileSystem(NativeFileSystem):
    def publish_new(self, temp: Path, target: Path) -> None:
        del target
        temp.unlink()
        raise _sharing_violation("sharing report with missing staged temp")


def test_unclassifiable_cancel_does_not_assume_publish_or_degrade_recording(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"prepared-copy")
    fs = VanishingTempSharingFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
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
    assert item.outcome is Outcome.FAILED
    assert item.reason == "target-missing"
    assert item.detail["publish_state"] == "unverified"
    assert item.detail["durable_state"] == "unverified"
    assert xset.recording is RecordingStatus.OK
    assert xset.published_evidence == {}


class PublishedMtimeThenFlushSharingFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.flush_attempts = 0

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        super().ensure_published_metadata(path, *args, **kwargs)
        native = path.stat(follow_symlinks=False)
        os.utime(
            path,
            ns=(native.st_atime_ns, native.st_mtime_ns + 2_000_000_000),
        )
        observed = self.stat_path(path)
        assert observed is not None
        return observed

    def flush_directory(self, path: Path) -> bool:
        self.flush_attempts += 1
        if self.flush_attempts == 1:
            raise _sharing_violation("sharing violation after repaired metadata")
        return super().flush_directory(path)


def test_cancel_uses_cached_published_stat_after_metadata_changes(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"published-copy")
    fs = PublishedMtimeThenFlushSharingFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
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
    assert item.outcome is Outcome.FAILED
    assert item.reason == "canceled-after-publish"
    assert item.detail["publish_state"] == "published"
    assert item.detail["target_state"] == "published"
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.published_evidence == {}


def test_pause_without_durable_continuation_unwinds_before_retry_sleep(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"not-staged")
    fs = PrepareSharingFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))
    slept = False

    def checkpoint() -> None:
        if fs.failed:
            raise PauseRequested()

    def sleep(_delay: float) -> None:
        nonlocal slept
        slept = True

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(lambda _: None, checkpoint),
            FakeRecorder(),
            _policies(sleep=sleep),
            fs,
        )

    assert fs.attempts == 1
    assert not slept
    assert operation.op_id not in xset.status
    assert not (target / "file.bin").exists()
    assert not list(target.glob("*.synctmp-*"))


def test_production_retry_sleep_budget_is_350_milliseconds() -> None:
    policy = BoundedFailurePolicy()
    error = _sharing_violation("sharing violation")
    operation = object()

    decisions = [
        policy.on_item_failed(operation, error, attempt)  # type: ignore[arg-type]
        for attempt in range(1, 5)
    ]
    delays = [decision.after for decision in decisions if isinstance(decision, Retry)]

    assert delays == pytest.approx([0.05, 0.1, 0.2])
    assert sum(delays) == pytest.approx(0.35)


class PersistentSharingFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.attempts = 0

    def publish_new(self, temp: Path, target: Path) -> None:
        if target.name == "locked.bin":
            self.attempts += 1
            raise _sharing_violation("persistent sharing violation")
        super().publish_new(temp, target)


def test_persistent_sharing_is_bounded_and_independent_work_continues(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "locked.bin").write_bytes(b"locked")
    (source / "free.bin").write_bytes(b"free")
    fs = PersistentSharingFileSystem()
    locked_stat = fs.stat(source, "locked.bin")
    free_stat = fs.stat(source, "free.bin")
    assert locked_stat is not None and free_stat is not None
    locked = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="locked.bin",
        target_rel_path="locked.bin",
        source_expected=locked_stat,
        target_expected=None,
        intended=locked_stat,
    )
    free = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="free.bin",
        target_rel_path="free.bin",
        source_expected=free_stat,
        target_expected=None,
        intended=free_stat,
    )

    result, events, _ = _run(_xset(_plan(source, target, (locked, free))), fs=fs)

    assert result.status is SessionState.FAILED
    assert fs.attempts == 3
    assert not (target / "locked.bin").exists()
    assert (target / "free.bin").read_bytes() == b"free"
    outcome = _item_outcome(events, locked.op_id)
    assert outcome.reason == "sharing-violation"


def test_recorder_failure_preserves_filesystem_success_and_degrades_axis(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"copied")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )

    xset = _xset(_plan(source, target, (operation,)))
    result, events, _ = _run(
        xset,
        fs=fs,
        recorder=FakeRecorder(fail="copied"),
    )

    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    assert (target / "file.bin").read_bytes() == b"copied"
    item = _item_outcome(events)
    assert item.outcome is Outcome.SUCCEEDED
    assert item.recording is RecordingStatus.DEGRADED
    assert item.recording_reason is ItemRecordingReason.RECORD_WRITE_FAILED
    assert xset.recording is RecordingStatus.DEGRADED
    assert xset.recording_reasons == {
        operation.op_id: ItemRecordingReason.RECORD_WRITE_FAILED
    }
    assert xset.recording_issues == ()
    assert set(xset.published_evidence) == {operation.op_id}
    published = xset.published_evidence[operation.op_id]
    assert not (published.recorded_identity is not None)
    assert published.recorded_identity is None


class UnrenderableRecordingError(RuntimeError):
    def __init__(self, diagnostic: str = "str") -> None:
        super().__init__("recorder failed")
        self.diagnostic = diagnostic

    def __str__(self) -> str:
        if self.diagnostic == "str":
            raise ValueError("recording message unavailable")
        return super().__str__()

    @property
    def filename(self) -> str:
        raise ValueError("recording filename unavailable")


@pytest.mark.parametrize(
    ("boundary", "diagnostic"),
    [("item", "str"), ("prerequisite", "str"), ("final-flush", "str"), ("item", "logical")],
)
def test_recording_diagnostic_failure_preserves_executor_truth(
    tmp_path: Path, boundary: str, diagnostic: str
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation, live = _reviewed_byte_operation(
        OperationKind.UPDATE if boundary == "prerequisite" else OperationKind.COPY,
        source,
        target,
        fs,
    )
    xset = _xset(_plan(source, target, (operation,), trash_on_update=False))
    primary = UnrenderableRecordingError(diagnostic)
    observed_failures: list[Exception] = []

    class Recording(FakeRecorder):
        def record_copied(self, op, attestation) -> RecordedCopyIdentity:
            if boundary == "item":
                raise primary
            return super().record_copied(op, attestation)

        def flush(self) -> None:
            self.flushes += 1
            if boundary == "final-flush" or (
                boundary == "prerequisite" and self.flushes == 1
            ):
                raise primary

    class InspectFailurePolicy(BoundedFailurePolicy):
        def on_item_failed(self, operation, error, attempt):
            observed_failures.append(error)
            return super().on_item_failed(operation, error, attempt)

    result, events, recorder = _run(
        xset,
        fs=fs,
        recorder=Recording(),
        policies=_policies(failure=InspectFailurePolicy()),
    )

    item = _item_outcome(events)
    assert result.recording is xset.recording is RecordingStatus.DEGRADED
    assert item.recording_detail is None
    assert xset.omitted_detail_count == 0
    assert live.read_bytes() == (
        b"old-version" if boundary == "prerequisite" else b"new-version"
    )
    if boundary == "prerequisite":
        assert result.status is SessionState.FAILED
        assert item.outcome is Outcome.FAILED
        assert item.reason == ExecutionReason.RECORDER_FAILED.value
        assert item.recording_reason is ItemRecordingReason.RECORDING_PREREQUISITE_FAILED
        assert len(observed_failures) == 1
        assert isinstance(observed_failures[0], executor_runtime.OperationFailure)
        assert observed_failures[0].cause is primary
        assert xset.published_evidence == {}
        assert recorder.calls == []
    else:
        assert result.status is SessionState.COMPLETED
        assert item.outcome is Outcome.SUCCEEDED
        assert observed_failures == []
        evidence = xset.published_evidence[operation.op_id]
        assert (evidence.recorded_identity is not None) is (boundary == "final-flush")
        assert item.recording_reason is (
            ItemRecordingReason.RECORD_WRITE_FAILED if boundary == "item" else None
        )
    assert xset.recording_reasons == (
        {} if boundary == "final-flush" else {operation.op_id: item.recording_reason}
    )
    assert tuple((issue.reason, issue.detail) for issue in xset.recording_issues) == (
        ((TaskRecordingIssueReason.FINAL_FLUSH_FAILED, None),)
        if boundary == "final-flush" else ()
    )


class MissingCopyIdentityRecorder(FakeRecorder):
    def record_copied(self, op, attestation) -> None:
        self._record("copied", op, attestation)


class CapacityFirstCopyRecorder(FakeRecorder):
    def __init__(self) -> None:
        super().__init__()
        self.attempts = 0

    def record_copied(self, op, attestation):
        self.attempts += 1
        if self.attempts == 1:
            raise OSError(28, "no space left writing item record")
        return super().record_copied(op, attestation)


def test_recorder_only_capacity_degrades_axis_and_continues_later_work(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations = []
    for index, name in enumerate(("first.bin", "later.bin"), start=1):
        (source / name).write_bytes(name.encode())
        source_stat = fs.stat(source, name)
        assert source_stat is not None
        operations.append(
            _operation(
                index,
                OperationKind.COPY,
                source_rel_path=name,
                target_rel_path=name,
                source_expected=source_stat,
                target_expected=None,
                intended=source_stat,
            )
        )

    result, events, _ = _run(
        _xset(_plan(source, target, tuple(operations))),
        fs=fs,
        recorder=CapacityFirstCopyRecorder(),
    )

    items = [event for event in events if isinstance(event, ItemOutcome)]
    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    assert [item.outcome for item in items] == [Outcome.SUCCEEDED, Outcome.SUCCEEDED]
    assert items[0].recording_reason is ItemRecordingReason.RECORD_WRITE_FAILED
    assert items[1].reason is None
    assert (target / "first.bin").read_bytes() == b"first.bin"
    assert (target / "later.bin").read_bytes() == b"later.bin"


def test_copy_recorder_none_return_is_degraded_not_recorded(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "file.bin").write_bytes(b"copied")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (operation,)))

    result, events, _ = _run(
        xset,
        fs=fs,
        recorder=MissingCopyIdentityRecorder(),
    )

    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    published = xset.published_evidence[operation.op_id]
    assert not (published.recorded_identity is not None)
    assert published.recorded_identity is None
    item = _item_outcome(events)
    assert item.recording_reason is ItemRecordingReason.RECORD_WRITE_FAILED
    assert item.recording_detail is not None
    assert "did not return a recorded copy identity" in item.recording_detail


class FailFirstCopyRecorder(FakeRecorder):
    def __init__(self) -> None:
        super().__init__()
        self.copy_attempts = 0

    def record_copied(self, op, attestation) -> RecordedCopyIdentity:
        self.copy_attempts += 1
        if self.copy_attempts == 1:
            raise RuntimeError("injected first copy record failure")
        return super().record_copied(op, attestation)


class FailSecondCopyRecorder(FakeRecorder):
    def __init__(self) -> None:
        super().__init__()
        self.copy_attempts = 0

    def record_copied(self, op, attestation) -> RecordedCopyIdentity:
        self.copy_attempts += 1
        if self.copy_attempts == 2:
            raise RuntimeError("injected second copy record failure")
        return super().record_copied(op, attestation)


def test_recording_truth_is_per_copy_while_aggregate_degradation_is_sticky(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations = []
    for number, name in enumerate(("first.bin", "second.bin"), start=1):
        (source / name).write_bytes(name.encode("ascii"))
        source_stat = fs.stat(source, name)
        assert source_stat is not None
        operations.append(
            _operation(
                number,
                OperationKind.COPY,
                source_rel_path=name,
                target_rel_path=name,
                source_expected=source_stat,
                target_expected=None,
                intended=source_stat,
            )
        )
    xset = _xset(_plan(source, target, tuple(operations)))

    result, _, recorder = _run(
        xset,
        fs=fs,
        recorder=FailFirstCopyRecorder(),
    )

    first, second = operations
    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    assert xset.recording is RecordingStatus.DEGRADED
    assert set(xset.published_evidence) == {
        first.op_id,
        second.op_id,
    }
    assert not (xset.published_evidence[first.op_id].recorded_identity is not None)
    assert (xset.published_evidence[second.op_id].recorded_identity is not None)
    assert xset.recording_reasons == {
        first.op_id: ItemRecordingReason.RECORD_WRITE_FAILED
    }
    assert xset.recording_issues == ()
    assert recorder.copy_attempts == 2


def test_later_record_failure_does_not_rewrite_committed_copy_truth(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations = []
    for number, name in enumerate(("first.bin", "second.bin"), start=1):
        (source / name).write_bytes(name.encode("ascii"))
        source_stat = fs.stat(source, name)
        assert source_stat is not None
        operations.append(
            _operation(
                number,
                OperationKind.COPY,
                source_rel_path=name,
                target_rel_path=name,
                source_expected=source_stat,
                target_expected=None,
                intended=source_stat,
            )
        )
    first, second = operations
    xset = _xset(_plan(source, target, tuple(operations)))

    result, _, recorder = _run(
        xset,
        fs=fs,
        recorder=FailSecondCopyRecorder(),
    )

    assert result.status is SessionState.COMPLETED
    assert result.recording is RecordingStatus.DEGRADED
    assert (xset.published_evidence[first.op_id].recorded_identity is not None)
    assert not (xset.published_evidence[second.op_id].recorded_identity is not None)
    assert xset.recording_reasons == {
        second.op_id: ItemRecordingReason.RECORD_WRITE_FAILED
    }
    assert xset.recording_issues == ()
    assert recorder.copy_attempts == 2


def test_later_item_failure_does_not_rewrite_committed_copy_truth(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    (source / "first.bin").write_bytes(b"committed")
    source_stat = fs.stat(source, "first.bin")
    assert source_stat is not None
    first = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="first.bin",
        target_rel_path="first.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    second = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="missing.bin",
        target_rel_path="missing.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    xset = _xset(_plan(source, target, (first, second)))

    result, events, _ = _run(xset, fs=fs)

    items = [event for event in events if isinstance(event, ItemOutcome)]
    assert result.status is SessionState.FAILED
    assert result.recording is RecordingStatus.OK
    assert [item.outcome for item in items] == [
        Outcome.SUCCEEDED,
        Outcome.FAILED,
    ]
    assert xset.status == {
        first.op_id: Outcome.SUCCEEDED,
        second.op_id: Outcome.FAILED,
    }
    assert (xset.published_evidence[first.op_id].recorded_identity is not None)
    assert second.op_id not in xset.published_evidence
    assert xset.recording_reasons == {}
    assert xset.recording_issues == ()
