from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from xxhash import xxh3_128

import namisync.modules.executor.runtime as executor_runtime
from namisync.core.evidence import Outcome, RecordingStatus
from namisync.core.events import ItemOutcome, Progress, Terminal
from namisync.core.execution import CopyDigest
from namisync.core.models import FileStat
from namisync.core.planning import OpId, OperationKind, OperationReason, PlanOperation
from namisync.core.session import (
    Canceled,
    PauseRequested,
    RunContext,
    SessionState,
    run_session,
)
from namisync.modules.executor import BoundedFailurePolicy, NativeFileSystem, execute

from _executor_fixtures import (
    FakeRecorder,
    _item_outcome,
    _operation,
    _plan,
    _policies,
    _reviewed_byte_operation,
    _roots,
    _run,
    _sharing_violation,
    _xset,
)


def _active_operation_progress(
    events: list[object], operation: PlanOperation
) -> list[Progress]:
    return [
        event
        for event in events
        if isinstance(event, Progress) and event.item_id == str(operation.op_id)
    ]


def _assert_operation_progress_clears_after_outcome(
    events: list[object],
    operation: PlanOperation,
    *,
    clear_current_path: bool = False,
) -> None:
    outcome_index = next(
        index
        for index, event in enumerate(events)
        if isinstance(event, ItemOutcome)
        and event.item_id == str(operation.op_id)
    )
    following = [
        event
        for event in events[outcome_index + 1 :]
        if isinstance(event, Progress)
    ]
    assert following
    assert all(
        (
            event.item_id,
            event.item_type,
            event.item_attempt_id,
            event.item_bytes_done,
            event.item_bytes_total,
        )
        == (None, None, None, None, None)
        for event in following
    )
    assert following[0].current_path == (
        None if clear_current_path else operation.target_rel_path
    )


def test_progress_start_refuses_to_replace_an_active_operation(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    first = _reviewed_progress_copy(source, target, fs, b"first")
    second = replace(
        first,
        op_id=OpId("2" * 32),
        source_rel_path="second.bin",
        target_rel_path="second.bin",
    )
    timeline: list[object] = []
    tracker = executor_runtime._ProgressTracker(
        _xset(_plan(source, target, (first, second))),
        RunContext(timeline.append, lambda: None),
        _policies(progress_interval_seconds=0),
    )

    tracker.start(first)

    with pytest.raises(
        RuntimeError,
        match="cannot replace the active progress operation",
    ):
        tracker.start(second)

    latest = next(
        event for event in reversed(timeline) if isinstance(event, Progress)
    )
    assert (latest.item_id, latest.current_path) == (
        str(first.op_id),
        first.target_rel_path,
    )


def test_deferred_directories_leave_inactive_handoffs_before_settlement(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations: list[PlanOperation] = []
    for number in range(1, 4):
        name = f"folder-{number}"
        (source / name).mkdir()
        source_stat = fs.stat(source, name)
        assert source_stat is not None
        operations.append(
            _operation(
                number,
                OperationKind.MKDIR,
                source_rel_path=name,
                target_rel_path=name,
                source_expected=source_stat,
                target_expected=None,
                intended=source_stat,
            )
        )

    result, timeline, _ = _run(
        _xset(_plan(source, target, tuple(operations))),
        fs=fs,
        policies=_policies(progress_interval_seconds=0),
    )

    first_outcome = next(
        index
        for index, event in enumerate(timeline)
        if isinstance(event, ItemOutcome)
    )
    before_settlement = [
        event
        for event in timeline[:first_outcome]
        if isinstance(event, Progress)
    ]
    assert result.status is SessionState.COMPLETED
    assert [event.item_id for event in before_settlement] == [
        None,
        str(operations[0].op_id),
        None,
        str(operations[1].op_id),
        None,
        str(operations[2].op_id),
        None,
    ]
    assert [
        (event.items_done, event.current_path)
        for event in before_settlement[2::2]
    ] == [
        (0, operation.target_rel_path) for operation in operations
    ]


def test_deferred_directory_handoff_precedes_child_copy_activation(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "folder").mkdir()
    (source / "folder" / "child.bin").write_bytes(b"child")
    fs = NativeFileSystem()
    directory_stat = fs.stat(source, "folder")
    child_stat = fs.stat(source, "folder\\child.bin")
    assert directory_stat is not None and child_stat is not None
    mkdir = _operation(
        1,
        OperationKind.MKDIR,
        source_rel_path="folder",
        target_rel_path="folder",
        source_expected=directory_stat,
        target_expected=None,
        intended=directory_stat,
    )
    child = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="folder\\child.bin",
        target_rel_path="folder\\child.bin",
        source_expected=child_stat,
        target_expected=None,
        intended=child_stat,
        dependencies=(mkdir.op_id,),
    )

    result, timeline, _ = _run(
        _xset(_plan(source, target, (mkdir, child))),
        fs=fs,
        policies=_policies(progress_interval_seconds=0),
    )

    progress = [event for event in timeline if isinstance(event, Progress)]
    mkdir_active = next(
        index
        for index, event in enumerate(progress)
        if event.item_id == str(mkdir.op_id)
    )
    child_active = next(
        index
        for index, event in enumerate(progress)
        if event.item_id == str(child.op_id)
    )
    handoff = progress[mkdir_active + 1 : child_active]
    assert result.status is SessionState.COMPLETED
    assert len(handoff) == 1
    assert (
        handoff[0].items_done,
        handoff[0].items_total,
        handoff[0].current_path,
        handoff[0].item_id,
        handoff[0].item_type,
        handoff[0].item_attempt_id,
        handoff[0].item_bytes_done,
        handoff[0].item_bytes_total,
    ) == (0, 2, mkdir.target_rel_path, None, None, None, None, None)
    assert not any(
        isinstance(event, ItemOutcome)
        for event in timeline[: timeline.index(progress[child_active])]
    )


class ScriptedProgressCopyBackend:
    def __init__(
        self,
        attempts: tuple[tuple[int, ...], ...],
        *,
        failing_attempts: frozenset[int],
    ) -> None:
        self._attempts = attempts
        self._failing_attempts = failing_attempts
        self.calls = 0

    def copy(
        self,
        source,
        target,
        *,
        chunk_size: int,
        checkpoint,
        on_chunk,
    ) -> CopyDigest:
        del chunk_size
        checkpoint()
        self.calls += 1
        attempt = self.calls
        chunks = self._attempts[attempt - 1]
        payload = source.read()
        offset = 0
        for size in chunks:
            chunk = payload[offset : offset + size]
            assert len(chunk) == size
            assert target.write(chunk) == size
            on_chunk(size)
            offset += size
        if attempt in self._failing_attempts:
            raise _sharing_violation(f"injected stream failure {attempt}")
        assert offset == len(payload)
        return CopyDigest(xxh3_128(payload).digest(), len(payload))


class OverreportingProgressCopyBackend:
    def copy(
        self,
        source,
        target,
        *,
        chunk_size: int,
        checkpoint,
        on_chunk,
    ) -> CopyDigest:
        del chunk_size
        checkpoint()
        payload = source.read()
        assert target.write(payload) == len(payload)
        on_chunk(len(payload))
        on_chunk(len(payload))
        return CopyDigest(xxh3_128(payload).digest(), len(payload))


class FrozenTeardownProgressClock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value


class PartialProgressCopyBackend:
    def __init__(
        self,
        clock: FrozenTeardownProgressClock,
        *,
        failure: Exception | None = None,
    ) -> None:
        self._clock = clock
        self._failure = failure
        self.cancel_requested = False

    def copy(
        self,
        source,
        target,
        *,
        chunk_size: int,
        checkpoint,
        on_chunk,
    ) -> CopyDigest:
        del chunk_size
        checkpoint()
        chunk = source.read(16)
        assert len(chunk) == 16
        assert target.write(chunk) == 16
        self._clock.value = 0.2
        on_chunk(16)
        if self._failure is not None:
            raise self._failure
        self.cancel_requested = True
        checkpoint()
        raise AssertionError("cancellation checkpoint returned")


class PauseThenCompleteProgressCopyBackend:
    def __init__(self, clock: FrozenTeardownProgressClock) -> None:
        self._clock = clock
        self.calls = 0
        self.pause_requested = False

    def copy(
        self,
        source,
        target,
        *,
        chunk_size: int,
        checkpoint,
        on_chunk,
    ) -> CopyDigest:
        del chunk_size
        checkpoint()
        self.calls += 1
        payload = source.read()
        if self.calls == 1:
            offset = 0
            for size in (8, 16):
                chunk = payload[offset : offset + size]
                assert len(chunk) == size
                assert target.write(chunk) == size
                offset += size
                self._clock.value = 0.2
                on_chunk(size)
            self.pause_requested = True
            checkpoint()
            raise AssertionError("pause checkpoint returned")

        for offset in range(0, len(payload), 8):
            chunk = payload[offset : offset + 8]
            assert target.write(chunk) == len(chunk)
            on_chunk(len(chunk))
        return CopyDigest(xxh3_128(payload).digest(), len(payload))


class FirstThrottleWindowPauseCopyBackend:
    def __init__(self) -> None:
        self.pause_requested = False

    def copy(
        self,
        source,
        target,
        *,
        chunk_size: int,
        checkpoint,
        on_chunk,
    ) -> CopyDigest:
        del chunk_size
        checkpoint()
        chunk = source.read(48)
        assert len(chunk) == 48
        assert target.write(chunk) == 48
        on_chunk(48)
        self.pause_requested = True
        checkpoint()
        raise AssertionError("pause checkpoint returned")


class EscapingFailurePolicy:
    def on_item_failed(
        self,
        operation: PlanOperation,
        error: Exception,
        attempt: int,
    ) -> None:
        del operation, error, attempt
        raise RuntimeError("injected failure-policy escape")


class ProgressCleanupFailureFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.temp_created = False
        self.cleanup_attempts = 0

    def create_temp(self, path: Path, *, allocation_size: int | None):
        stream = super().create_temp(path, allocation_size=allocation_size)
        self.temp_created = True
        return stream

    def remove_owned_temp(self, path: Path) -> None:
        if self.temp_created and path.exists():
            self.cleanup_attempts += 1
            raise PermissionError("injected retry cleanup failure")
        super().remove_owned_temp(path)


class PublishedMetadataProgressRetryFileSystem(NativeFileSystem):
    def __init__(self) -> None:
        self.published_target: Path | None = None
        self.published_metadata_attempts = 0
        self.source_opens = 0

    def open_source(self, path: Path):
        self.source_opens += 1
        return super().open_source(path)

    def ensure_published_metadata(self, path: Path, *args, **kwargs) -> FileStat:
        if path == self.published_target:
            self.published_metadata_attempts += 1
            if self.published_metadata_attempts == 1:
                raise _sharing_violation("injected post-publication retry")
        return super().ensure_published_metadata(path, *args, **kwargs)


def _reviewed_progress_copy(
    source: Path,
    target: Path,
    fs: NativeFileSystem,
    payload: bytes,
) -> PlanOperation:
    (source / "file.bin").write_bytes(payload)
    source_stat = fs.stat(source, "file.bin")
    assert source_stat is not None
    return _operation(
        1,
        OperationKind.COPY,
        source_rel_path="file.bin",
        target_rel_path="file.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )


def _assert_partial_progress_cleared_before_terminal(
    timeline: list[object],
    operation: PlanOperation,
    *,
    payload_size: int,
    expected_outcome: Outcome,
) -> None:
    outcome_index = next(
        index
        for index, event in enumerate(timeline)
        if isinstance(event, ItemOutcome)
        and event.item_id == str(operation.op_id)
    )
    terminal_index = next(
        index
        for index, event in enumerate(timeline)
        if isinstance(event, Terminal)
    )
    latest_progress_index = max(
        index
        for index, event in enumerate(timeline)
        if isinstance(event, Progress)
    )
    active_before_outcome = [
        event
        for event in timeline[:outcome_index]
        if isinstance(event, Progress)
        and event.item_id == str(operation.op_id)
    ]
    latest_progress = timeline[latest_progress_index]

    assert _item_outcome(timeline).outcome is expected_outcome
    assert (
        active_before_outcome[-1].item_bytes_done,
        active_before_outcome[-1].item_bytes_total,
    ) == (16, payload_size)
    assert outcome_index < latest_progress_index < terminal_index
    assert isinstance(latest_progress, Progress)
    assert (
        latest_progress.item_id,
        latest_progress.item_type,
        latest_progress.item_bytes_done,
        latest_progress.item_bytes_total,
    ) == (None, None, None, None)
    assert (
        latest_progress.items_done,
        latest_progress.items_total,
        latest_progress.bytes_done,
        latest_progress.bytes_total,
        latest_progress.current_path,
    ) == (1, 1, 16, payload_size, None)
    _assert_operation_progress_clears_after_outcome(
        timeline,
        operation,
        clear_current_path=True,
    )


def test_partial_copy_cancellation_clears_progress_before_terminal(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"x" * 64
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)
    clock = FrozenTeardownProgressClock()
    backend = PartialProgressCopyBackend(clock)
    timeline: list[object] = []

    def checkpoint() -> None:
        if backend.cancel_requested:
            raise Canceled()

    session_outcome = run_session(
        lambda ctx: execute(
            _xset(_plan(source, target, (operation,))),
            ctx,
            FakeRecorder(),
            _policies(
                copy_backend=backend,
                monotonic=clock,
                progress_interval_seconds=0.1,
            ),
            fs,
        ),
        emit=timeline.append,
        checkpoint=checkpoint,
        settle=lambda _state, _result: None,
        finalize_audit=lambda _result: RecordingStatus.OK,
        publish_result=lambda _result: None,
    )

    assert session_outcome.result is not None
    assert session_outcome.result.status is SessionState.CANCELED
    _assert_partial_progress_cleared_before_terminal(
        timeline,
        operation,
        payload_size=len(payload),
        expected_outcome=Outcome.CANCELED,
    )


def test_cancellation_before_first_item_does_not_publish_an_unseen_path(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, b"payload")
    xset = _xset(_plan(source, target, (operation,)))
    timeline: list[object] = []

    def cancel_before_first_item() -> None:
        raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(timeline.append, cancel_before_first_item),
            FakeRecorder(),
            _policies(
                monotonic=lambda: 0.0,
                progress_interval_seconds=0.1,
            ),
            fs,
        )

    progress = [event for event in timeline if isinstance(event, Progress)]
    outcome_index = timeline.index(_item_outcome(timeline))
    final_progress_index = next(
        index
        for index, event in reversed(tuple(enumerate(timeline)))
        if event is progress[-1]
    )
    assert xset.status == {operation.op_id: Outcome.CANCELED}
    assert outcome_index < final_progress_index
    assert (
        progress[-1].items_done,
        progress[-1].items_total,
        progress[-1].bytes_done,
        progress[-1].bytes_total,
        progress[-1].current_path,
    ) == (1, 1, 0, len(b"payload"), None)
    assert (
        progress[-1].item_id,
        progress[-1].item_type,
        progress[-1].item_bytes_done,
        progress[-1].item_bytes_total,
    ) == (None, None, None, None)


def test_fast_multi_item_cancellation_reports_all_reliable_settlements(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations: list[PlanOperation] = []
    for number in range(1, 31):
        name = f"file-{number:02}.bin"
        (source / name).write_bytes(bytes((number,)) * 8)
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
    timeline: list[object] = []

    def checkpoint() -> None:
        if xset.status.get(operations[0].op_id) is Outcome.SUCCEEDED:
            raise Canceled()

    with pytest.raises(Canceled):
        execute(
            xset,
            RunContext(timeline.append, checkpoint),
            FakeRecorder(),
            _policies(
                monotonic=lambda: 0.0,
                progress_interval_seconds=0.1,
            ),
            fs,
        )

    outcomes = [event for event in timeline if isinstance(event, ItemOutcome)]
    progress = [event for event in timeline if isinstance(event, Progress)]
    assert len(outcomes) == 30
    assert [event.outcome for event in outcomes].count(Outcome.SUCCEEDED) == 1
    assert [event.outcome for event in outcomes].count(Outcome.CANCELED) == 29
    assert (
        progress[-1].items_done,
        progress[-1].items_total,
        progress[-1].bytes_done,
        progress[-1].bytes_total,
        progress[-1].current_path,
        progress[-1].item_id,
        progress[-1].item_type,
        progress[-1].item_bytes_done,
        progress[-1].item_bytes_total,
    ) == (30, 30, 8, 240, None, None, None, None, None)
    assert timeline.index(outcomes[-1]) < len(timeline) - 1
    assert xset.bytes_done_high_water == 8


def test_all_ordinary_failures_count_as_completed_items(tmp_path: Path) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations: list[PlanOperation] = []
    for number in range(1, 7):
        name = f"missing-{number}.bin"
        source_path = source / name
        source_path.write_bytes(b"planned")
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
        source_path.unlink()

    result, events, _ = _run(
        _xset(_plan(source, target, tuple(operations))),
        fs=fs,
        policies=_policies(
            monotonic=lambda: 0.0,
            progress_interval_seconds=0.1,
        ),
    )

    outcomes = [event for event in events if isinstance(event, ItemOutcome)]
    final_progress = next(
        event for event in reversed(events) if isinstance(event, Progress)
    )
    assert result.status is SessionState.FAILED
    assert len(outcomes) == 6
    assert all(event.outcome is Outcome.FAILED for event in outcomes)
    assert (
        final_progress.items_done,
        final_progress.items_total,
        final_progress.bytes_done,
        final_progress.bytes_total,
    ) == (6, 6, 0, 42)
    assert (
        final_progress.item_id,
        final_progress.item_type,
        final_progress.item_bytes_done,
        final_progress.item_bytes_total,
    ) == (None, None, None, None)


def test_escaping_failure_policy_clears_progress_before_failed_terminal(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"x" * 64
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)
    clock = FrozenTeardownProgressClock()
    backend = PartialProgressCopyBackend(
        clock,
        failure=OSError("injected stream failure"),
    )
    timeline: list[object] = []

    session_outcome = run_session(
        lambda ctx: execute(
            _xset(_plan(source, target, (operation,))),
            ctx,
            FakeRecorder(),
            _policies(
                copy_backend=backend,
                failure=EscapingFailurePolicy(),
                monotonic=clock,
                progress_interval_seconds=0.1,
            ),
            fs,
        ),
        emit=timeline.append,
        checkpoint=lambda: None,
        settle=lambda _state, _result: None,
        finalize_audit=lambda _result: RecordingStatus.OK,
        publish_result=lambda _result: None,
    )

    assert session_outcome.result is not None
    assert session_outcome.result.status is SessionState.FAILED
    assert session_outcome.result.error is not None
    assert session_outcome.result.error.type_name == "RuntimeError"
    _assert_partial_progress_cleared_before_terminal(
        timeline,
        operation,
        payload_size=len(payload),
        expected_outcome=Outcome.FAILED,
    )


def test_terminal_progress_sink_failure_remains_secondary_to_policy_escape(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, b"x" * 64)
    clock = FrozenTeardownProgressClock()
    backend = PartialProgressCopyBackend(
        clock,
        failure=OSError("injected stream failure"),
    )
    timeline: list[object] = []
    outcome_seen = False
    sink_failures = 0

    def emit(body: object) -> None:
        nonlocal outcome_seen, sink_failures
        timeline.append(body)
        if isinstance(body, ItemOutcome):
            outcome_seen = True
        elif (
            outcome_seen
            and isinstance(body, Progress)
            and body.item_id is None
        ):
            sink_failures += 1
            raise OSError("injected terminal progress sink failure")

    with pytest.raises(
        RuntimeError,
        match="injected failure-policy escape",
    ) as raised:
        execute(
            _xset(_plan(source, target, (operation,))),
            RunContext(emit, lambda: None),
            FakeRecorder(),
            _policies(
                copy_backend=backend,
                failure=EscapingFailurePolicy(),
                monotonic=clock,
                progress_interval_seconds=0.1,
            ),
            fs,
        )

    notes = getattr(raised.value, "__notes__", ())
    assert sink_failures == 1
    assert _item_outcome(timeline).outcome is Outcome.FAILED
    assert any(
        "executor terminal progress emission also failed" in note
        and "injected terminal progress sink failure" in note
        for note in notes
    )


def test_resumed_progress_counts_only_successful_bytes_before_pending_work(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    moved, _ = _reviewed_byte_operation(OperationKind.MOVE_UPDATE, source, target, fs)
    copy = _reviewed_progress_copy(source, target, fs, b"next")
    pending = replace(copy, op_id=OpId("2" * 32))
    failed = replace(
        copy,
        op_id=OpId("3" * 32),
        kind=OperationKind.UPDATE,
        source_rel_path="failed.bin",
        target_rel_path="failed.bin",
        target_expected=moved.prior_target_expected,
    )
    xset = _xset(_plan(source, target, (moved, failed, pending)))
    xset.status.update({moved.op_id: Outcome.SUCCEEDED, failed.op_id: Outcome.FAILED})

    _, events, _ = _run(xset, fs=fs)

    progress = [event for event in events if isinstance(event, Progress)]
    assert (progress[0].items_done, progress[0].bytes_done) == (2, moved.content_bytes)
    assert (progress[-1].items_done, progress[-1].bytes_done) == (3, moved.content_bytes + 4)
    assert {event.bytes_total for event in progress} == {moved.content_bytes + 8}
    assert _item_outcome(events).item_id == pending.op_id


def test_partial_copy_pause_forces_latest_snapshot_and_resume_stays_monotonic(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"x" * 64
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)
    xset = _xset(_plan(source, target, (operation,)))
    clock = FrozenTeardownProgressClock()
    backend = PauseThenCompleteProgressCopyBackend(clock)
    timeline: list[object] = []

    def pause_checkpoint() -> None:
        if backend.pause_requested:
            raise PauseRequested()

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(timeline.append, pause_checkpoint),
            FakeRecorder(),
            _policies(
                copy_backend=backend,
                monotonic=clock,
                progress_interval_seconds=0.1,
            ),
            fs,
        )

    paused_progress = [
        event for event in timeline if isinstance(event, Progress)
    ]
    assert not any(isinstance(event, ItemOutcome) for event in timeline)
    paused_attempt_id = paused_progress[-1].item_attempt_id
    assert paused_attempt_id is not None
    assert {
        event.item_attempt_id
        for event in paused_progress
        if event.item_attempt_id is not None
    } == {paused_attempt_id}
    assert (
        paused_progress[-1].item_id,
        paused_progress[-1].item_type,
        paused_progress[-1].item_bytes_done,
        paused_progress[-1].item_bytes_total,
    ) == (str(operation.op_id), "operation", 24, len(payload))
    assert (
        paused_progress[-1].items_done,
        paused_progress[-1].items_total,
        paused_progress[-1].bytes_done,
        paused_progress[-1].bytes_total,
        paused_progress[-1].current_path,
    ) == (0, 1, 24, len(payload), operation.target_rel_path)
    assert xset.bytes_done_high_water == 24

    resume_start = len(timeline)
    backend.pause_requested = False
    result = execute(
        xset,
        RunContext(timeline.append, lambda: None),
        FakeRecorder(),
        _policies(
            copy_backend=backend,
            monotonic=clock,
            progress_interval_seconds=0,
        ),
        fs,
    )

    resumed_determinate = [
        event
        for event in timeline[resume_start:]
        if isinstance(event, Progress)
        and event.item_id == str(operation.op_id)
        and event.item_bytes_done is not None
    ]
    progress = [event for event in timeline if isinstance(event, Progress)]
    assert result.status is SessionState.COMPLETED
    assert backend.calls == 2
    assert resumed_determinate[0].item_attempt_id != paused_attempt_id
    assert (
        resumed_determinate[0].item_bytes_done,
        resumed_determinate[0].item_bytes_total,
        resumed_determinate[0].bytes_done,
    ) == (0, len(payload), 24)
    assert [event.bytes_done for event in progress] == sorted(
        event.bytes_done for event in progress
    )
    assert xset.bytes_done_high_water == len(payload)
    assert (target / "file.bin").read_bytes() == payload
    _assert_operation_progress_clears_after_outcome(timeline, operation)


def test_pause_inside_first_throttle_window_forces_coherent_live_snapshot(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"x" * 64
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)
    xset = _xset(_plan(source, target, (operation,)))
    clock = FrozenTeardownProgressClock()
    backend = FirstThrottleWindowPauseCopyBackend()
    timeline: list[object] = []

    def checkpoint() -> None:
        if backend.pause_requested:
            raise PauseRequested()

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(timeline.append, checkpoint),
            FakeRecorder(),
            _policies(
                copy_backend=backend,
                monotonic=clock,
                progress_interval_seconds=0.1,
            ),
            fs,
        )

    progress = [event for event in timeline if isinstance(event, Progress)]
    assert len(progress) == 2
    assert (
        progress[-1].items_done,
        progress[-1].items_total,
        progress[-1].bytes_done,
        progress[-1].bytes_total,
        progress[-1].current_path,
        progress[-1].item_id,
        progress[-1].item_type,
        progress[-1].item_bytes_done,
        progress[-1].item_bytes_total,
    ) == (
        0,
        1,
        48,
        len(payload),
        operation.target_rel_path,
        str(operation.op_id),
        "operation",
        48,
        len(payload),
    )
    assert xset.status == {}
    assert xset.bytes_done_high_water == 48


def test_pause_directory_finalization_retains_active_child_progress(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    (source / "folder").mkdir()
    payload = b"x" * 64
    (source / "folder" / "child.bin").write_bytes(payload)
    fs = NativeFileSystem()
    directory_stat = fs.stat(source, "folder")
    child_stat = fs.stat(source, "folder\\child.bin")
    assert directory_stat is not None and child_stat is not None
    mkdir = _operation(
        1,
        OperationKind.MKDIR,
        source_rel_path="folder",
        target_rel_path="folder",
        source_expected=directory_stat,
        target_expected=None,
        intended=directory_stat,
    )
    child = _operation(
        2,
        OperationKind.COPY,
        source_rel_path="folder\\child.bin",
        target_rel_path="folder\\child.bin",
        source_expected=child_stat,
        target_expected=None,
        intended=child_stat,
        dependencies=(mkdir.op_id,),
    )
    xset = _xset(_plan(source, target, (mkdir, child)))
    clock = FrozenTeardownProgressClock()
    backend = PauseThenCompleteProgressCopyBackend(clock)
    timeline: list[object] = []

    def checkpoint() -> None:
        if backend.pause_requested:
            raise PauseRequested()

    with pytest.raises(PauseRequested):
        execute(
            xset,
            RunContext(timeline.append, checkpoint),
            FakeRecorder(),
            _policies(
                copy_backend=backend,
                monotonic=clock,
                progress_interval_seconds=0.1,
            ),
            fs,
        )

    outcomes = [event for event in timeline if isinstance(event, ItemOutcome)]
    final_progress = next(
        event
        for event in reversed(timeline)
        if isinstance(event, Progress)
    )
    assert xset.status == {mkdir.op_id: Outcome.SUCCEEDED}
    assert [(outcome.item_id, outcome.outcome) for outcome in outcomes] == [
        (str(mkdir.op_id), Outcome.SUCCEEDED)
    ]
    assert (
        final_progress.item_id,
        final_progress.item_type,
        final_progress.item_bytes_done,
        final_progress.item_bytes_total,
    ) == (str(child.op_id), "operation", 24, len(payload))
    assert (
        final_progress.items_done,
        final_progress.items_total,
        final_progress.bytes_done,
        final_progress.bytes_total,
        final_progress.current_path,
    ) == (1, 2, 24, len(payload), child.target_rel_path)
    assert xset.bytes_done_high_water == 24
    assert timeline.index(outcomes[0]) < len(timeline) - 1


@pytest.mark.parametrize(
    "kind",
    (OperationKind.COPY, OperationKind.UPDATE, OperationKind.MOVE_UPDATE),
)
def test_byte_operation_progress_has_stable_identity_and_stream_lifecycle(
    tmp_path: Path, kind: OperationKind,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation, _ = _reviewed_byte_operation(kind, source, target, fs)

    result, events, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(max_chunk_size=4),
    )

    active = _active_operation_progress(events, operation)
    assert result.status is SessionState.COMPLETED
    assert active
    assert all(event.phase == "execute" for event in active)
    assert all(event.item_type == "operation" for event in active)
    assert (active[0].item_bytes_done, active[0].item_bytes_total) == (
        None,
        None,
    )
    streamed = [
        event for event in active if event.item_bytes_done is not None
    ]
    assert len({event.item_attempt_id for event in streamed}) == 1
    assert streamed[0].item_attempt_id is not None
    assert (
        streamed[0].item_bytes_done,
        streamed[0].item_bytes_total,
    ) == (0, operation.content_bytes)
    assert (
        streamed[-1].item_bytes_done,
        streamed[-1].item_bytes_total,
    ) == (operation.content_bytes, operation.content_bytes)
    assert [event.item_bytes_done for event in streamed] == sorted(
        event.item_bytes_done for event in streamed
    )
    _assert_operation_progress_clears_after_outcome(events, operation)


def test_zero_byte_operation_mints_one_bounded_attempt(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, b"")

    result, events, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(progress_interval_seconds=0),
    )

    active = _active_operation_progress(events, operation)
    determinate = [
        event for event in active if event.item_bytes_done is not None
    ]
    assert result.status is SessionState.COMPLETED
    assert [
        (event.item_bytes_done, event.item_bytes_total)
        for event in determinate
    ] == [(0, 0)]
    assert determinate[0].item_attempt_id is not None
    assert {
        event.item_attempt_id
        for event in active
        if event.item_attempt_id is not None
    } == {determinate[0].item_attempt_id}
    _assert_operation_progress_clears_after_outcome(events, operation)


def test_overreported_stream_suppresses_item_fraction_without_aggregate_regression(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"eleven-byte"
    assert len(payload) == 11
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)

    result, events, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(
            copy_backend=OverreportingProgressCopyBackend(),
            progress_interval_seconds=0,
        ),
    )

    active = _active_operation_progress(events, operation)
    assert result.status is SessionState.COMPLETED
    assert [
        (event.item_bytes_done, event.item_bytes_total) for event in active
    ] == [
        (None, None),
        (0, len(payload)),
        (len(payload), len(payload)),
        (None, None),
    ]
    assert all(event.item_type == "operation" for event in active)
    assert active[0].item_attempt_id is None
    assert active[-1].item_attempt_id == active[1].item_attempt_id
    assert active[-1].item_attempt_id is not None
    assert [event.bytes_done for event in active] == [
        0,
        0,
        len(payload),
        len(payload),
    ]
    assert all(event.bytes_done <= event.bytes_total for event in active)
    assert (target / "file.bin").read_bytes() == payload
    _assert_operation_progress_clears_after_outcome(events, operation)


def test_nonbyte_operation_progress_has_indeterminate_stable_identity(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    (source / "same.bin").write_bytes(b"same")
    (target / "same.bin").write_bytes(b"same")
    source_stat = fs.stat(source, "same.bin")
    target_stat = fs.stat(target, "same.bin")
    assert source_stat is not None and target_stat is not None
    operation = _operation(
        1,
        OperationKind.NOOP,
        source_rel_path="same.bin",
        target_rel_path="same.bin",
        source_expected=source_stat,
        target_expected=target_stat,
        intended=target_stat,
        reason=OperationReason.METADATA_MATCH,
    )

    result, events, _ = _run(
        _xset(_plan(source, target, (operation,))), fs=fs
    )

    active = _active_operation_progress(events, operation)
    assert result.status is SessionState.COMPLETED
    assert active
    assert all(event.item_type == "operation" for event in active)
    assert all(event.item_attempt_id is None for event in active)
    assert all(
        (event.item_bytes_done, event.item_bytes_total) == (None, None)
        for event in active
    )
    _assert_operation_progress_clears_after_outcome(events, operation)


def test_true_pipeline_retry_forces_reset_without_aggregate_regression(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"abcdefghijkl"
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)
    backend = ScriptedProgressCopyBackend(
        ((8,), (4, 4, 4)),
        failing_attempts=frozenset({1}),
    )
    timeline: list[object] = []

    result = execute(
        _xset(_plan(source, target, (operation,))),
        RunContext(timeline.append, lambda: None),
        FakeRecorder(),
        _policies(
            copy_backend=backend,
            monotonic=lambda: 0.0,
            progress_interval_seconds=10.0,
            sleep=lambda _delay: timeline.append("retry-sleep"),
        ),
        fs,
    )

    active = _active_operation_progress(timeline, operation)
    retry_index = timeline.index("retry-sleep")
    reset_index = timeline.index(active[0])
    progress = [event for event in timeline if isinstance(event, Progress)]
    assert result.status is SessionState.COMPLETED
    assert backend.calls == 2
    assert len(active) == 1
    assert reset_index > retry_index
    assert (
        active[0].item_bytes_done,
        active[0].item_bytes_total,
        active[0].bytes_done,
    ) == (0, len(payload), 8)
    assert [event.bytes_done for event in progress] == [0, 8, 12]
    streamed_attempts = {
        event.item_attempt_id
        for event in active
        if event.item_attempt_id is not None
    }
    assert len(streamed_attempts) == 1
    assert (target / "file.bin").read_bytes() == payload
    _assert_operation_progress_clears_after_outcome(timeline, operation)


def test_terminal_retried_stream_retains_aggregate_high_water(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"abcdefghijkl"
    fs = NativeFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)
    backend = ScriptedProgressCopyBackend(
        ((8,), (4,)),
        failing_attempts=frozenset({1, 2}),
    )

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(
            copy_backend=backend,
            failure=BoundedFailurePolicy(retries=1, initial_delay=0),
        ),
    )

    active = _active_operation_progress(events, operation)
    assert result.status is SessionState.FAILED
    assert backend.calls == 2
    assert [event.item_bytes_done for event in active] == [None, 0, 8, 0, 4]
    reset_attempts = [
        event.item_attempt_id
        for event in active
        if event.item_bytes_done == 0
    ]
    assert len(reset_attempts) == 2
    assert reset_attempts[0] != reset_attempts[1]
    assert [event.bytes_done for event in active] == [0, 0, 8, 8, 8]
    assert result.bytes_done == 8
    assert result.bytes_total == len(payload)
    assert recorder.calls == []
    assert not (target / "file.bin").exists()
    assert not list(target.glob("*.synctmp-*"))
    _assert_operation_progress_clears_after_outcome(events, operation)


def test_failed_retry_cleanup_does_not_reset_item_progress(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    payload = b"abcdefghijkl"
    fs = ProgressCleanupFailureFileSystem()
    operation = _reviewed_progress_copy(source, target, fs, payload)
    backend = ScriptedProgressCopyBackend(
        ((8,),),
        failing_attempts=frozenset({1}),
    )

    result, events, _ = _run(
        _xset(_plan(source, target, (operation,))),
        fs=fs,
        policies=_policies(
            copy_backend=backend,
            failure=BoundedFailurePolicy(retries=1, initial_delay=0),
        ),
    )

    active = _active_operation_progress(events, operation)
    outcome = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert outcome.reason == "cleanup-failed"
    assert backend.calls == 1
    assert fs.cleanup_attempts == 1
    assert [event.item_bytes_done for event in active] == [None, 0, 8]
    assert [event.bytes_done for event in active] == [0, 0, 8]
    assert result.bytes_done == 8
    _assert_operation_progress_clears_after_outcome(events, operation)


@pytest.mark.parametrize(
    "kind",
    (OperationKind.COPY, OperationKind.UPDATE, OperationKind.MOVE_UPDATE),
)
def test_retained_byte_continuation_does_not_reset_item_progress(
    tmp_path: Path,
    kind: OperationKind,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target = _roots(tmp_path)
    fs = PublishedMetadataProgressRetryFileSystem()
    operation, published_target = _reviewed_byte_operation(
        kind, source, target, fs
    )
    fs.published_target = published_target
    timeline: list[object] = []
    file_bytes_at_settlement: list[int | None] = []
    attempt_ids_at_settlement: list[str | None] = []
    original_settled = executor_runtime._ProgressTracker.settled

    def observe_settlement(
        tracker: executor_runtime._ProgressTracker,
        settled_operation: PlanOperation,
        outcome: Outcome,
    ) -> None:
        file_bytes_at_settlement.append(tracker._file_bytes)
        attempt_ids_at_settlement.append(tracker._item_attempt_id)
        original_settled(tracker, settled_operation, outcome)

    monkeypatch.setattr(
        executor_runtime._ProgressTracker,
        "settled",
        observe_settlement,
    )

    result = execute(
        _xset(_plan(source, target, (operation,))),
        RunContext(timeline.append, lambda: None),
        FakeRecorder(),
        _policies(sleep=lambda _delay: timeline.append("retry-sleep")),
        fs,
    )

    active = _active_operation_progress(timeline, operation)
    retry_index = timeline.index("retry-sleep")
    full_index = next(
        index
        for index, event in enumerate(timeline)
        if isinstance(event, Progress)
        and event.item_id == str(operation.op_id)
        and event.item_bytes_done == operation.content_bytes
    )
    assert result.status is SessionState.COMPLETED
    assert fs.source_opens == 1
    assert fs.published_metadata_attempts == 2
    assert file_bytes_at_settlement == [operation.content_bytes]
    assert attempt_ids_at_settlement[0] is not None
    assert full_index < retry_index
    assert sum(event.item_bytes_done == 0 for event in active) == 1
    assert {
        event.item_attempt_id
        for event in active
        if event.item_attempt_id is not None
    } == set(attempt_ids_at_settlement)
    assert not any(
        isinstance(event, Progress)
        and event.item_id == str(operation.op_id)
        and event.item_bytes_done == 0
        for event in timeline[retry_index + 1 :]
    )
    _assert_operation_progress_clears_after_outcome(timeline, operation)


def test_progress_rate_is_throttled_while_item_outcomes_remain_reliable(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    fs = NativeFileSystem()
    operations: list[PlanOperation] = []
    for number in range(1, 21):
        name = f"file-{number}.bin"
        (source / name).write_bytes(b"same")
        (target / name).write_bytes(b"same")
        source_stat = fs.stat(source, name)
        target_stat = fs.stat(target, name)
        assert source_stat is not None and target_stat is not None
        operations.append(
            _operation(
                number,
                OperationKind.NOOP,
                source_rel_path=name,
                target_rel_path=name,
                source_expected=source_stat,
                target_expected=target_stat,
                intended=target_stat,
            )
        )

    result, events, _ = _run(
        _xset(_plan(source, target, tuple(operations))),
        fs=fs,
        policies=_policies(monotonic=lambda: 0.0, progress_interval_seconds=10.0),
    )

    assert result.status is SessionState.COMPLETED
    assert len([event for event in events if isinstance(event, Progress)]) == 2
    assert len([event for event in events if isinstance(event, ItemOutcome)]) == 20


def test_failed_copy_without_transferred_bytes_keeps_byte_progress_at_zero(
    tmp_path: Path,
) -> None:
    source, target = _roots(tmp_path)
    path = source / "missing.bin"
    path.write_bytes(b"planned")
    fs = NativeFileSystem()
    source_stat = fs.stat(source, "missing.bin")
    assert source_stat is not None
    operation = _operation(
        1,
        OperationKind.COPY,
        source_rel_path="missing.bin",
        target_rel_path="missing.bin",
        source_expected=source_stat,
        target_expected=None,
        intended=source_stat,
    )
    path.unlink()

    result, events, recorder = _run(
        _xset(_plan(source, target, (operation,))), fs=fs
    )

    progress = [event for event in events if isinstance(event, Progress)]
    item = _item_outcome(events)
    assert result.status is SessionState.FAILED
    assert item.reason == "source-missing"
    assert progress[-1].bytes_done == 0
    assert progress[-1].bytes_total == len(b"planned")
    assert recorder.calls == []
    assert not list(target.glob("*.synctmp-*"))
